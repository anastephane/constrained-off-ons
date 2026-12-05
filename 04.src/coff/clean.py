"""Padronização e checagens de qualidade."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config

NUMERICAS = [
    "val_geracao", "val_geracaolimitada", "val_disponibilidade",
    "val_geracaoreferencia", "val_geracaoreferenciafinal",
    "val_geracaonaorealizadaapurada",
    "num_minutos_rel", "num_minutos_cnf", "num_minutos_ene", "num_minutos_restricao",
]
TEXTO = [
    "id_subsistema", "id_estado", "nom_usina", "id_ons", "ceg",
    "cod_razaorestricao", "cod_origemrestricao", "dsc_restricao",
    "id_pontoconexao", "nom_pontoconexao", "nom_agenteoperador",
]


def padronizar(df: pd.DataFrame) -> pd.DataFrame:
    """Garante o mesmo esquema para eólica e solar e cria colunas derivadas.

    - colunas ausentes num dos conjuntos são criadas como NaN;
    - din_instante vira datetime;
    - flag `restrito`: o intervalo teve limitação comandada ou razão informada;
    - flag `is_conjunto`: linha de conjunto de usinas (Tipo II-C, CEG = '-').
    """
    df = df.copy()
    df.columns = [c.lower() for c in df.columns]
    for c in NUMERICAS:
        if c not in df.columns:
            df[c] = np.nan
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in TEXTO:
        if c not in df.columns:
            df[c] = pd.NA
        df[c] = df[c].astype("string").str.strip()
        df.loc[df[c] == "", c] = pd.NA

    df["din_instante"] = pd.to_datetime(df["din_instante"])
    df["cod_razaorestricao"] = df["cod_razaorestricao"].str.upper()
    df["is_conjunto"] = df["ceg"].eq("-").fillna(False).astype(bool)
    df["restrito"] = (df["val_geracaolimitada"].notna() | df["cod_razaorestricao"].notna()).astype(bool)

    df["ano"] = df["din_instante"].dt.year
    df["mes"] = df["din_instante"].dt.to_period("M").dt.to_timestamp()
    df["hora"] = df["din_instante"].dt.hour + df["din_instante"].dt.minute / 60
    return df


def deduplicar(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove linhas repetidas (mesma usina e mesmo instante).

    Pode acontecer quando o mesmo mês é baixado em datas diferentes.
    Mantém a última ocorrência (versão mais recente do ONS).
    """
    n0 = len(df)
    df = df.sort_values(["arquivo_origem"] if "arquivo_origem" in df else []).drop_duplicates(
        subset=["fonte", "id_ons", "din_instante"], keep="last"
    )
    return df, n0 - len(df)


def relatorio_qualidade(df: pd.DataFrame) -> pd.DataFrame:
    """Tabela de checagens por fonte e UF, para o anexo do relatório."""
    def _q(g: pd.DataFrame) -> pd.Series:
        lim = g["val_geracaolimitada"]
        tol = np.minimum(config.TOLERANCIA_PCT * lim, config.TOLERANCIA_MW)
        return pd.Series({
            "linhas": len(g),
            "usinas_ou_conjuntos": g["id_ons"].nunique(),
            "conjuntos_tipo_IIC": g.loc[g["is_conjunto"], "id_ons"].nunique(),
            "pct_intervalos_restritos": 100 * g["restrito"].mean(),
            "pct_restritos_sem_razao": 100 * (g["restrito"] & g["cod_razaorestricao"].isna()).sum()
            / max(g["restrito"].sum(), 1),
            "pct_ref_nula_em_restritos": 100 * (g["restrito"] & g["val_geracaoreferencia"].isna()).sum()
            / max(g["restrito"].sum(), 1),
            "pct_ger_acima_disp": 100 * (g["val_geracao"] > 1.02 * g["val_disponibilidade"]).mean(),
            "pct_fora_tolerancia": 100 * ((g["val_geracao"] - lim) > tol).sum() / max(lim.notna().sum(), 1),
            "pct_com_dsc_restricao": 100 * g.loc[g["restrito"], "dsc_restricao"].notna().mean()
            if g["restrito"].any() else np.nan,
            "inicio": g["din_instante"].min(),
            "fim": g["din_instante"].max(),
        })
    out = df.groupby(["fonte", "id_estado"]).apply(_q, include_groups=False)
    num = out.columns.difference(["inicio", "fim"])
    out[num] = out[num].astype(float).round(2)
    return out
