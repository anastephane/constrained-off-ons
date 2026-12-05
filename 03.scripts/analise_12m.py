"""Análise separada dos ÚLTIMOS 12 MESES COMPLETOS, com menu de escolha da região.

Não altera a execução principal (run_pipeline.py): lê os arquivos já baixados
em 01.data/raw (Brasil inteiro) e grava tudo em subpastas próprias:
    01.data/processed/ultimos_12m/<regiao>/
    02.reports/figures/ultimos_12m/<regiao>/

Uso:
    python 03.scripts/analise_12m.py                      # abre o menu
    python 03.scripts/analise_12m.py --regiao RN          # sem menu (um estado)
    python 03.scripts/analise_12m.py --regiao PE,RN --fonte eolica
    python 03.scripts/analise_12m.py --regiao SUB:NE      # subsistema Nordeste

Pré-requisito: python 03.scripts/baixar.py
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04.src"))

import pandas as pd  # noqa: E402
import pyarrow.dataset as ds  # noqa: E402

from coff import clean, config, energy, events, metrics, plots  # noqa: E402

FONTES = {"1": ["eolica"], "2": ["solar"], "3": ["eolica", "solar"]}
NOME_SUB = {"NE": "Nordeste", "N": "Norte", "SE": "Sudeste/Centro-Oeste", "S": "Sul"}
PADRAO_ARQ = re.compile(r"_(\d{4})_(\d{2})\.parquet$")


# --------------------------------------------------------------------------
# Arquivos e janela de 12 meses
# --------------------------------------------------------------------------
def arquivos_por_mes(fonte: str) -> dict[str, Path]:
    """{'2026-11': Path(...)} com os Parquet mensais baixados de uma fonte."""
    out = {}
    for p in (config.DATA_RAW / fonte).glob("*.parquet"):
        m = PADRAO_ARQ.search(p.name)
        if m:
            out[f"{m[1]}-{m[2]}"] = p
    return dict(sorted(out.items()))


def janela_12m(meses: list[str], hoje: pd.Timestamp | None = None) -> list[str]:
    """Os 12 últimos meses COMPLETOS disponíveis.

    O mês corrente (ainda em atualização pelo ONS) é descartado.
    """
    hoje = hoje or pd.Timestamp.today()
    mes_atual = hoje.strftime("%Y-%m")
    completos = [m for m in meses if m < mes_atual]
    if not completos:
        return []
    fim = pd.Period(completos[-1], "M")
    alvo = {str(fim - i) for i in range(12)}
    return [m for m in completos if m in alvo]


# --------------------------------------------------------------------------
# Regiões disponíveis (lidas dos próprios arquivos)
# --------------------------------------------------------------------------
def regioes_disponiveis(fontes: list[str]) -> pd.DataFrame:
    """UFs e subsistemas presentes nos arquivos mais recentes de cada fonte."""
    partes = []
    for f in fontes:
        arqs = arquivos_por_mes(f)
        if not arqs:
            continue
        ultimo = list(arqs.values())[-1]
        t = ds.dataset(str(ultimo), format="parquet").to_table(columns=["id_estado", "id_subsistema"])
        partes.append(t.to_pandas().drop_duplicates())
    if not partes:
        return pd.DataFrame(columns=["id_estado", "id_subsistema"])
    return pd.concat(partes).drop_duplicates().sort_values(["id_subsistema", "id_estado"]).reset_index(drop=True)


def interpretar_regiao(texto: str, disponiveis: pd.DataFrame) -> tuple[str, list[str]]:
    """'RN' | 'PE,RN' | 'SUB:NE' | 'BR'  ->  (rótulo, lista de UFs)."""
    t = texto.strip().upper().replace(" ", "")
    ufs_validas = set(disponiveis["id_estado"])
    if t in ("BR", "SIN", "TODOS"):
        return "SIN", sorted(ufs_validas)
    if t.startswith("SUB:"):
        sub = t[4:]
        ufs = sorted(disponiveis.loc[disponiveis["id_subsistema"] == sub, "id_estado"])
        if not ufs:
            raise ValueError(f"Subsistema '{sub}' não encontrado. Opções: {sorted(set(disponiveis['id_subsistema']))}")
        return f"SUB_{sub}", ufs
    ufs = [u for u in t.split(",") if u]
    invalidas = [u for u in ufs if u not in ufs_validas]
    if invalidas or not ufs:
        raise ValueError(f"UF(s) inválida(s): {invalidas or texto}. Disponíveis: {sorted(ufs_validas)}")
    return "_".join(sorted(ufs)), sorted(ufs)


# --------------------------------------------------------------------------
# Menu interativo
# --------------------------------------------------------------------------
def _perguntar(prompt: str, validas: set[str], entrada=input) -> str:
    while True:
        r = entrada(prompt).strip()
        if r in validas:
            return r
        print(f"  Opção inválida. Escolha entre: {', '.join(sorted(validas))}")


def menu(entrada=input) -> tuple[list[str], str]:
    """Pergunta fonte e região. Devolve (fontes, texto_da_regiao)."""
    print("\n=== Análise dos últimos 12 meses — constrained-off (ONS) ===\n")
    print("Fonte:\n  1) Eólica\n  2) Solar\n  3) Eólica + Solar")
    fontes = FONTES[_perguntar("Escolha [1-3]: ", set(FONTES), entrada)]

    disp = regioes_disponiveis(fontes)
    if disp.empty:
        sys.exit("Nenhum arquivo em 01.data/raw. Rode antes: python 03.scripts/baixar.py")

    opcoes: dict[str, str] = {}
    print("\nRegião:")
    n = 1
    for uf in config.UFS:  # estados do estudo primeiro
        if uf in set(disp["id_estado"]):
            opcoes[str(n)] = uf
            print(f"  {n}) {uf}")
            n += 1
    opcoes[str(n)] = ",".join(u for u in config.UFS if u in set(disp["id_estado"]))
    print(f"  {n}) Estados do estudo juntos ({opcoes[str(n)]})"); n += 1
    for sub in sorted(set(disp["id_subsistema"])):
        opcoes[str(n)] = f"SUB:{sub}"
        print(f"  {n}) Subsistema {NOME_SUB.get(sub, sub)}"); n += 1
    opcoes[str(n)] = "BR"
    print(f"  {n}) SIN inteiro"); n += 1
    opcoes[str(n)] = "OUTRA"
    print(f"  {n}) Outro estado / combinação (ex.: BA ou CE,PI)")

    escolha = opcoes[_perguntar(f"Escolha [1-{n}]: ", set(opcoes), entrada)]
    if escolha == "OUTRA":
        print(f"  Estados disponíveis: {', '.join(sorted(disp['id_estado']))}")
        while True:
            texto = entrada("  Digite a(s) UF(s) separadas por vírgula: ")
            try:
                interpretar_regiao(texto, disp)
                escolha = texto
                break
            except ValueError as e:
                print(f"  {e}")
    return fontes, escolha


# --------------------------------------------------------------------------
# Leitura e análise
# --------------------------------------------------------------------------
def carregar(fontes: list[str], ufs: list[str]) -> tuple[pd.DataFrame, list[str]]:
    partes, meses_usados = [], set()
    for f in fontes:
        arqs = arquivos_por_mes(f)
        meses = janela_12m(list(arqs))
        if not meses:
            print(f"  [{f}] sem meses completos baixados; ignorada")
            continue
        if len(meses) < 12:
            print(f"  [{f}] atenção: só {len(meses)} meses completos disponíveis na janela")
        dados = ds.dataset([str(arqs[m]) for m in meses], format="parquet")
        t = dados.to_table(filter=ds.field("id_estado").isin(ufs))
        df = t.to_pandas()
        df.columns = [c.lower() for c in df.columns]
        df["fonte"] = f
        df["arquivo_origem"] = "janela_12m"
        partes.append(df)
        meses_usados |= set(meses)
    if not partes:
        sys.exit("Nenhum dado para a escolha feita.")
    return pd.concat(partes, ignore_index=True), sorted(meses_usados)


def resumo(df: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por UF e fonte com os principais números da janela."""
    g = df.groupby(["id_estado", "fonte"])
    r = g[["e_restrita_mwh", "e_ger_mwh", "e_rel", "e_cnf", "e_ene", "e_par", "e_ni"]].sum()
    r["unidades"] = g["id_ons"].nunique()
    r["taxa_curtailment_pct"] = 100 * r["e_restrita_mwh"] / (r["e_restrita_mwh"] + r["e_ger_mwh"])
    for c in ["e_rel", "e_cnf", "e_ene"]:
        r[f"pct_{c[2:].upper()}"] = 100 * r[c] / r["e_restrita_mwh"].where(r["e_restrita_mwh"] > 0)
    r["energia_restrita_gwh"] = r["e_restrita_mwh"] / 1e3
    r["geracao_gwh"] = r["e_ger_mwh"] / 1e3
    if not ev.empty:
        r["n_eventos"] = ev.groupby(["id_estado", "fonte"]).size()
        r["duracao_mediana_h"] = ev.groupby(["id_estado", "fonte"])["duracao_h"].median()
    p = (df.assign(ponto=df["nom_pontoconexao"].fillna("(sem ponto)"))
           .groupby(["id_estado", "fonte", "ponto"])["e_restrita_mwh"].sum().reset_index())
    p["pct"] = 100 * p["e_restrita_mwh"] / p.groupby(["id_estado", "fonte"])["e_restrita_mwh"].transform("sum")
    top = p.sort_values("e_restrita_mwh", ascending=False).groupby(["id_estado", "fonte"]).head(1)
    top = top.set_index(["id_estado", "fonte"])
    r["maior_ponto_conexao"] = top["ponto"]
    r["maior_ponto_pct"] = top["pct"]
    r = r.reset_index()
    cols = ["id_estado", "fonte", "unidades", "energia_restrita_gwh", "geracao_gwh", "taxa_curtailment_pct",
            "pct_REL", "pct_CNF", "pct_ENE", "n_eventos", "duracao_mediana_h",
            "maior_ponto_conexao", "maior_ponto_pct"]
    return r[[c for c in cols if c in r.columns]].round(2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--regiao", help="UF, lista de UFs (PE,RN), SUB:<NE|N|SE|S> ou BR. Sem isto, abre o menu.")
    ap.add_argument("--fonte", choices=["eolica", "solar", "ambas"], help="padrão no modo sem menu: ambas")
    ap.add_argument("--separar-por-razao", action="store_true")
    args = ap.parse_args()

    if args.regiao:
        fontes = ["eolica", "solar"] if args.fonte in (None, "ambas") else [args.fonte]
        texto = args.regiao
    else:
        fontes, texto = menu()

    rotulo, ufs = interpretar_regiao(texto, regioes_disponiveis(fontes))
    print(f"\nRegião: {rotulo} ({', '.join(ufs)}) | fontes: {', '.join(fontes)}")

    bruto, meses = carregar(fontes, ufs)
    print(f"Janela: {meses[0]} a {meses[-1]} ({len(meses)} meses)")

    saida = config.DATA_PROCESSED / "ultimos_12m" / rotulo
    figs = config.FIGURES / "ultimos_12m" / rotulo
    saida.mkdir(parents=True, exist_ok=True)
    figs.mkdir(parents=True, exist_ok=True)

    df = clean.padronizar(bruto)
    df, _ = clean.deduplicar(df)
    clean.relatorio_qualidade(df).to_csv(saida / "qualidade.csv")
    df = energy.calcular_energia(df)
    df = events.rotular_eventos(df, separar_por_razao=args.separar_por_razao)
    ev = events.tabela_eventos(df)

    mensal = metrics.resumo_mensal(df)
    perfil = metrics.perfil_hora_mes(df)
    ranking = metrics.ranking_pontos_conexao(df)
    tabelas = {
        "resumo_12m": resumo(df, ev),
        "resumo_mensal": mensal,
        "perfil_hora_mes": perfil,
        "ranking_pontos_conexao": ranking,
        "concentracao_usinas": metrics.concentracao(df, "id_ons"),
        "concentracao_pontos": metrics.concentracao(df, "nom_pontoconexao"),
        "resumo_eventos": metrics.resumo_eventos(ev),
        "validacao_referencia": metrics.validar_referencia(df),
        "gnra_vs_simples": energy.comparar_metodos(df).reset_index(),
    }
    for nome, t in tabelas.items():
        t.to_csv(saida / f"{nome}.csv", index=False)
    ev.to_parquet(saida / "eventos.parquet", index=False)
    (saida / "janela.txt").write_text(
        f"regiao={rotulo}\nufs={','.join(ufs)}\nfontes={','.join(fontes)}\n"
        f"inicio={meses[0]}\nfim={meses[-1]}\nmeses={len(meses)}\n"
        f"gerado_em={pd.Timestamp.now():%Y-%m-%d %H:%M}\n", encoding="utf-8")

    plots.AVISO = f"últimos 12 meses: {meses[0]} a {meses[-1]}"
    n_fig = 0
    for f in sorted(df["fonte"].unique()):
        n_fig += len(plots.mensal_por_razao(mensal, figs, fonte=f))
    n_fig += len(plots.heatmap_hora_mes(perfil, figs))
    n_fig += len(plots.pareto_pontos(ranking, figs))

    pd.set_option("display.width", 200)
    print("\nResumo dos últimos 12 meses:")
    print(tabelas["resumo_12m"].to_string(index=False))
    print(f"\nTabelas: {saida}\nFiguras ({n_fig}): {figs}")


if __name__ == "__main__":
    main()
