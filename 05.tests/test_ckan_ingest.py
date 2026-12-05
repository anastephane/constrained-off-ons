"""Testa catálogo CKAN + download incremental + consolidação, com a rede simulada."""
import io
import json
import sys
import urllib.request
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04.src"))

from coff import ckan, config, ingest, synthetic  # noqa: E402

BASE = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset/restricao_coff_eolica_tm"


@pytest.fixture
def rede_falsa(monkeypatch, tmp_path):
    """Simula a API CKAN (package_show) e os arquivos no S3."""
    df = synthetic.gerar("2024-04-01", "2024-05-31")
    df = df[df.fonte == "eolica"].drop(columns=["fonte", "arquivo_origem"])
    df["din_instante"] = df["din_instante"].astype(str)
    arquivos, recursos = {}, []
    for mes, g in df.groupby(df.din_instante.str[:7]):
        nome = f"RESTRICAO_COFF_EOLICA_{mes.replace('-', '_')}"
        buf = io.BytesIO(); g.to_parquet(buf, index=False)
        arquivos[f"{BASE}/{nome}.parquet"] = buf.getvalue()
        for fmt in ("PARQUET", "CSV"):
            recursos.append({"id": f"{mes}-{fmt}", "name": f"Restricoes_coff_eolicas-{mes}", "format": fmt,
                             "url": f"{BASE}/{nome}.{fmt.lower()}", "last_modified": "2026-12-01T10:00:00"})
    estado = {"downloads": 0, "recursos": recursos}

    def urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        if "package_show" in url:
            corpo = json.dumps({"success": True, "result": {"resources": estado["recursos"]}}).encode()
        else:
            estado["downloads"] += 1
            corpo = arquivos[url]
        r = io.BytesIO(corpo); r.__enter__ = lambda: r; r.__exit__ = lambda *a: None
        return r

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(config, "DATA_RAW", tmp_path)
    return estado


def test_recursos_filtra_formato_e_ordena(rede_falsa):
    rec = ckan.recursos("restricao_coff_eolica_usi")
    assert [r["mes"] for r in rec] == ["2024-04", "2024-05"]
    assert all(r["url"].endswith(".parquet") for r in rec)


def test_download_incremental(rede_falsa):
    ingest.baixar("eolica", pausa_s=0)
    assert rede_falsa["downloads"] == 2
    ingest.baixar("eolica", pausa_s=0)            # nada mudou: não baixa de novo
    assert rede_falsa["downloads"] == 2
    rede_falsa["recursos"][0]["last_modified"] = "2026-12-05T08:00:00"  # ONS revisou abril
    ingest.baixar("eolica", pausa_s=0)
    assert rede_falsa["downloads"] == 3


def test_consolidar_filtra_ufs(rede_falsa):
    ingest.baixar("eolica", pausa_s=0)
    df = ingest.consolidar("eolica", ufs=("RN",))
    assert set(df["id_estado"]) == {"RN"}
    assert set(df["arquivo_origem"]) == {"RESTRICAO_COFF_EOLICA_2024_04.parquet",
                                         "RESTRICAO_COFF_EOLICA_2024_05.parquet"}
    assert pd.to_datetime(df["din_instante"]).dt.month.isin([4, 5]).all()
