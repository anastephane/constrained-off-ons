# Constrained-off eólico e solar em PE, RN e MA

Análise técnico-analítica das restrições de geração (constrained-off) de usinas
eólicas e fotovoltaicas a partir dos **dados abertos do ONS**, com recorte em
**Pernambuco, Rio Grande do Norte e Maranhão**.

## Por que esses três estados

Eles cobrem três "tipos" de restrição diferentes. Em 2024, segundo Barbaresco (UFSC, 2025):

| UF | Hipótese de partida | Pergunta |
|---|---|---|
| **RN** | Maior volume de corte do SIN em 2024; cerca de 71 % por **confiabilidade (CNF)** | Escoamento e segurança da rede: onde estão os gargalos? |
| **MA** | Mais de 95 % dos cortes por **razão energética (ENE)** | Sobreoferta sistêmica: o corte segue a carga líquida (MMGD, meio-dia)? |
| **PE** | Participação relevante de **indisponibilidade externa (REL)** | Quanto do corte seria ressarcível depois da franquia? |

> ⚠️ **O MA pertence eletricamente ao subsistema Norte**, não ao Nordeste.
> Por isso, `id_subsistema` aparece nas tabelas e deve ser citado ao comparar estados.

## Perguntas de pesquisa

1. Como se distribuem os eventos (duração, energia, profundidade) por fonte e razão, e o que mudou depois de ago/2023?
2. Quão concentrados estão os cortes por ponto de conexão?
3. A participação de CNF cai em favor de ENE? Em quais estados e em quais horários?
4. Depois da franquia anual, que fração da energia REL é potencialmente ressarcível?

## Como rodar

Requer Python 3.10+ e internet (o portal do ONS precisa estar acessível).

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
python -m pytest -q 05.tests                # 10 testes, sem internet

python 03.scripts/baixar.py --listar   # confere o catálogo CKAN
python 03.scripts/baixar.py            # etapa 1: baixa eólica + solar (incremental)
python 03.scripts/run_pipeline.py      # etapa 2: tratamento, indicadores e figuras
```

Reexecuções e sensibilidade (sem reler os arquivos brutos):

```bash
python 03.scripts/run_pipeline.py --usar-interim --separar-por-razao --saida sens_razao
python 03.scripts/run_pipeline.py --usar-interim --inicio 2023-09 --fim 2025-08 --saida pos_apagao
```

Teste rápido com dados sintéticos: `python 03.scripts/run_pipeline.py --demo`.

### Como os dados são obtidos

O portal usa CKAN (`https://dados.ons.org.br/api/3/action/`). Os datasets
`restricao_coff_eolica_usi` e `restricao_coff_fotovoltaica` não têm DataStore
ativo, então a API serve de **catálogo**: `package_show` lista um arquivo por mês
e formato, com a URL no S3 do ONS. `03.scripts/baixar.py` lê esse catálogo, baixa os
Parquet e guarda em `01.data/raw/<fonte>/manifesto.json` a data de modificação de
cada um: em execuções seguintes só baixa o que o ONS revisou.

## Escolhas metodológicas (citar no relatório)

| Tema | Escolha | Onde |
|---|---|---|
| Unidade | Valores do ONS são **MWmed por meia hora**; energia = MWmed × 0,5 h | `config.INTERVALO_H` |
| Intervalo restrito | `val_geracaolimitada` não nulo **ou** `cod_razaorestricao` informado | `clean.padronizar` |
| Energia restringida | GNRa do ONS; se ausente, `max(ref − ger, 0)` quando há limitação. As duas ficam salvas e são comparadas | `energy.calcular_energia`, `gnra_vs_simples.csv` |
| Razões mistas | Rateio da energia pela fração de minutos REL/CNF/ENE; PAR vai integralmente para PAR | `energy.calcular_energia` |
| Evento | Intervalos restritos **consecutivos** na mesma usina/conjunto; opcionalmente quebra quando muda a razão (`--separar-por-razao`) | `events.py` |
| Franquia REL | 78 h/ano (eólica) e 30h30/ano (solar) por usina; o intervalo que cruza o limite é rateado. Simplificação: ignora tolerância e regras da CCEE | `metrics.aplicar_franquia_rel` |
| Qualidade da referência | Viés e MAE de `ref` x `ger` em intervalos **sem** restrição | `metrics.validar_referencia` |
| Quebras de regime | Apagão (15/08/2023), bipolo de Belo Monte (data a confirmar) e RO-AO.BR.13 rev. 08 (01/08/2025) | `config.MARCOS` |

## Saídas

| Arquivo | Conteúdo |
|---|---|
| `versao_dados.json` | parâmetros usados e versão (manifesto) de cada arquivo do ONS |
| `qualidade.csv` | linhas, usinas, % restritos, % sem razão, % fora da tolerância, cobertura do `dsc_restricao` |
| `resumo_mensal.csv` | GWh restringidos (total e por razão), geração e taxa de curtailment por mês/UF/fonte |
| `perfil_hora_mes.csv` | MWh/dia por hora × mês do ano (heatmap) |
| `participacao_razoes_trimestral.csv` | % REL/CNF/ENE/PAR por trimestre (teste CNF → ENE) |
| `regimes.csv` | médias mensais entre os marcos |
| `ranking_pontos_conexao.csv` | Pareto por ponto de conexão |
| `concentracao_*.csv` | Gini e participação do top 5 por usina e por ponto |
| `franquia_rel.csv` | energia REL e parcela elegível após a franquia |
| `validacao_referencia.csv` | viés da geração de referência por usina |
| `eventos.parquet`, `resumo_eventos.csv` | um registro por evento, mais estatísticas de distribuição |

## Próximos passos

- [ ] Rodar com dados reais e revisar `qualidade.csv` antes de qualquer conclusão
- [ ] Conferir se o esquema da base solar bate com o da eólica (campos ausentes viram NaN)
- [ ] Confirmar a data do evento do bipolo de Belo Monte
- [ ] Classificar o texto de `dsc_restricao` (palavras-chave: LT, tensão, FNESE…)
- [ ] Notebook de EDA e relatório final; dashboard opcional

## Referências de base

- ONS — Dados Abertos: *Restrição de Operação por Constrained-off de Usinas Eólicas / Fotovoltaicas* (dicionários de dados).
- Silva, P. H. (2022). *Análise dos impactos da operacionalização da redução de geração por constrained-off de usinas eólicas*. TCC, UFSC.
- Signor, A. F. (2025). *O Paradoxo da Abundância Renovável*. TCC, UFSC.
- Barbaresco, A. S. (2025). *A integração das FERVs no SIN: curtailment e seus efeitos para os agentes de geração*. TCC, UFSC.

Dados ONS sob licença CC-BY 4.0.
