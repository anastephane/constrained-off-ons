"""Extração em massa (via catálogo CKAN) e leitura dos arquivos do ONS."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from . import ckan, config


def baixar(fonte: str, inicio: str | None = None, fim: str | None = None,
           formato: str = "PARQUET", forcar: bool = False, pausa_s: float = 0.5) -> list[Path]:
    """Baixa os arquivos mensais listados no CKAN para data/raw/<fonte>/.

    É incremental: guarda em manifesto.json a data de modificação de cada
    arquivo no catálogo e só baixa de novo o que o ONS revisou.
    """
    destino = config.DATA_RAW / fonte
    destino.mkdir(parents=True, exist_ok=True)
    manifesto = destino / "manifesto.json"
    visto = json.loads(manifesto.read_text()) if manifesto.exists() else {}

    arquivos = []
    for r in ckan.recursos(config.DATASETS[fonte]["ckan_id"], formato):
        if (inicio and r["mes"] < inicio) or (fim and r["mes"] > fim):
            continue
        alvo = destino / Path(urllib.parse.urlparse(r["url"]).path).name
        if alvo.exists() and not forcar and visto.get(alvo.name) == r["modificado"]:
            arquivos.append(alvo)
            continue
        tmp = alvo.with_suffix(".tmp")
        for tentativa in range(3):
            try:
                req = urllib.request.Request(r["url"], headers=ckan.UA)
                with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as f:
                    while bloco := resp.read(1 << 20):
                        f.write(bloco)
                tmp.replace(alvo)
                visto[alvo.name] = r["modificado"]
                arquivos.append(alvo)
                print(f"[ok]     {fonte} {r['mes']}")
                break
            except Exception as e:  # noqa: BLE001
                if tentativa == 2:
                    print(f"[falhou] {fonte} {r['mes']}: {e}")
                time.sleep(2 ** tentativa)
        manifesto.write_text(json.dumps(visto, indent=1))  # salva a cada arquivo
        time.sleep(pausa_s)
    return arquivos


def consolidar(fonte: str, ufs=config.UFS, pasta: Path | None = None) -> pd.DataFrame:
    """Lê todos os Parquet de uma fonte de uma vez, filtrando as UFs na leitura."""
    import pyarrow.dataset as ds
    pasta = pasta or (config.DATA_RAW / fonte)
    arquivos = sorted(str(p) for p in pasta.glob("*.parquet"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum Parquet em {pasta}. Rode: python 03.scripts/baixar.py")
    dados = ds.dataset(arquivos, format="parquet")
    tab = dados.to_table(filter=ds.field("id_estado").isin(list(ufs)),
                         columns=dados.schema.names + ["__filename"])
    df = tab.to_pandas().rename(columns={"__filename": "arquivo_origem"})
    df.columns = [c.lower() for c in df.columns]
    df["arquivo_origem"] = df["arquivo_origem"].map(lambda p: Path(p).name)
    df["fonte"] = fonte
    return df
