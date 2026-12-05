"""Exporta os dados tratados num MODELO ESTRELA para o Power BI.

Lê a saída do run_pipeline.py (intervalos.parquet e eventos.parquet) e grava
em 01.data/powerbi/ tabelas prontas para importar:

  dimensões                     fatos
  ---------                     -----
  dim_usina                     fato_diario         (usina x dia)
  dim_calendario                fato_razao          (usina x dia x razão, formato longo)
  dim_razao                     fato_hora_mes       (usina x mês x hora do dia)
                                fato_eventos        (um registro por evento)
                                fato_franquia       (usina x ano: REL e parcela elegível)

Uso:
    python 03.scripts/run_pipeline.py --fim 2026-11      # 1) gera os dados tratados
    python 03.scripts/exportar_powerbi.py                # 2) exporta para o Power BI
    python 03.scripts/exportar_powerbi.py --csv          # também em CSV (UTF-8, ponto decimal)
    python 03.scripts/exportar_powerbi.py --origem sens_razao   # usa outra rodada (--saida)

Não altera nenhum outro arquivo do projeto.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04.src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from coff import config  # noqa: E402

NOME_UF = {"PE": "Pernambuco", "RN": "Rio Grande do Norte", "MA": "Maranhão", "BA": "Bahia", "CE": "Ceará",
           "PI": "Piauí", "PB": "Paraíba", "SE": "Sergipe", "AL": "Alagoas", "RS": "Rio Grande do Sul",
           "SC": "Santa Catarina", "PR": "Paraná", "MG": "Minas Gerais", "SP": "São Paulo", "RJ": "Rio de Janeiro",
           "TO": "Tocantins", "GO": "Goiás", "MS": "Mato Grosso do Sul", "MT": "Mato Grosso", "PA": "Pará"}
NOME_SUB = {"NE": "Nordeste", "N": "Norte", "SE": "Sudeste/Centro-Oeste", "S": "Sul"}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
RAZOES = pd.DataFrame({
    "razao": ["REL", "CNF", "ENE", "PAR", "NI"],
    "descricao": ["Indisponibilidade externa (elétrica)", "Confiabilidade elétrica", "Razão energética",
                  "Restrição do parecer de acesso", "Não informada"],
    "ressarcivel": ["Sim (após franquia)", "Não", "Não", "Não", "Não"],
    "ordem": [1, 2, 3, 4, 5],
    "cor_hex": [config.CORES_RAZAO[r] for r in ["REL", "CNF", "ENE", "PAR", "NI"]],
})
FAIXAS_DUR = [(0.5, "até 30 min"), (1, "30 min–1 h"), (2, "1–2 h"), (4, "2–4 h"), (8, "4–8 h"),
              (16, "8–16 h"), (24, "16–24 h"), (48, "1–2 dias"), (np.inf, "mais de 2 dias")]


def arred(f: pd.DataFrame, n: int = 4) -> pd.DataFrame:
    num = f.select_dtypes("number").columns
    f[num] = f[num].round(n)
    return f


def chave(df: pd.DataFrame) -> pd.Series:
    return df["fonte"].astype(str) + "|" + df["id_ons"].astype(str)


def dim_usina(df: pd.DataFrame) -> pd.DataFrame:
    g = df.sort_values("din_instante").groupby(["fonte", "id_ons"])
    d = g.agg(nom_usina=("nom_usina", "last"), id_estado=("id_estado", "last"),
              id_subsistema=("id_subsistema", "last"), nom_pontoconexao=("nom_pontoconexao", "last"),
              id_pontoconexao=("id_pontoconexao", "last"), nom_agenteoperador=("nom_agenteoperador", "last"),
              ceg=("ceg", "last"), is_conjunto=("is_conjunto", "last"),
              disponibilidade_media_mw=("val_disponibilidade", "mean"),
              primeiro_registro=("din_instante", "min"), ultimo_registro=("din_instante", "max")).reset_index()
    d.insert(0, "chave_usina", chave(d))
    d["fonte_nome"] = d["fonte"].map({"eolica": "Eólica", "solar": "Solar"})
    d["nom_estado"] = d["id_estado"].map(NOME_UF).fillna(d["id_estado"])
    d["nom_subsistema"] = d["id_subsistema"].map(NOME_SUB).fillna(d["id_subsistema"])
    d["tipo"] = np.where(d["is_conjunto"], "Conjunto (Tipo II-C)", "Usina")
    d["nom_pontoconexao"] = d["nom_pontoconexao"].fillna("(sem ponto informado)")
    d["pais"] = "Brasil"  # ajuda o visual de mapa
    d["disponibilidade_media_mw"] = d["disponibilidade_media_mw"].round(1)
    return d


def dim_calendario(inicio: pd.Timestamp, fim: pd.Timestamp, hoje: pd.Timestamp) -> pd.DataFrame:
    d = pd.DataFrame({"data": pd.date_range(inicio.normalize(), fim.normalize(), freq="D")})
    d["ano"] = d["data"].dt.year
    d["mes_num"] = d["data"].dt.month
    d["mes_nome"] = d["mes_num"].map(lambda m: MESES[m - 1])
    d["ano_mes"] = d["data"].dt.to_period("M").dt.to_timestamp()
    d["ano_mes_txt"] = d["mes_nome"] + "/" + (d["ano"] % 100).astype(str).str.zfill(2)
    d["ano_mes_ordem"] = d["ano"] * 100 + d["mes_num"]
    d["trimestre"] = "T" + d["data"].dt.quarter.astype(str)
    d["ano_trimestre"] = d["ano"].astype(str) + " " + d["trimestre"]
    d["dia_semana"] = d["data"].dt.dayofweek.map(dict(enumerate(["seg", "ter", "qua", "qui", "sex", "sáb", "dom"])))
    d["fim_de_semana"] = d["data"].dt.dayofweek >= 5
    d["safra_ventos"] = np.where(d["mes_num"] >= 7, "jul–dez (safra)", "jan–jun")

    mes_atual = hoje.to_period("M").to_timestamp()
    d["mes_completo"] = d["ano_mes"] < mes_atual
    ult = d.loc[d["mes_completo"], "ano_mes"].max()
    d["ultimos_12m"] = d["mes_completo"] & (d["ano_mes"] > ult - pd.DateOffset(months=12)) if pd.notna(ult) else False

    cortes = sorted((pd.Timestamp(v), k) for k, v in config.MARCOS.items())
    rot = [f"0) antes de {cortes[0][0]:%m/%Y}"] + [
        f"{i + 1}) {a:%m/%Y} a {b:%m/%Y}" for i, ((a, _), (b, _)) in enumerate(zip(cortes, cortes[1:]))
    ] + [f"{len(cortes)}) após {cortes[-1][0]:%m/%Y}"]
    d["regime"] = pd.cut(d["data"], [pd.Timestamp.min] + [c[0] for c in cortes] + [pd.Timestamp.max],
                         labels=rot, right=False).astype(str)
    return d


def preparar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["chave_usina"] = chave(df)
    df["data"] = df["din_instante"].dt.normalize()
    lim = df["val_geracaolimitada"]
    tol = np.minimum(config.TOLERANCIA_PCT * lim, config.TOLERANCIA_MW)
    df["fora_tol"] = (lim.notna() & ((df["val_geracao"] - lim) > tol)).astype(int)
    df["disp_mwh"] = df["val_disponibilidade"].fillna(0) * config.INTERVALO_H
    df["restrito_int"] = df["restrito"].astype(int)
    return df


def fato_diario(df: pd.DataFrame) -> pd.DataFrame:
    f = df.groupby(["chave_usina", "data"]).agg(
        geracao_mwh=("e_ger_mwh", "sum"), referencia_mwh=("e_ref_mwh", "sum"),
        disponibilidade_mwh=("disp_mwh", "sum"), energia_restrita_mwh=("e_restrita_mwh", "sum"),
        energia_gnra_mwh=("e_gnra_mwh", "sum"), energia_simples_mwh=("e_simples_mwh", "sum"),
        minutos_restritos=("min_restritos", "sum"), intervalos=("restrito_int", "size"),
        intervalos_restritos=("restrito_int", "sum"), intervalos_fora_tolerancia=("fora_tol", "sum"),
    ).reset_index()
    f["horas_restritas"] = f.pop("minutos_restritos") / 60
    return arred(f)


def fato_razao(df: pd.DataFrame) -> pd.DataFrame:
    cols = {"e_rel": "REL", "e_cnf": "CNF", "e_ene": "ENE", "e_par": "PAR", "e_ni": "NI"}
    g = df[df["restrito"]].groupby(["chave_usina", "data"])[list(cols)].sum().reset_index()
    f = g.melt(id_vars=["chave_usina", "data"], var_name="razao", value_name="energia_mwh")
    f["razao"] = f["razao"].map(cols)
    return arred(f[f["energia_mwh"] > 0].reset_index(drop=True))


def fato_hora_mes(df: pd.DataFrame) -> pd.DataFrame:
    r = df[df["restrito"]].assign(ano_mes=df["din_instante"].dt.to_period("M").dt.to_timestamp(),
                                  hora=df["din_instante"].dt.hour)
    f = r.groupby(["chave_usina", "ano_mes", "hora"]).agg(
        energia_restrita_mwh=("e_restrita_mwh", "sum"), energia_rel_mwh=("e_rel", "sum"),
        energia_cnf_mwh=("e_cnf", "sum"), energia_ene_mwh=("e_ene", "sum"),
        intervalos_restritos=("restrito_int", "sum")).reset_index()
    return arred(f)


def fato_eventos(ev: pd.DataFrame) -> pd.DataFrame:
    if ev.empty:
        return ev
    f = ev.copy()
    f["chave_usina"] = chave(f)
    f["data"] = pd.to_datetime(f["inicio"]).dt.normalize()
    lim = [x[0] for x in FAIXAS_DUR]
    f["faixa_duracao"] = pd.cut(f["duracao_h"], [0] + lim, labels=[x[1] for x in FAIXAS_DUR], right=True).astype(str)
    f["faixa_duracao_ordem"] = pd.cut(f["duracao_h"], [0] + lim, labels=range(1, len(lim) + 1), right=True).astype(int)
    f["corte_total"] = np.where(f["corte_total"], "Sim", "Não")
    cols = ["evento_id", "chave_usina", "data", "inicio", "fim", "duracao_h", "faixa_duracao", "faixa_duracao_ordem",
            "energia_mwh", "e_rel", "e_cnf", "e_ene", "e_par", "e_ni", "ger_mwh", "ref_mwh", "profundidade",
            "corte_total", "razao_dominante", "origem", "hora_inicio", "dsc_restricao"]
    f = f[[c for c in cols if c in f.columns]].rename(columns={"razao_dominante": "razao"})
    f["evento_id"] = f["evento_id"].astype(int)
    num = f.select_dtypes("number").columns
    f[num] = f[num].round(4)
    return f


def fato_franquia(df: pd.DataFrame) -> pd.DataFrame:
    d = df.loc[df["min_rel"] > 0, ["chave_usina", "fonte", "din_instante", "min_rel", "e_rel"]]
    d = d.sort_values(["chave_usina", "din_instante"]).copy()
    d["ano"] = d["din_instante"].dt.year
    d["lim"] = d["fonte"].map(config.FRANQUIA_REL_H) * 60
    d["acum_fim"] = d.groupby(["chave_usina", "ano"])["min_rel"].cumsum()
    d["acum_ini"] = d["acum_fim"] - d["min_rel"]
    exc = (d["acum_fim"] - np.maximum(d["acum_ini"], d["lim"])).clip(lower=0)
    d["e_eleg"] = d["e_rel"] * (exc / d["min_rel"]).clip(0, 1)
    f = d.groupby(["chave_usina", "ano"]).agg(horas_rel=("min_rel", lambda s: s.sum() / 60),
                                              energia_rel_mwh=("e_rel", "sum"),
                                              energia_rel_elegivel_mwh=("e_eleg", "sum"),
                                              franquia_h=("lim", lambda s: s.iloc[0] / 60)).reset_index()
    f["acima_da_franquia"] = np.where(f["horas_rel"] > f["franquia_h"], "Sim", "Não")
    return arred(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--origem", default="", help="subpasta de 01.data/processed (a --saida do run_pipeline)")
    ap.add_argument("--destino", default="powerbi", help="subpasta de 01.data (padrão: powerbi)")
    ap.add_argument("--csv", action="store_true", help="grava também CSV (UTF-8, vírgula, ponto decimal)")
    args = ap.parse_args()

    origem = config.DATA_PROCESSED / args.origem
    arq_int, arq_ev = origem / "intervalos.parquet", origem / "eventos.parquet"
    if not arq_int.exists():
        sys.exit(f"Não achei {arq_int}. Rode antes: python 03.scripts/run_pipeline.py")
    destino = config.DATA / args.destino
    destino.mkdir(parents=True, exist_ok=True)

    print(f"lendo {arq_int} ...")
    df = preparar(pd.read_parquet(arq_int))
    ev = pd.read_parquet(arq_ev) if arq_ev.exists() else pd.DataFrame()

    tabelas = {
        "dim_usina": dim_usina(df),
        "dim_calendario": dim_calendario(df["din_instante"].min(), df["din_instante"].max(), pd.Timestamp.today()),
        "dim_razao": RAZOES,
        "fato_diario": fato_diario(df),
        "fato_razao": fato_razao(df),
        "fato_hora_mes": fato_hora_mes(df),
        "fato_eventos": fato_eventos(ev),
        "fato_franquia": fato_franquia(df),
    }

    # checagem de consistência: a energia tem de bater entre as tabelas
    tot = df["e_restrita_mwh"].sum()
    for nome, col in [("fato_diario", "energia_restrita_mwh"), ("fato_razao", "energia_mwh"),
                      ("fato_hora_mes", "energia_restrita_mwh"), ("fato_eventos", "energia_mwh")]:
        t = tabelas[nome]
        if not t.empty and not np.isclose(t[col].sum(), tot, rtol=1e-3):
            print(f"  ATENÇÃO: {nome}.{col} = {t[col].sum():,.1f} MWh difere do total {tot:,.1f} MWh")

    for nome, t in tabelas.items():
        t.to_parquet(destino / f"{nome}.parquet", index=False)
        if args.csv:
            t.to_csv(destino / f"{nome}.csv", index=False, encoding="utf-8-sig")
        print(f"  {nome:<16} {len(t):>9,} linhas")
    print(f"\nTotal de energia restringida: {tot / 1e3:,.1f} GWh | tabelas em {destino}")


if __name__ == "__main__":
    main()
