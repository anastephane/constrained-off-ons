"""Testes com casos pequenos montados à mão (resultado conhecido)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04.src"))

from coff import clean, energy, events, metrics, synthetic  # noqa: E402


def _base(n, **cols):
    t = pd.date_range("2025-01-01 00:00", periods=n, freq="30min")
    d = {"id_estado": "RN", "id_subsistema": "NE", "nom_usina": "U1", "id_ons": "U1", "ceg": "X",
         "din_instante": t, "val_geracao": 10.0, "val_geracaoreferencia": 50.0,
         "val_geracaolimitada": np.nan, "val_disponibilidade": 100.0, "fonte": "eolica",
         "nom_pontoconexao": "SE A", "arquivo_origem": "t"}
    d.update(cols)
    return clean.padronizar(pd.DataFrame(d))


def test_energia_usa_meia_hora_e_gnra():
    df = _base(2, val_geracaolimitada=[10.0, np.nan], cod_razaorestricao=["CNF", None],
               val_geracaonaorealizadaapurada=[40.0, np.nan])
    e = energy.calcular_energia(df)
    # 40 MWmed durante 0,5 h = 20 MWh; intervalo sem restrição = 0
    assert e["e_restrita_mwh"].tolist() == [20.0, 0.0]
    assert e["e_cnf"].iloc[0] == 20.0
    assert e["metodo_energia"].tolist() == ["gnra", "sem_restricao"]


def test_fallback_simples_quando_gnra_ausente():
    df = _base(1, val_geracaolimitada=[10.0], cod_razaorestricao=["ENE"])
    e = energy.calcular_energia(df)
    assert e["e_restrita_mwh"].iloc[0] == pytest.approx((50 - 10) * 0.5)
    assert e["metodo_energia"].iloc[0] == "simples"


def test_rateio_por_minutos():
    df = _base(1, val_geracaolimitada=[10.0], cod_razaorestricao=["REL"],
               val_geracaonaorealizadaapurada=[40.0],
               num_minutos_rel=[10], num_minutos_cnf=[20], num_minutos_ene=[0])
    e = energy.calcular_energia(df)
    assert e["e_rel"].iloc[0] == pytest.approx(20 / 3)
    assert e["e_cnf"].iloc[0] == pytest.approx(40 / 3)
    assert e[["e_rel", "e_cnf", "e_ene", "e_par", "e_ni"]].sum(axis=1).iloc[0] == pytest.approx(20)


def test_eventos_quebram_em_lacuna_e_em_razao():
    lim = [10, 10, np.nan, 10, 10, 10]
    raz = ["CNF", "CNF", None, "CNF", "ENE", "ENE"]
    df = energy.calcular_energia(_base(6, val_geracaolimitada=lim, cod_razaorestricao=raz))
    a = events.tabela_eventos(events.rotular_eventos(df))
    assert len(a) == 2 and a["n_intervalos"].tolist() == [2, 3]
    b = events.tabela_eventos(events.rotular_eventos(df, separar_por_razao=True))
    assert len(b) == 3
    assert a["duracao_h"].tolist() == [1.0, 1.5]


def test_franquia_rel():
    # 200 intervalos REL de 30 min = 100 h; franquia eólica 78 h -> 22 h elegíveis
    n = 200
    df = _base(n, val_geracaolimitada=10.0, cod_razaorestricao="REL",
               val_geracaonaorealizadaapurada=40.0, num_minutos_rel=30.0)
    df = energy.calcular_energia(df)
    f = metrics.aplicar_franquia_rel(df)
    assert f["pct_elegivel"].iloc[0] == pytest.approx(22 / 100 * 100)
    assert f["usinas_acima_franquia"].iloc[0] == 1


def test_gini():
    assert metrics.gini([1, 1, 1, 1]) == pytest.approx(0)
    assert metrics.gini([0, 0, 0, 10]) == pytest.approx(0.75)


def test_pipeline_sintetico_conserva_energia():
    df = clean.padronizar(synthetic.gerar("2024-06-01", "2024-06-30"))
    df = energy.calcular_energia(df)
    df = events.rotular_eventos(df)
    ev = events.tabela_eventos(df)
    raz = df[["e_rel", "e_cnf", "e_ene", "e_par", "e_ni"]].sum().sum()
    assert raz == pytest.approx(df["e_restrita_mwh"].sum())
    assert ev["energia_mwh"].sum() == pytest.approx(df["e_restrita_mwh"].sum())
    assert set(df["id_estado"]) == {"PE", "RN", "MA"}
