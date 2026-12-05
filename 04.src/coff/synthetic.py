"""Gerador de dados SINTÉTICOS com o mesmo esquema do ONS.

Serve só para testar o pipeline sem acesso ao bucket. Os padrões
(RN com mais CNF, MA com mais ENE, PE com mais REL) são inventados
para exercitar o código e NÃO são resultados.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

USINAS = [
    # id_ons, nome, uf, subsistema, fonte, capacidade MW, ponto de conexão, conjunto?
    ("RNEOL1", "Conjunto Ventos A", "RN", "NE", "eolica", 300, "SE Ponto A 230 kV", True),
    ("RNEOL2", "Conjunto Ventos B", "RN", "NE", "eolica", 180, "SE Ponto A 230 kV", True),
    ("RNEOL3", "UEE Serra C", "RN", "NE", "eolica", 90, "SE Ponto B 138 kV", False),
    ("RNUFV1", "UFV Sol D", "RN", "NE", "solar", 150, "SE Ponto B 138 kV", False),
    ("PEEOL1", "Conjunto Agreste E", "PE", "NE", "eolica", 120, "SE Ponto C 230 kV", True),
    ("PEUFV1", "UFV Sertão F", "PE", "NE", "solar", 100, "SE Ponto D 500 kV", False),
    ("MAEOL1", "Conjunto Lençóis G", "MA", "N", "eolica", 220, "SE Ponto E 230 kV", True),
    ("MAUFV1", "UFV Cerrado H", "MA", "N", "solar", 80, "SE Ponto F 500 kV", False),
]
RAZAO_POR_UF = {"RN": ([0.10, 0.70, 0.20], 0.12),
                "PE": ([0.55, 0.25, 0.20], 0.05),
                "MA": ([0.03, 0.02, 0.95], 0.08)}


def gerar(inicio="2024-04-01", fim="2024-10-31", seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    t = pd.date_range(inicio, pd.Timestamp(fim) + pd.Timedelta(hours=23, minutes=30), freq="30min")
    h = t.hour + t.minute / 60
    linhas = []
    for id_ons, nome, uf, sub, fonte, cap, ponto, conj in USINAS:
        if fonte == "eolica":
            perfil = 0.45 + 0.25 * np.cos(2 * np.pi * (h - 2) / 24)  # mais vento à noite
            sazonal = 0.75 + 0.35 * np.sin(2 * np.pi * (t.month - 4) / 12)
            ref = cap * np.clip(perfil * sazonal + rng.normal(0, 0.08, len(t)), 0, 1)
        else:
            perfil = np.clip(np.sin(np.pi * (h - 6) / 12), 0, None)
            ref = cap * 0.9 * perfil * np.clip(rng.normal(1, 0.1, len(t)), 0, 1.1)
        disp = np.full(len(t), float(cap))
        pesos, p_evento = RAZAO_POR_UF[uf]
        # eventos em blocos: começa com prob p/48, dura 1-16 intervalos
        restrito = np.zeros(len(t), bool)
        i = 0
        while i < len(t):
            if ref[i] > 0.1 * cap and rng.random() < p_evento / 6:
                dur = rng.integers(1, 17)
                restrito[i:i + dur] = True
                i += dur
            else:
                i += 1
        razao = np.where(restrito, rng.choice(["REL", "CNF", "ENE"], size=len(t), p=pesos), None)
        # razão constante dentro de cada bloco
        bloco = np.cumsum(np.r_[True, restrito[1:] != restrito[:-1]])
        razao = pd.Series(razao).groupby(bloco).transform("first").where(restrito).values
        lim = np.where(restrito, np.round(ref * rng.choice([0, 0.3, 0.5, 0.7], len(t)), 1), np.nan)
        ger = np.where(restrito, np.minimum(ref, lim) * rng.uniform(0.97, 1.0, len(t)),
                       ref * rng.normal(1, 0.03, len(t)))
        ger = np.clip(ger, 0, None)
        gnra = np.where(restrito, np.clip(ref - ger, 0, None), np.nan)
        mins = np.where(restrito, 30, np.nan)
        df = pd.DataFrame({
            "id_subsistema": sub, "nom_subsistema": sub, "id_estado": uf, "nom_estado": uf,
            "nom_usina": nome, "id_ons": id_ons, "ceg": "-" if conj else f"CEG.{id_ons}",
            "din_instante": t, "val_geracao": ger.round(3), "val_geracaolimitada": lim,
            "val_disponibilidade": disp, "val_geracaoreferencia": ref.round(3),
            "val_geracaoreferenciafinal": np.where(razao == "REL", ref, np.nan),
            "cod_razaorestricao": razao,
            "cod_origemrestricao": np.where(restrito, np.where(razao == "ENE", "SIS", "LOC"), None),
            "dsc_restricao": np.where(restrito, "texto sintético", None),
            "id_pontoconexao": ponto[:11], "nom_pontoconexao": ponto,
            "nom_agenteoperador": "Agente Sintético",
            "val_geracaonaorealizadaapurada": gnra,
            "num_minutos_rel": np.where(razao == "REL", mins, np.where(restrito, 0, np.nan)),
            "num_minutos_cnf": np.where(razao == "CNF", mins, np.where(restrito, 0, np.nan)),
            "num_minutos_ene": np.where(razao == "ENE", mins, np.where(restrito, 0, np.nan)),
            "num_minutos_restricao": mins,
            "fonte": fonte, "arquivo_origem": "SINTETICO",
        })
        linhas.append(df)
    return pd.concat(linhas, ignore_index=True)
