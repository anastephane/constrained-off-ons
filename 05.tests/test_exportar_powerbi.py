"""Testa a exportação do modelo estrela para o Power BI (dados sintéticos)."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "04.src"))

from coff import clean, energy, events, synthetic  # noqa: E402

spec = importlib.util.spec_from_file_location("exp_pbi", RAIZ / "03.scripts" / "exportar_powerbi.py")
pbi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pbi)


def _dados():
    df = energy.calcular_energia(clean.padronizar(synthetic.gerar("2024-06-01", "2024-07-31")))
    df = events.rotular_eventos(df)
    return pbi.preparar(df), events.tabela_eventos(df)


def test_energia_bate_entre_tabelas():
    df, ev = _dados()
    tot = df["e_restrita_mwh"].sum()
    assert np.isclose(pbi.fato_diario(df)["energia_restrita_mwh"].sum(), tot, rtol=1e-6)
    assert np.isclose(pbi.fato_razao(df)["energia_mwh"].sum(), tot, rtol=1e-6)
    assert np.isclose(pbi.fato_hora_mes(df)["energia_restrita_mwh"].sum(), tot, rtol=1e-6)
    assert np.isclose(pbi.fato_eventos(ev)["energia_mwh"].sum(), tot, rtol=1e-6)


def test_chaves_e_calendario():
    df, ev = _dados()
    dim = pbi.dim_usina(df)
    assert dim["chave_usina"].is_unique
    for fato in (pbi.fato_diario(df), pbi.fato_razao(df), pbi.fato_eventos(ev)):
        assert set(fato["chave_usina"]) <= set(dim["chave_usina"])
    cal = pbi.dim_calendario(df["din_instante"].min(), df["din_instante"].max(), pd.Timestamp("2024-07-15"))
    assert cal["data"].is_unique and len(cal) == 61
    assert not cal.loc[cal["ano_mes"] == "2024-07-01", "mes_completo"].any()  # mês corrente não é completo
    assert set(pbi.fato_razao(df)["razao"]) <= set(pbi.RAZOES["razao"])
