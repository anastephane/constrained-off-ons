"""Parâmetros centrais do projeto.

Tudo que é escolha metodológica fica aqui, para ser citado no relatório
e variado em análises de sensibilidade.
"""
from __future__ import annotations

from pathlib import Path

# --------------------------------------------------------------------------
# Caminhos
# --------------------------------------------------------------------------
# ROOT = pasta 00.Operacional (04.src/coff/config.py -> sobe 2 níveis)
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "01.data"
DATA_RAW = DATA / "raw"
DATA_INTERIM = DATA / "interim"
DATA_PROCESSED = DATA / "processed"
FIGURES = ROOT / "02.reports" / "figures"

# --------------------------------------------------------------------------
# Fontes de dados (ONS Dados Abertos, catálogo CKAN; arquivos no S3, CC-BY 4.0)
# --------------------------------------------------------------------------
DATASETS = {
    "eolica": {
        "ckan_id": "restricao_coff_eolica_usi",
        "inicio": "2021-10",
    },
    "solar": {
        "ckan_id": "restricao_coff_fotovoltaica",
        "inicio": "2024-04",
    },
}

# --------------------------------------------------------------------------
# Recorte do estudo
# --------------------------------------------------------------------------
# Atenção: MA pertence eletricamente ao subsistema NORTE, não ao Nordeste.
UFS = ("PE", "RN", "MA")

# Intervalo de apuração do ONS (semi-horário). MWmed x 0,5 h = MWh.
INTERVALO_H = 0.5

# Razões de restrição (dicionário de dados ONS)
RAZOES = ("REL", "CNF", "ENE", "PAR")

# Franquia anual de indisponibilidade externa (REL), em horas.
# Fonte: REN ANEEL 1.030/2022 e RO-AO.BR.13 (conforme Signor, UFSC 2025).
FRANQUIA_REL_H = {"eolica": 78.0, "solar": 30.5}

# Tolerância de atendimento ao comando do ONS: min(5 % da limitada, 5 MW).
TOLERANCIA_PCT = 0.05
TOLERANCIA_MW = 5.0

# Marcos para análise de quebra de regime.
# Datas aproximadas devem ser conferidas antes de publicar resultados.
MARCOS = {
    "Apagão 15/08/2023": "2023-08-15",
    "Bipolo Belo Monte (verificar data)": "2025-02-01",
    "RO-AO.BR.13 rev. 08": "2025-08-01",
}

# Paleta (categórica, ordem fixa) — slots validados do skill de dataviz
CORES_RAZAO = {
    "REL": "#257de0",
    "CNF": "#f47230",
    "ENE": "#00b894",
    "PAR": "#f2a600",
    "NI": "#9c9c9c",  # não informado
}
