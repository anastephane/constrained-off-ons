"""Indicadores agregados: temporais, geográficos, operacionais e regulatórios."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config

E_RAZAO = ["e_rel", "e_cnf", "e_ene", "e_par", "e_ni"]


# --------------------------------------------------------------------------
# Temporal
# --------------------------------------------------------------------------
def resumo_mensal(df: pd.DataFrame) -> pd.DataFrame:
    """Energia restringida, geração e taxa de curtailment por mês, UF e fonte."""
    g = df.groupby(["mes", "id_estado", "fonte"])
    out = g[["e_restrita_mwh", "e_ger_mwh", *E_RAZAO, "min_restritos"]].sum()
    out["horas_restritas_usina"] = out.pop("min_restritos") / 60
    out["taxa_curtailment_pct"] = 100 * out["e_restrita_mwh"] / (out["e_ger_mwh"] + out["e_restrita_mwh"])
    out[E_RAZAO + ["e_restrita_mwh", "e_ger_mwh"]] /= 1e3  # GWh
    out = out.rename(columns={c: c.replace("mwh", "gwh") for c in out.columns})
    out = out.rename(columns={c: f"{c}_gwh" for c in E_RAZAO})
    return out.reset_index()


def perfil_hora_mes(df: pd.DataFrame) -> pd.DataFrame:
    """Energia restringida média por intervalo (MWh) em cada hora x mês-do-ano."""
    d = df.assign(mes_ano=df["din_instante"].dt.month, hora_int=df["din_instante"].dt.hour)
    dias = d.groupby(["id_estado", "fonte", "mes_ano"])["din_instante"].apply(lambda s: s.dt.normalize().nunique())
    soma = d.groupby(["id_estado", "fonte", "mes_ano", "hora_int"])["e_restrita_mwh"].sum()
    out = (soma / dias.reindex(soma.index.droplevel("hora_int")).values).rename("mwh_por_dia")
    return out.reset_index()


def participacao_razoes(df: pd.DataFrame, freq: str = "QS") -> pd.DataFrame:
    """Participação (%) de cada razão na energia restringida, por período e UF.

    Usada para testar a hipótese de migração CNF -> ENE.
    """
    d = df.set_index("din_instante")
    g = d.groupby(["id_estado", "fonte", pd.Grouper(freq=freq)])[E_RAZAO].sum()
    tot = g.sum(axis=1)
    pct = 100 * g.div(tot.where(tot > 0), axis=0)
    pct.columns = [c.replace("e_", "pct_").upper().replace("PCT_", "pct_") for c in pct.columns]
    pct["total_gwh"] = tot / 1e3
    return pct.reset_index().rename(columns={"din_instante": "periodo"})


def comparar_regimes(df: pd.DataFrame, marcos: dict[str, str] = config.MARCOS) -> pd.DataFrame:
    """Média mensal de energia restringida e mix de razões entre marcos."""
    cortes = sorted(pd.Timestamp(v) for v in marcos.values())
    rotulos = ["antes de " + cortes[0].strftime("%Y-%m")] + [
        f"{a:%Y-%m} a {b:%Y-%m}" for a, b in zip(cortes, cortes[1:])
    ] + ["após " + cortes[-1].strftime("%Y-%m")]
    bins = [pd.Timestamp.min, *cortes, pd.Timestamp.max]
    m = resumo_mensal(df)
    m["regime"] = pd.cut(m["mes"], bins=bins, labels=rotulos, right=False)
    cols = ["e_restrita_gwh", "e_rel_gwh", "e_cnf_gwh", "e_ene_gwh"]
    out = m.groupby(["id_estado", "fonte", "regime"], observed=True).agg(
        meses=("mes", "nunique"), **{f"{c}_mes": (c, "mean") for c in cols},
        taxa_media_pct=("taxa_curtailment_pct", "mean"),
    )
    return out.round(3).reset_index()


# --------------------------------------------------------------------------
# Geográfico
# --------------------------------------------------------------------------
def gini(x) -> float:
    """Coeficiente de Gini de valores não negativos (0 = igualdade)."""
    x = np.sort(np.asarray(x, dtype=float))
    x = x[x >= 0]
    if len(x) == 0 or x.sum() == 0:
        return np.nan
    n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum()))


def ranking_pontos_conexao(df: pd.DataFrame) -> pd.DataFrame:
    """Energia restringida por ponto de conexão, com participação acumulada (Pareto)."""
    d = df.assign(ponto=df["nom_pontoconexao"].fillna("(sem ponto informado)"))
    g = d.groupby(["id_estado", "ponto"]).agg(
        energia_gwh=("e_restrita_mwh", lambda s: s.sum() / 1e3),
        ger_gwh=("e_ger_mwh", lambda s: s.sum() / 1e3),
        usinas=("id_ons", "nunique"),
        **{f"{c}_gwh": (c, lambda s: s.sum() / 1e3) for c in ["e_rel", "e_cnf", "e_ene"]},
    ).reset_index()
    g["taxa_curtailment_pct"] = 100 * g["energia_gwh"] / (g["energia_gwh"] + g["ger_gwh"])
    g = g.sort_values(["id_estado", "energia_gwh"], ascending=[True, False])
    tot = g.groupby("id_estado")["energia_gwh"].transform("sum")
    g["participacao_pct"] = 100 * g["energia_gwh"] / tot
    g["acumulado_pct"] = g.groupby("id_estado")["participacao_pct"].cumsum()
    return g


def concentracao(df: pd.DataFrame, nivel: str = "id_ons") -> pd.DataFrame:
    """Gini e top-N share da energia restringida por UF (nível usina ou ponto)."""
    linhas = []
    for uf, g in df.groupby("id_estado"):
        e = g.groupby(nivel)["e_restrita_mwh"].sum().sort_values(ascending=False)
        tot = e.sum()
        linhas.append({
            "id_estado": uf, "nivel": nivel, "n": len(e), "gini": round(gini(e.values), 3),
            "top5_pct": round(100 * e.head(5).sum() / tot, 1) if tot else np.nan,
            "top20pct_unidades_pct": round(100 * e.head(max(1, len(e) // 5)).sum() / tot, 1) if tot else np.nan,
        })
    return pd.DataFrame(linhas)


# --------------------------------------------------------------------------
# Regulatório: franquia de REL
# --------------------------------------------------------------------------
def aplicar_franquia_rel(df: pd.DataFrame, franquia_h: dict[str, float] = config.FRANQUIA_REL_H) -> pd.DataFrame:
    """Estima a energia REL potencialmente ressarcível após a franquia anual.

    Para cada usina/conjunto e ano civil, os minutos REL são acumulados em
    ordem cronológica; as primeiras `franquia_h` horas são absorvidas pelo
    gerador. O intervalo que cruza a franquia é rateado proporcionalmente.

    Simplificação: ignora tolerância, consistência de dados e demais regras
    da CCEE. Serve para ordem de grandeza, não para replicar o ESS.
    """
    d = df.loc[df["min_rel"] > 0, ["fonte", "id_ons", "id_estado", "ano", "din_instante", "min_rel", "e_rel"]]
    d = d.sort_values(["fonte", "id_ons", "din_instante"]).copy()
    d["lim_min"] = d["fonte"].map(franquia_h) * 60
    d["acum_fim"] = d.groupby(["fonte", "id_ons", "ano"])["min_rel"].cumsum()
    d["acum_ini"] = d["acum_fim"] - d["min_rel"]
    excedente = (d["acum_fim"] - np.maximum(d["acum_ini"], d["lim_min"])).clip(lower=0)
    d["frac_elegivel"] = np.where(d["min_rel"] > 0, excedente / d["min_rel"], 0).clip(0, 1)
    d["e_rel_elegivel"] = d["e_rel"] * d["frac_elegivel"]

    out = d.groupby(["id_estado", "fonte", "ano"]).agg(
        e_rel_gwh=("e_rel", lambda s: s.sum() / 1e3),
        e_rel_elegivel_gwh=("e_rel_elegivel", lambda s: s.sum() / 1e3),
        usinas_com_rel=("id_ons", "nunique"),
    ).reset_index()
    usinas_acima = (d.groupby(["id_estado", "fonte", "ano", "id_ons"])["min_rel"].sum() / 60
                    > d.groupby(["id_estado", "fonte", "ano", "id_ons"])["lim_min"].first() / 60)
    out = out.merge(usinas_acima.groupby(["id_estado", "fonte", "ano"]).sum().rename("usinas_acima_franquia"),
                    on=["id_estado", "fonte", "ano"])
    out["pct_elegivel"] = 100 * out["e_rel_elegivel_gwh"] / out["e_rel_gwh"].where(out["e_rel_gwh"] > 0)
    return out.round(3)


# --------------------------------------------------------------------------
# Qualidade da referência
# --------------------------------------------------------------------------
def validar_referencia(df: pd.DataFrame, min_ger_mw: float = 1.0) -> pd.DataFrame:
    """Compara referência x geração em intervalos SEM restrição, por usina.

    Se a referência fosse perfeita, viés ~ 0. Viés positivo = referência
    superestima (e portanto superestima a energia restringida).
    """
    d = df[(~df["restrito"]) & df["val_geracaoreferencia"].notna() & (df["val_geracao"] >= min_ger_mw)]
    if d.empty:
        return pd.DataFrame(columns=["fonte", "id_estado", "id_ons", "nom_usina", "n", "vies_pct", "mae_pct"])
    g = d.groupby(["fonte", "id_estado", "id_ons", "nom_usina"])
    out = g.apply(lambda x: pd.Series({
        "n": len(x),
        "vies_pct": 100 * (x["val_geracaoreferencia"] - x["val_geracao"]).sum() / x["val_geracao"].sum(),
        "mae_pct": 100 * (x["val_geracaoreferencia"] - x["val_geracao"]).abs().sum() / x["val_geracao"].sum(),
    }), include_groups=False)
    return out.round(2).reset_index()


# --------------------------------------------------------------------------
# Eventos
# --------------------------------------------------------------------------
def resumo_eventos(ev: pd.DataFrame) -> pd.DataFrame:
    """Estatísticas da distribuição de eventos por UF, fonte e razão dominante."""
    if ev.empty:
        return ev
    g = ev.groupby(["id_estado", "fonte", "razao_dominante"])
    out = g.agg(
        n_eventos=("evento_id", "size"),
        energia_gwh=("energia_mwh", lambda s: s.sum() / 1e3),
        duracao_mediana_h=("duracao_h", "median"),
        duracao_p90_h=("duracao_h", lambda s: s.quantile(0.9)),
        energia_mediana_mwh=("energia_mwh", "median"),
        profundidade_media=("profundidade", "mean"),
        pct_corte_total=("corte_total", lambda s: 100 * s.mean()),
    )
    # quanto da energia vem dos 10 % maiores eventos (cauda pesada?)
    def _top10(s):
        s = s.sort_values(ascending=False)
        return 100 * s.head(max(1, len(s) // 10)).sum() / s.sum() if s.sum() else np.nan
    out["pct_energia_top10pct_eventos"] = g["energia_mwh"].apply(_top10)
    return out.round(2).reset_index()
