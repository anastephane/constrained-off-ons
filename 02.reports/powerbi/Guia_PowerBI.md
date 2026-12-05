# Painel Power BI — Constrained-off eólico e solar (ONS)

Guia para montar o painel a partir das tabelas exportadas por `03.scripts/exportar_powerbi.py`.

## 1. Gerar os dados

```powershell
python 03.scripts/baixar.py
python 03.scripts/run_pipeline.py --fim 2026-11     # use o último mês completo
python 03.scripts/exportar_powerbi.py
```

As tabelas ficam em `00.Operacional\01.data\powerbi\` (formato Parquet). Para atualizar o
painel depois, rode os três comandos de novo e clique em **Atualizar** no Power BI.

## 2. Importar no Power BI Desktop

**2.1 Parâmetro com a pasta** (facilita mover o projeto de lugar)

*Página Inicial > Transformar dados > Gerenciar Parâmetros > Novo*
- Nome: `PastaDados`
- Tipo: Texto
- Valor atual: `C:\Users\Ana Stephane\OneDrive\Documentos\Projetos Pessoais  - Ana Stephane\Restrições Operativas\00.Operacional\01.data\powerbi\`
  (com a barra `\` no final)

**2.2 Uma consulta por tabela**

No Editor do Power Query: *Nova Fonte > Consulta Nula*, abra o *Editor Avançado* e cole
(trocando o nome do arquivo em cada uma):

```powerquery
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "fato_diario.parquet"))
in
    Fonte
```

Repita para as 8 tabelas e dê a cada consulta o mesmo nome do arquivo:
`dim_usina`, `dim_calendario`, `dim_razao`, `fato_diario`, `fato_razao`, `fato_hora_mes`,
`fato_eventos`, `fato_franquia`.

> Alternativa sem parâmetro: *Obter Dados > Parquet* e escolha cada arquivo.
> Se preferir CSV, exporte com `--csv` e, ao importar, defina a **Localidade = Inglês (Estados Unidos)**
> (os números usam ponto decimal).

**2.3 Tipos** (confira no Power Query)
- Colunas `data`, `ano_mes`, `inicio`, `fim` → *Data* ou *Data/Hora*
- Colunas `*_mwh`, `*_h`, `profundidade`, `taxa*` → *Número decimal*

## 3. Modelo de dados (relacionamentos)

Na exibição *Modelo*, crie (todos **1 para muitos**, filtro em **direção única**):

| De (lado 1) | Para (lado muitos) |
|---|---|
| `dim_usina[chave_usina]` | `fato_diario[chave_usina]`, `fato_razao[chave_usina]`, `fato_hora_mes[chave_usina]`, `fato_eventos[chave_usina]`, `fato_franquia[chave_usina]` |
| `dim_calendario[data]` | `fato_diario[data]`, `fato_razao[data]`, `fato_eventos[data]`, `fato_hora_mes[ano_mes]` |
| `dim_razao[razao]` | `fato_razao[razao]`, `fato_eventos[razao]` |

```
                 dim_calendario            dim_razao
                       │                       │
   ┌──────────┬────────┼─────────┬─────────────┤
fato_diario fato_razao fato_hora_mes fato_eventos      fato_franquia
   └──────────┴────────┼─────────┴─────────────┘             │
                   dim_usina ─────────────────────────────────┘
```

Ajustes no modelo:
- `dim_calendario`: *Marcar como tabela de datas* (coluna `data`).
- **Classificar por coluna**: `mes_nome` por `mes_num`; `ano_mes_txt` por `ano_mes_ordem`;
  `fato_eventos[faixa_duracao]` por `faixa_duracao_ordem`; `dim_razao[razao]` por `ordem`.
- `dim_usina[id_estado]`: *Categoria de dados = Estado ou Província* (para o mapa).
- Oculte as colunas de chave nas tabelas fato.
- `fato_franquia` é anual (coluna `ano`) e **não** se liga ao calendário: filtre-a pelo próprio `ano`.

## 4. Medidas DAX

Crie uma tabela vazia `_Medidas` (*Inserir dados* > OK) para guardar as medidas.

```dax
// ---------- Energia e taxa ----------
Energia Restringida (GWh) = DIVIDE ( SUM ( fato_diario[energia_restrita_mwh] ), 1000 )

Geração (GWh) = DIVIDE ( SUM ( fato_diario[geracao_mwh] ), 1000 )

Taxa de Curtailment (%) =
DIVIDE ( [Energia Restringida (GWh)], [Energia Restringida (GWh)] + [Geração (GWh)] )

Horas Restritas = SUM ( fato_diario[horas_restritas] )

Unidades = DISTINCTCOUNT ( fato_diario[chave_usina] )

// ---------- Por razão (REL / CNF / ENE / PAR) ----------
Energia por Razão (GWh) = DIVIDE ( SUM ( fato_razao[energia_mwh] ), 1000 )

% da Razão =
DIVIDE ( [Energia por Razão (GWh)], CALCULATE ( [Energia por Razão (GWh)], ALL ( dim_razao ) ) )

% REL = CALCULATE ( [% da Razão], dim_razao[razao] = "REL" )
% CNF = CALCULATE ( [% da Razão], dim_razao[razao] = "CNF" )
% ENE = CALCULATE ( [% da Razão], dim_razao[razao] = "ENE" )

// ---------- Comparação com o ano anterior ----------
Energia Restringida Ano Anterior (GWh) =
CALCULATE ( [Energia Restringida (GWh)], DATEADD ( dim_calendario[data], -12, MONTH ) )

Variação vs Ano Anterior (%) =
DIVIDE (
    [Energia Restringida (GWh)] - [Energia Restringida Ano Anterior (GWh)],
    [Energia Restringida Ano Anterior (GWh)]
)

// ---------- Últimos 12 meses completos (independe do filtro de período) ----------
Energia Restringida 12m (GWh) =
CALCULATE ( [Energia Restringida (GWh)], REMOVEFILTERS ( dim_calendario ), dim_calendario[ultimos_12m] = TRUE () )

Taxa de Curtailment 12m (%) =
CALCULATE ( [Taxa de Curtailment (%)], REMOVEFILTERS ( dim_calendario ), dim_calendario[ultimos_12m] = TRUE () )

// ---------- Perfil horário (heatmap) ----------
Energia Média Diária na Hora (MWh) =
DIVIDE ( SUM ( fato_hora_mes[energia_restrita_mwh] ), COUNTROWS ( dim_calendario ) )

// ---------- Pontos de conexão (Pareto) ----------
Ranking do Ponto =
RANKX ( ALLSELECTED ( dim_usina[nom_pontoconexao] ), [Energia Restringida (GWh)], , DESC, DENSE )

% Acumulado do Ponto =
VAR atual = [Energia Restringida (GWh)]
VAR tabela =
    ADDCOLUMNS ( ALLSELECTED ( dim_usina[nom_pontoconexao] ), "@e", [Energia Restringida (GWh)] )
RETURN
    DIVIDE ( SUMX ( FILTER ( tabela, [@e] >= atual ), [@e] ), SUMX ( tabela, [@e] ) )

// ---------- Eventos ----------
Nº de Eventos = COUNTROWS ( fato_eventos )

Duração Mediana (h) = MEDIAN ( fato_eventos[duracao_h] )

Duração P90 (h) = PERCENTILE.INC ( fato_eventos[duracao_h], 0.9 )

Profundidade Média (%) = AVERAGE ( fato_eventos[profundidade] )

% Eventos com Corte Total =
DIVIDE ( CALCULATE ( [Nº de Eventos], fato_eventos[corte_total] = "Sim" ), [Nº de Eventos] )

// ---------- Regulatório (franquia de REL) ----------
Energia REL (GWh) = DIVIDE ( SUM ( fato_franquia[energia_rel_mwh] ), 1000 )

Energia REL Elegível (GWh) = DIVIDE ( SUM ( fato_franquia[energia_rel_elegivel_mwh] ), 1000 )

% REL Elegível = DIVIDE ( [Energia REL Elegível (GWh)], [Energia REL (GWh)] )

// ---------- Qualidade dos dados ----------
% Intervalos Fora da Tolerância =
DIVIDE ( SUM ( fato_diario[intervalos_fora_tolerancia] ), SUM ( fato_diario[intervalos_restritos] ) )

Diferença Simples vs GNRa (%) =
DIVIDE ( SUM ( fato_diario[energia_simples_mwh] ), SUM ( fato_diario[energia_gnra_mwh] ) ) - 1
```

Formatos: medidas `(%)` → *Porcentagem, 1 casa*; `(GWh)` → *Decimal, 1 casa*; `(h)` → *1 casa*.

## 5. Páginas sugeridas

Em todas as páginas, uma faixa de segmentações no topo:
`dim_usina[fonte_nome]`, `dim_usina[id_estado]`, `dim_calendario[data]` (intervalo),
`dim_calendario[ultimos_12m]` e `dim_calendario[regime]`.
Use *Exibir > Sincronizar segmentações* para valerem em todas.

### Página 1 — Visão geral
| Visual | Campos |
|---|---|
| 5 cartões | Energia Restringida (GWh), Taxa de Curtailment (%), Horas Restritas, Nº de Eventos, Variação vs Ano Anterior (%) |
| Colunas empilhadas | Eixo `dim_calendario[ano_mes]`; Legenda `dim_razao[razao]`; Valor `Energia por Razão (GWh)` |
| Linhas | Eixo `ano_mes`; Valor `Taxa de Curtailment (%)`; Legenda `dim_usina[id_estado]` |
| Mapa coroplético | Local `dim_usina[id_estado]`; Saturação `Taxa de Curtailment (%)` |

### Página 2 — Padrões temporais
| Visual | Campos |
|---|---|
| Matriz (heatmap) | Linhas `fato_hora_mes[hora]`; Colunas `dim_calendario[mes_nome]`; Valor `Energia Média Diária na Hora (MWh)` → *Formatação condicional > Cor de fundo* (escala de 1 cor) |
| Colunas 100% empilhadas | Eixo `dim_calendario[regime]`; Legenda `dim_razao[razao]`; Valor `Energia por Razão (GWh)` (teste CNF → ENE) |
| Colunas | Eixo `dim_calendario[dia_semana]`; Valor `Energia Restringida (GWh)` |

### Página 3 — Pontos de conexão e usinas
| Visual | Campos |
|---|---|
| Colunas e linhas (Pareto) | Eixo `dim_usina[nom_pontoconexao]`; Colunas `Energia Restringida (GWh)`; Linha `% Acumulado do Ponto`; filtro *Top N = 15* por Energia |
| Mapa de árvore | Categoria `id_estado` > `nom_pontoconexao` > `nom_usina`; Valor `Energia Restringida (GWh)` |
| Tabela | `nom_usina`, `nom_pontoconexao`, `Energia Restringida (GWh)`, `Taxa de Curtailment (%)`, `% CNF`, `% ENE`, `% REL` (barras de dados na taxa) |

### Página 4 — Eventos
| Visual | Campos |
|---|---|
| Colunas | Eixo `fato_eventos[faixa_duracao]`; Valor `Nº de Eventos` (e outro com energia) |
| Dispersão | Detalhes `fato_eventos[evento_id]`; X `duracao_h`; Y `energia_mwh`; Legenda `razao` |
| Cartões | Duração Mediana (h), Duração P90 (h), Profundidade Média (%), % Eventos com Corte Total |
| Tabela | maiores eventos: `inicio`, `nom_usina`, `duracao_h`, `energia_mwh`, `razao`, `dsc_restricao` (Top N = 20) |

### Página 5 — Regulatório e qualidade
| Visual | Campos |
|---|---|
| Barras agrupadas | Eixo `fato_franquia[ano]`; Valores `Energia REL (GWh)` e `Energia REL Elegível (GWh)` |
| Tabela | usinas com `acima_da_franquia`, `horas_rel`, `franquia_h` |
| Cartões | % Intervalos Fora da Tolerância, Diferença Simples vs GNRa (%) |
| Texto | metodologia resumida, fonte dos dados (ONS Dados Abertos, CC-BY 4.0) e data da última atualização |

## 6. Cores (mesmas das figuras do projeto)

| Razão | Cor |
|---|---|
| REL | `#257de0` |
| CNF | `#f47230` |
| ENE | `#00b894` |
| PAR | `#f2a600` |
| NI | `#9c9c9c` |

Defina-as em *Formatar > Colunas/Cores* de cada visual com legenda por razão. Para o heatmap,
use uma escala de **uma só cor** (do claro ao escuro), não arco-íris.

## 7. Cuidados de interpretação no painel

- PE e MA têm poucas unidades na base do ONS: mostre `Unidades` junto dos números desses estados.
- O MA é do **subsistema Norte**; compare-o com cautela aos estados do Nordeste.
- A solar só começa em abr/2024: para comparar fontes, filtre a partir dessa data.
- `fato_franquia` é uma **estimativa** (não reproduz a contabilização da CCEE).
