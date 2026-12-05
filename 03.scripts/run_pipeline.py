"""Etapa 2: tratamento e análise dos dados de constrained-off (PE, RN, MA).

Pré-requisito: ter rodado `python 03.scripts/baixar.py` (etapa 1).

Exemplos:
    python 03.scripts/run_pipeline.py                         # lê data/raw, gera tudo
    python 03.scripts/run_pipeline.py --usar-interim          # reaproveita o consolidado
    python 03.scripts/run_pipeline.py --inicio 2023-09 --fim 2025-08
    python 03.scripts/run_pipeline.py --usar-interim --separar-por-razao --saida sens_razao
    python 03.scripts/run_pipeline.py --demo                  # dados sintéticos, sem internet
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04.src"))

import pandas as pd  # noqa: E402

from coff import clean, config, energy, events, ingest, metrics, plots  # noqa: E402


def argumentos() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fontes", nargs="+", default=["eolica", "solar"], choices=list(config.DATASETS))
    ap.add_argument("--inicio", help="YYYY-MM: primeiro mês da análise (filtra din_instante)")
    ap.add_argument("--fim", help="YYYY-MM: último mês da análise, inclusive")
    ap.add_argument("--usar-interim", action="store_true",
                    help="reaproveita data/interim/coff_3uf.parquet em vez de reler data/raw")
    ap.add_argument("--separar-por-razao", action="store_true",
                    help="mudança de razão inicia um novo evento")
    ap.add_argument("--saida", default="",
                    help="subpasta de data/processed e reports/figures (útil para sensibilidade)")
    ap.add_argument("--demo", action="store_true", help="usa dados sintéticos (testes)")
    return ap.parse_args()


def carregar(args) -> pd.DataFrame:
    """Dados brutos das UFs do estudo: sintéticos, consolidado salvo ou data/raw."""
    if args.demo:
        from coff import synthetic
        plots.AVISO = "DADOS SINTÉTICOS"
        return synthetic.gerar()

    interim = config.DATA_INTERIM / "coff_3uf.parquet"
    if args.usar_interim:
        if not interim.exists():
            sys.exit(f"{interim} não existe. Rode sem --usar-interim uma vez.")
        bruto = pd.read_parquet(interim)
        return bruto[bruto["fonte"].isin(args.fontes)]

    partes = []
    for f in args.fontes:
        if not any((config.DATA_RAW / f).glob("*.parquet")):
            sys.exit(f"Sem arquivos em data/raw/{f}. Rode antes: python 03.scripts/baixar.py --fontes {f}")
        partes.append(ingest.consolidar(f))
    bruto = pd.concat(partes, ignore_index=True)
    interim.parent.mkdir(parents=True, exist_ok=True)
    bruto.to_parquet(interim, index=False)
    print(f"consolidado salvo em {interim}")
    return bruto


def filtrar_periodo(df: pd.DataFrame, inicio: str | None, fim: str | None) -> pd.DataFrame:
    if inicio:
        df = df[df["din_instante"] >= pd.Timestamp(inicio)]
    if fim:
        df = df[df["din_instante"] < pd.Timestamp(fim) + pd.offsets.MonthBegin(1)]
    return df


def registrar_versao(args, saida: Path, df: pd.DataFrame) -> None:
    """Grava quais arquivos (e versões do ONS) e parâmetros geraram os resultados."""
    info = {
        "gerado_em": pd.Timestamp.now().isoformat(timespec="seconds"),
        "parametros": {k: v for k, v in vars(args).items()},
        "ufs": list(config.UFS),
        "franquia_rel_h": config.FRANQUIA_REL_H,
        "tolerancia": {"pct": config.TOLERANCIA_PCT, "mw": config.TOLERANCIA_MW},
        "periodo_dados": [str(df["din_instante"].min()), str(df["din_instante"].max())],
        "manifestos": {},
    }
    for f in args.fontes:
        man = config.DATA_RAW / f / "manifesto.json"
        if man.exists():
            info["manifestos"][f] = json.loads(man.read_text())
    (saida / "versao_dados.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))


def main():
    args = argumentos()
    t0 = time.time()
    sub = "demo" if args.demo and not args.saida else args.saida
    saida = config.DATA_PROCESSED / sub
    figs = config.FIGURES / sub
    saida.mkdir(parents=True, exist_ok=True)
    figs.mkdir(parents=True, exist_ok=True)

    # 1. dados
    bruto = carregar(args)

    # 2. limpeza
    df = clean.padronizar(bruto)
    df = filtrar_periodo(df, args.inicio, args.fim)
    if df.empty:
        sys.exit("Nenhuma linha no período/fontes escolhidos.")
    df, n_dup = clean.deduplicar(df)
    print(f"linhas: {len(df):,} | duplicadas removidas: {n_dup:,} | "
          f"{df['din_instante'].min():%Y-%m} a {df['din_instante'].max():%Y-%m}")
    clean.relatorio_qualidade(df).to_csv(saida / "qualidade.csv")

    # 3. energia
    df = energy.calcular_energia(df)
    energy.comparar_metodos(df).to_csv(saida / "gnra_vs_simples.csv")

    # 4. eventos
    df = events.rotular_eventos(df, separar_por_razao=args.separar_por_razao)
    ev = events.tabela_eventos(df)
    ev.to_parquet(saida / "eventos.parquet", index=False)

    # 5. indicadores
    mensal = metrics.resumo_mensal(df)
    perfil = metrics.perfil_hora_mes(df)
    ranking = metrics.ranking_pontos_conexao(df)
    tabelas = {
        "resumo_mensal": mensal,
        "perfil_hora_mes": perfil,
        "participacao_razoes_trimestral": metrics.participacao_razoes(df),
        "regimes": metrics.comparar_regimes(df),
        "ranking_pontos_conexao": ranking,
        "concentracao_usinas": metrics.concentracao(df, "id_ons"),
        "concentracao_pontos": metrics.concentracao(df, "nom_pontoconexao"),
        "franquia_rel": metrics.aplicar_franquia_rel(df),
        "validacao_referencia": metrics.validar_referencia(df),
        "resumo_eventos": metrics.resumo_eventos(ev),
    }
    for nome, t in tabelas.items():
        t.to_csv(saida / f"{nome}.csv", index=False)
    df.drop(columns=["arquivo_origem"], errors="ignore").to_parquet(saida / "intervalos.parquet", index=False)

    # 6. figuras
    arquivos = []
    for f in sorted(df["fonte"].unique()):
        arquivos += plots.mensal_por_razao(mensal, figs, fonte=f)
    arquivos += plots.heatmap_hora_mes(perfil, figs)
    arquivos += plots.pareto_pontos(ranking, figs)

    # 7. rastreabilidade
    registrar_versao(args, saida, df)

    # resumo
    print("\nEnergia restringida (GWh) por UF e fonte:")
    print(mensal.groupby(["id_estado", "fonte"])[["e_restrita_gwh", "e_rel_gwh", "e_cnf_gwh", "e_ene_gwh"]]
          .sum().round(1).to_string())
    print(f"\neventos: {len(ev):,} | {len(tabelas) + 3} tabelas em {saida} | "
          f"{len(arquivos)} figuras em {figs} | {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
