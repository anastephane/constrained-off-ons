"""Agrupamento de intervalos restritos em eventos.

Definição adotada (documentar no relatório):
    Um EVENTO é uma sequência de intervalos semi-horários consecutivos, numa
    mesma usina/conjunto (`id_ons`), todos com restrição. Com
    `separar_por_razao=True`, uma mudança de `cod_razaorestricao` também
    inicia um novo evento.

Isso difere de contar linhas da base (cada linha = 30 min), que é o que
alguns trabalhos chamam de "eventos".
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config

PASSO = pd.Timedelta(minutes=30)


def rotular_eventos(df: pd.DataFrame, separar_por_razao: bool = False) -> pd.DataFrame:
    """Acrescenta `evento_id` (NaN fora de restrição) a cada intervalo."""
    df = df.sort_values(["fonte", "id_ons", "din_instante"]).copy()
    r = df[df["restrito"]].copy()
    if r.empty:
        df["evento_id"] = np.nan
        return df

    chave = ["fonte", "id_ons"]
    mudou_usina = (r[chave].astype(object) != r[chave].astype(object).shift()).any(axis=1)
    salto = r["din_instante"].diff() != PASSO
    novo = mudou_usina | salto
    if separar_por_razao:
        razao = r["cod_razaorestricao"].fillna("NI").astype(object)
        novo |= razao != razao.shift()
    r["evento_id"] = novo.astype("int64").cumsum()
    df["evento_id"] = r["evento_id"]
    return df


def tabela_eventos(df: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por evento, com duração, energia, profundidade e razão dominante."""
    r = df[df["evento_id"].notna()].copy()
    if r.empty:
        return pd.DataFrame()

    def _primeiro(s: pd.Series):
        s = s.dropna()
        return s.iloc[0] if len(s) else pd.NA

    agg = r.groupby("evento_id").agg(
        fonte=("fonte", "first"),
        id_ons=("id_ons", "first"),
        nom_usina=("nom_usina", "first"),
        id_estado=("id_estado", "first"),
        id_subsistema=("id_subsistema", "first"),
        nom_pontoconexao=("nom_pontoconexao", _primeiro),
        nom_agenteoperador=("nom_agenteoperador", "first"),
        inicio=("din_instante", "min"),
        fim=("din_instante", "max"),
        n_intervalos=("din_instante", "size"),
        energia_mwh=("e_restrita_mwh", "sum"),
        e_rel=("e_rel", "sum"),
        e_cnf=("e_cnf", "sum"),
        e_ene=("e_ene", "sum"),
        e_par=("e_par", "sum"),
        e_ni=("e_ni", "sum"),
        ger_mwh=("e_ger_mwh", "sum"),
        ref_mwh=("e_ref_mwh", "sum"),
        lim_min_mw=("val_geracaolimitada", "min"),
        origem=("cod_origemrestricao", _primeiro),
        razao_codigo=("cod_razaorestricao", lambda s: s.mode().iloc[0] if s.notna().any() else "NI"),
        dsc_restricao=("dsc_restricao", _primeiro),
    )
    agg["fim"] = agg["fim"] + PASSO  # fim exclusivo do último intervalo
    agg["duracao_h"] = agg["n_intervalos"] * config.INTERVALO_H
    agg["profundidade"] = np.where(agg["ref_mwh"] > 0, 1 - agg["ger_mwh"] / agg["ref_mwh"], np.nan)
    agg["profundidade"] = agg["profundidade"].clip(0, 1)
    agg["corte_total"] = agg["lim_min_mw"].eq(0)
    agg["hora_inicio"] = agg["inicio"].dt.hour + agg["inicio"].dt.minute / 60

    por_razao = agg[["e_rel", "e_cnf", "e_ene", "e_par", "e_ni"]]
    dominante = por_razao.idxmax(axis=1).str.replace("e_", "").str.upper()
    agg["razao_dominante"] = np.where(por_razao.sum(axis=1) > 0, dominante, agg["razao_codigo"])
    return agg.reset_index()
