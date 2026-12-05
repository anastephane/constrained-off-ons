"""Figuras estáticas para o relatório (PNG).

Regras de estilo: uma cor por razão em ordem fixa (config.CORES_RAZAO),
um único eixo y por gráfico, grade discreta, legenda sempre presente
quando há mais de uma série.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config

TEXTO = "#191919"
TEXTO_2 = "#666666"
GRADE = "#e5e5e5"
SEQ = "Blues"  # sequencial, uma matiz

# Texto anexado a todo título (ex.: "DADOS SINTÉTICOS" no modo demo)
AVISO = ""


def _estilo(ax, titulo: str, ylabel: str = ""):
    if AVISO:
        titulo = f"{titulo}  [{AVISO}]"
    ax.set_title(titulo, loc="left", fontsize=10, color=TEXTO)
    ax.set_ylabel(ylabel, color=TEXTO_2, fontsize=9)
    ax.tick_params(colors=TEXTO_2, labelsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRADE)
    ax.grid(axis="y", color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)


def mensal_por_razao(mensal: pd.DataFrame, destino: Path, fonte: str | None = None) -> list[Path]:
    """Barras empilhadas mensais (GWh) por razão — uma figura por UF."""
    arquivos = []
    d = mensal if fonte is None else mensal[mensal["fonte"] == fonte]
    razoes = ["REL", "CNF", "ENE", "PAR", "NI"]
    for uf, g in d.groupby("id_estado"):
        g = g.groupby("mes")[[f"e_{r.lower()}_gwh" for r in razoes]].sum()
        g = g.loc[:, g.sum() > 0]
        if g.empty:
            continue
        fig, ax = plt.subplots(figsize=(9, 3.6), dpi=150)
        base = np.zeros(len(g))
        x = np.arange(len(g))
        for col in g.columns:
            r = col.split("_")[1].upper()
            ax.bar(x, g[col].values, bottom=base, width=0.8, color=config.CORES_RAZAO[r],
                   edgecolor="white", linewidth=0.8, label=r)
            base += g[col].values
        passo = max(1, len(g) // 12)
        ax.set_xticks(x[::passo], [m.strftime("%m/%y") for m in g.index[::passo]])
        _estilo(ax, f"{uf} — energia restringida por razão{'' if fonte is None else f' ({fonte})'}", "GWh")
        ax.legend(frameon=False, fontsize=8, ncol=len(g.columns), loc="upper left")
        fig.tight_layout()
        p = destino / f"mensal_razao_{uf}{'' if fonte is None else '_' + fonte}.png"
        fig.savefig(p)
        plt.close(fig)
        arquivos.append(p)
    return arquivos


def heatmap_hora_mes(perfil: pd.DataFrame, destino: Path) -> list[Path]:
    """Heatmap hora x mês (MWh/dia) — um painel por UF e fonte."""
    arquivos = []
    for (uf, fonte), g in perfil.groupby(["id_estado", "fonte"]):
        m = g.pivot_table(index="hora_int", columns="mes_ano", values="mwh_por_dia", aggfunc="sum")
        m = m.reindex(index=range(24), columns=range(1, 13))
        fig, ax = plt.subplots(figsize=(6.5, 4.2), dpi=150)
        im = ax.imshow(m.values, aspect="auto", cmap=SEQ, origin="lower")
        ax.set_xticks(range(12), ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"])
        ax.set_yticks(range(0, 24, 3))
        ax.set_xlabel("mês", color=TEXTO_2, fontsize=9)
        _estilo(ax, f"{uf} · {fonte} — energia restringida média por hora", "hora do dia")
        ax.grid(False)
        cb = fig.colorbar(im, ax=ax, shrink=0.85)
        cb.set_label("MWh por dia", color=TEXTO_2, fontsize=8)
        cb.ax.tick_params(labelsize=7, colors=TEXTO_2)
        fig.tight_layout()
        p = destino / f"heatmap_{uf}_{fonte}.png"
        fig.savefig(p)
        plt.close(fig)
        arquivos.append(p)
    return arquivos


def pareto_pontos(ranking: pd.DataFrame, destino: Path, top: int = 15) -> list[Path]:
    """Barras horizontais dos maiores pontos de conexão por UF, com % acumulado no rótulo."""
    arquivos = []
    for uf, g in ranking.groupby("id_estado"):
        g = g.head(top).iloc[::-1]
        if g["energia_gwh"].sum() == 0:
            continue
        fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(g) + 1.2), dpi=150)
        ax.barh(g["ponto"], g["energia_gwh"], color=config.CORES_RAZAO["REL"], height=0.7)
        for y, (v, acc) in enumerate(zip(g["energia_gwh"], g["acumulado_pct"])):
            ax.text(v, y, f"  {acc:.0f}% acum.", va="center", fontsize=7, color=TEXTO_2)
        _estilo(ax, f"{uf} — pontos de conexão com mais energia restringida")
        ax.set_xlabel("GWh", color=TEXTO_2, fontsize=9)
        ax.grid(axis="x", color=GRADE, linewidth=0.6)
        ax.grid(axis="y", visible=False)
        fig.tight_layout()
        p = destino / f"pareto_pontos_{uf}.png"
        fig.savefig(p)
        plt.close(fig)
        arquivos.append(p)
    return arquivos
