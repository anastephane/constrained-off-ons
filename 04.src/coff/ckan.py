"""Cliente mínimo da API CKAN do portal ONS Dados Abertos.

Os datasets de constrained-off não têm DataStore ativo: a API não filtra
linhas, só informa quais arquivos existem (um por mês e formato) e onde
estão (URL no S3 do ONS). Este módulo faz essa consulta ao catálogo.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

API = "https://dados.ons.org.br/api/3/action"
UA = {"User-Agent": "constrained-off-ne (projeto de portfolio)"}


def _get(action: str, **params):
    url = f"{API}/{action}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        d = json.load(r)
    if not d.get("success"):
        raise RuntimeError(f"CKAN {action}: {d.get('error')}")
    return d["result"]


def buscar(q: str, rows: int = 50) -> list[dict]:
    """Procura datasets por palavra-chave (ex.: 'constrained', 'carga')."""
    return [{"id": p["name"], "titulo": p["title"], "n_recursos": p.get("num_resources")}
            for p in _get("package_search", q=q, rows=rows)["results"]]


def recursos(dataset_id: str, formato: str = "PARQUET") -> list[dict]:
    """Arquivos de um dataset num formato, ordenados por mês."""
    pkg = _get("package_show", id=dataset_id)
    out = []
    for r in pkg["resources"]:
        if (r.get("format") or "").upper() != formato.upper():
            continue
        m = re.search(r"(\d{4})[-_](\d{2})", (r.get("name") or "") + r["url"])
        out.append({
            "mes": f"{m[1]}-{m[2]}" if m else None,
            "url": r["url"],
            "id": r["id"],
            "modificado": r.get("last_modified") or r.get("metadata_modified"),
        })
    return sorted((x for x in out if x["mes"]), key=lambda x: x["mes"])
