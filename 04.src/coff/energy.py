"""Quantificação da energia restringida por intervalo e por razão."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def calcular_energia(df: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta colunas de energia (MWh) a cada intervalo semi-horário.

    Duas estimativas são mantidas lado a lado, para comparação:

    - `e_gnra_mwh`: campo apurado pelo ONS (val_geracaonaorealizadaapurada).
    - `e_simples_mwh`: max(ref - ger, 0) quando há limitação comandada
      (abordagem de Küsel / Barbaresco, 2025).

    `e_restrita_mwh` usa a GNRa quando disponível e cai para a simples
    caso contrário (coluna `metodo_energia` registra qual foi usada).

    A energia é rateada entre razões (`e_rel`, `e_cnf`, `e_ene`, `e_par`, `e_ni`)
    pela fração de minutos de cada razão no intervalo; sem minutos informados,
    vai integralmente para `cod_razaorestricao`.
    """
    df = df.copy()
    h = config.INTERVALO_H

    df["e_ger_mwh"] = df["val_geracao"].fillna(0) * h
    df["e_ref_mwh"] = df["val_geracaoreferencia"] * h

    gnra = df["val_geracaonaorealizadaapurada"].clip(lower=0) * h
    simples = (df["val_geracaoreferencia"] - df["val_geracao"]).clip(lower=0) * h
    simples = simples.where(df["val_geracaolimitada"].notna(), 0.0)
    df["e_gnra_mwh"] = gnra.where(df["restrito"], 0.0)
    df["e_simples_mwh"] = simples.fillna(0.0)

    usa_gnra = df["restrito"] & gnra.notna()
    df["e_restrita_mwh"] = np.where(usa_gnra, df["e_gnra_mwh"],
                                    np.where(df["restrito"], df["e_simples_mwh"], 0.0))
    df["e_restrita_mwh"] = df["e_restrita_mwh"].fillna(0.0)
    df["metodo_energia"] = np.select([usa_gnra, df["restrito"]], ["gnra", "simples"], "sem_restricao")

    # ---- rateio por razão ----
    mins = df[["num_minutos_rel", "num_minutos_cnf", "num_minutos_ene"]].fillna(0).clip(lower=0)
    soma = mins.sum(axis=1)
    cod = df["cod_razaorestricao"].fillna("NI")
    e = df["e_restrita_mwh"]

    usa_minutos = (soma > 0) & (cod != "PAR")
    for razao, col in (("REL", "num_minutos_rel"), ("CNF", "num_minutos_cnf"), ("ENE", "num_minutos_ene")):
        por_min = e * mins[col] / soma.where(soma > 0, 1)
        por_cod = e.where(cod == razao, 0.0)
        df[f"e_{razao.lower()}"] = np.where(usa_minutos, por_min, por_cod)
    df["e_par"] = e.where(cod == "PAR", 0.0)
    conhecidas = ~cod.isin(config.RAZOES)
    df["e_ni"] = e.where(conhecidas & ~usa_minutos, 0.0)

    # minutos restritos (para horas de restrição e franquia)
    df["min_restritos"] = df["num_minutos_restricao"].where(
        df["num_minutos_restricao"].notna(), np.where(df["restrito"], 30, 0)
    ).fillna(0)
    df["min_rel"] = np.where(df["num_minutos_rel"].notna(), df["num_minutos_rel"],
                             np.where(cod == "REL", df["min_restritos"], 0))
    return df


def comparar_metodos(df: pd.DataFrame) -> pd.DataFrame:
    """GNRa (ONS) x estimativa simples, por fonte e UF — resultado em si."""
    g = df[df["restrito"]].groupby(["fonte", "id_estado"])
    out = g[["e_gnra_mwh", "e_simples_mwh"]].sum() / 1e3  # GWh
    out.columns = ["gnra_gwh", "simples_gwh"]
    out["dif_pct"] = 100 * (out["simples_gwh"] / out["gnra_gwh"] - 1)
    return out.round(2)
