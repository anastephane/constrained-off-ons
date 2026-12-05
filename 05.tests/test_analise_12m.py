"""Testes do script de análise dos últimos 12 meses (menu, janela e regiões)."""
import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "04.src"))

from coff import config, synthetic  # noqa: E402

spec = importlib.util.spec_from_file_location("analise_12m", RAIZ / "03.scripts" / "analise_12m.py")
a12 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a12)

DISP = pd.DataFrame({"id_estado": ["MA", "PE", "RN", "BA"], "id_subsistema": ["N", "NE", "NE", "NE"]})


def test_janela_descarta_mes_corrente_e_pega_12():
    meses = [str(p) for p in pd.period_range("2025-01", "2026-12", freq="M")]
    j = a12.janela_12m(meses, hoje=pd.Timestamp("2026-12-05"))
    assert j[0] == "2025-12" and j[-1] == "2026-11" and len(j) == 12


def test_janela_com_meses_faltando():
    j = a12.janela_12m(["2026-09", "2026-10", "2026-11"], hoje=pd.Timestamp("2026-12-05"))
    assert j == ["2026-09", "2026-10", "2026-11"]


@pytest.mark.parametrize("texto,rotulo,ufs", [
    ("rn", "RN", ["RN"]),
    ("RN, PE", "PE_RN", ["PE", "RN"]),
    ("SUB:NE", "SUB_NE", ["BA", "PE", "RN"]),
    ("BR", "SIN", ["BA", "MA", "PE", "RN"]),
])
def test_interpretar_regiao(texto, rotulo, ufs):
    assert a12.interpretar_regiao(texto, DISP) == (rotulo, ufs)


def test_regiao_invalida():
    with pytest.raises(ValueError):
        a12.interpretar_regiao("XX", DISP)


@pytest.fixture
def raw_falso(monkeypatch, tmp_path):
    df = synthetic.gerar("2025-10-01", "2026-12-04")
    for f, g in df.groupby("fonte"):
        d = tmp_path / f
        d.mkdir()
        for m, gm in g.groupby(g.din_instante.dt.strftime("%Y_%m")):
            nome = f"RESTRICAO_COFF_{'EOLICA' if f == 'eolica' else 'FOTOVOLTAICA'}_{m}.parquet"
            gm.drop(columns=["fonte", "arquivo_origem"]).to_parquet(d / nome, index=False)
    monkeypatch.setattr(config, "DATA_RAW", tmp_path)
    return tmp_path


def test_menu_com_respostas_simuladas(raw_falso):
    respostas = iter(["9", "1", "2"])  # opção inválida, depois eólica, depois 2º estado da lista
    fontes, regiao = a12.menu(entrada=lambda _: next(respostas))
    assert fontes == ["eolica"]
    assert regiao == "RN"  # lista do menu: 1) PE  2) RN  3) MA ...


def test_carregar_usa_so_a_janela(raw_falso, monkeypatch):
    monkeypatch.setattr(pd.Timestamp, "today", staticmethod(lambda: pd.Timestamp("2026-12-05")))
    df, meses = a12.carregar(["eolica"], ["RN"])
    assert meses[0] == "2025-12" and meses[-1] == "2026-11"
    assert set(df["id_estado"]) == {"RN"}
