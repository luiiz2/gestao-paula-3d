# Paula 3D Gestão

Aplicação local em Python (monólito modular) para gestão de encomendas, precificação,
produção, estoque de materiais, fluxo de caixa, exportação Excel e camada analítica
**Modelo Estrela V2 (Power BI Desktop)** para a **Paula Personalizados 3D**.

[Acessar Demo Interativa Online](https://gestao-paula-3d-7xn2bw9wtcirqksn8gadxx.streamlit.app/)

## Branches deste repositório

- **`main` (esta branch):** arquitetura completa de Dados/BI (ETL Modelo Estrela para Power BI,
  medidas DAX, CI em Ubuntu/Windows, documentação via RFCs e **65 testes automatizados**).
- **[`versao-enxuta-cloud`](../../tree/versao-enxuta-cloud):** aplicação web publicada em nuvem
  para demonstração interativa (Streamlit, Plotly, SQLite, auto-seed idempotente, simulação de
  alertas WhatsApp e atalho de 2 cliques no Windows).

### Arquivos do ETL (`main`) para importar no Power BI Desktop

Na base sintética pronta (`sample_data/bi_synthetic/`), importe no Power BI Desktop os **7 CSVs**
abaixo **ou** o arquivo consolidado `sample_data/bi_synthetic/paula3d_modelo_estrela_portfolio.xlsx`:

- **Dimensões:** `DimData.csv`, `DimMaterial.csv`, `DimProduto.csv` (e `DimCliente.csv` apenas ao
  exportar com `--mode private`)
- **Fatos:** `FatoPedidoItem.csv`, `FatoPagamento.csv`, `FatoDespesa.csv`, `FatoEstoque.csv`
- **Apoio à modelagem:** [bi/power_query.m](bi/power_query.m), [bi/measures.dax](bi/measures.dax)
  e [bi/POWER_BI_MODEL.md](bi/POWER_BI_MODEL.md)
- **Projeto Power BI pronto (`.pbip`, 4 páginas em grade `1280×720`, 48 visuais e 25 medidas DAX):**
  [bi/powerbi_projeto/Paula3D_Gestao.pbip](bi/powerbi_projeto/Paula3D_Gestao.pbip) — já
  configurado para o dataset histórico de **12 meses** (`sample_data/bi_12m/`, 210 pedidos com
  tendência sazonal, `MoM %`, `YTD` e Média Móvel 3M). Basta ajustar o parâmetro `PastaDataset`
  para o caminho local da pasta `sample_data/bi_12m` e clicar em *Atualizar*
  ([guia rápido](bi/powerbi_projeto/README.md)).

> **Status:** V1 completa + ETL/Modelo Estrela V2 + projeto Power BI Desktop `.pbip` implementados
> e validados (65 testes automatizados, Ruff limpo, screenshots sintéticos e CI configurada).
> Restam apenas o piloto operacional com dados reais privados
> ([PILOT_CHECKLIST.md](docs/PILOT_CHECKLIST.md)).

## Documentação

- [Especificação Técnica (TECH_SPEC)](docs/TECH_SPEC.md)
- [Documento de Arquitetura (SAD)](docs/SAD.md)
- [RFC 001 — Fundação técnica (V1)](docs/RFC-001.md)
- [RFC 002 — Camada analítica V2 (BI)](docs/RFC-002-v2-bi.md)
- [Guia e Checklist do Piloto Operacional (M4)](docs/PILOT_CHECKLIST.md)
- [Modelo Power BI Desktop (V2)](bi/POWER_BI_MODEL.md)

## Capturas de tela (dados 100% sintéticos)

![Visão geral com indicadores reconciliados](docs/images/01_visao_geral.png)

![Pedidos e orçamentos com fotografia congelada](docs/images/02_pedidos_orcamento.png)

![Fila de produção e validação de etapas](docs/images/03_producao.png)

![Materiais e estoque com alertas de mínimo](docs/images/04_materiais.png)

![Relatórios Excel e exportação do Modelo Estrela V2](docs/images/05_relatorios_bi.png)

### Análise Executiva 12 Meses (`sample_data/bi_12m/` — 210 pedidos, Jan–Dez/2026)

![Painel analítico de 12 meses gerado diretamente dos CSVs de sample_data/bi_12m](docs/images/06_bi_12m_painel.png)

*Nota: visualização gerada diretamente a partir dos CSVs reconciliados de `sample_data/bi_12m/` (`scripts/seed_bi_12m.py`), com evolução mensal, média móvel de 3 meses, variação MoM, regime de caixa mensal e Curva ABC.*

## Arquitetura em camadas

```text
app.py / ui/pages/     -> Interface Streamlit (8 páginas, sem lógica de negócio, ?pagina=)
application/services/  -> Serviços de aplicação e limites transacionais (BEGIN IMMEDIATE)
domain/                -> Regras puras (sem imports de Streamlit ou sqlite3)
infrastructure/        -> SQLite, caminhos locais, migrações, logging sem PII e backup
reporting/             -> Consultas SQL em CTEs separadas, Pandas, XLSX V1 e ETL Modelo Estrela V2
bi/                    -> Medidas DAX, consultas Power Query M e guia do Modelo Estrela
sample_data/           -> Dataset sintético anonimizado V2 (sem PII)
scripts/               -> Gerador de base sintética e CLI de exportação V2
.github/workflows/     -> CI (Ruff, pytest e CLI V2 em Ubuntu e Windows)
```

## Funcionalidades entregues

### V1 — Operação local (`127.0.0.1`)

| Página | Escopo |
|---|---|
| **Visão geral** | Indicadores reconciliados separados por data-base (`confirmed_on`, caixa e situação atual), alertas de atrasos, cancelados com saldo retido e estoque mínimo |
| **Clientes** | Cadastro, busca, edição, arquivamento lógico/reativação (com confirmação) e histórico de pedidos |
| **Pedidos** | Compositor multi-item em `st.session_state` (fora de `st.form`) com recálculo ao vivo, preço por lote fechado (`line_total_cents`), unitário derivado, sugestão de `R$/kg` de filamento cadastrado, fotografia JSON imutável, confirmação com sinal opcional e cancelamento |
| **Produção** | Fila ordenada por prazo, filtro de atrasados (incl. `pronto`), transições validadas com justificativa obrigatória para pulo/reabertura e histórico `stage_events` |
| **Materiais** | Cadastro com custo de referência opcional (`R$/kg`, `R$/L`, `R$/un`), unidades `g`, `ml` e `un` (indivisível), entrada por compra com opção atômica de despesa de caixa, consumo/perda/ajuste bloqueando saldo negativo |
| **Financeiro** | Recebimentos parciais (exigem pedido confirmado), estornos (permitidos pós-cancelamento até zerar saldo retido), despesas pagas e aba de conciliação de cancelados |
| **Relatórios** | Filtro de período explícito, pré-visualização reconciliada, exportação `.xlsx` V1 (8 abas incl. `Resumo` e `DicionarioDados`) e exportação do **Dataset analítico V2 (Modelo Estrela)** |
| **Configurações/backup** | Parâmetros padrão de precificação (iniciados em zero), listas editáveis de métodos de pagamento e categorias de despesa, verificação de integridade, backup consistente, teste de restauração isolado e restauração controlada com cópia prévia |

### V2 — ETL analítico, Modelo Estrela e Power BI

- **`reporting/bi_etl.py`** e **`scripts/export_bi_dataset.py`**: geram `DimData`, `DimMaterial`,
  `DimProduto`, `FatoPedidoItem`, `FatoPagamento`, `FatoDespesa`, `FatoEstoque` (e `DimCliente`
  somente em `--mode private`).
- Validação automática: esquema, colunas, tipos inteiros `Int64` (sem `.0` em CSV), FKs
  Fato → Dimensão, ausência de vazamento de PII em `--mode portfolio` e reconciliação exata em
  centavos/milésimos contra `build_dashboard()`.
- Artefatos Power BI prontos em [bi/measures.dax](bi/measures.dax),
  [bi/power_query.m](bi/power_query.m) e [bi/POWER_BI_MODEL.md](bi/POWER_BI_MODEL.md).
- Dataset sintético anonimizado já gerado e validado em
  [sample_data/bi_synthetic/](sample_data/bi_synthetic/).

```powershell
# Exportar dataset sintético (portfólio, sem PII)
.\.venv\Scripts\python.exe scripts\export_bi_dataset.py --from-synthetic --mode portfolio --output-dir sample_data\bi_synthetic

# Exportar base operacional privada (fora do Git)
.\.venv\Scripts\python.exe scripts\export_bi_dataset.py --db-path "$env:LOCALAPPDATA\Paula3DGestao\data\paula3d.db" --mode private --output-dir "$env:LOCALAPPDATA\Paula3DGestao\exports\bi_privado"
```

## Requisitos e execução (Windows PowerShell)

Pré-requisito: Python 3.12.

```powershell
# 1. Criar e ativar o ambiente virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instalar dependências fixadas
python -m pip install --upgrade pip
pip install -r requirements.txt

# 3. Executar uso operacional (banco em %LOCALAPPDATA%\Paula3DGestao\, fora do OneDrive)
.\.venv\Scripts\streamlit.exe run app.py --server.address 127.0.0.1
```

### Modo demonstração (dados sintéticos isolados)

```powershell
.\.venv\Scripts\python.exe scripts\seed_synthetic.py --data-dir demo_data --reset
$env:PAULA3D_DATA_DIR = (Resolve-Path demo_data).Path
.\.venv\Scripts\streamlit.exe run app.py --server.address 127.0.0.1
```

Diretórios `data/`, `backups/`, `exports/`, `demo_data/` e `logs/` são ignorados pelo Git.
Nunca publique bancos reais, backups, logs ou exportações privadas.

## Matriz de critérios validados (RFC-001 Seção 9)

| Critério | Status automatizado |
|---|---|
| Ciclo completo orçamento → entrega sem planilha paralela | Validado (`test_full_order_lifecycle_e2e_backup_restore_and_exports`) |
| Persistência ao reabrir a aplicação (2 sessões) | Validado (`test_persistence_across_two_apptest_sessions`) |
| Referência Tech Spec (0% taxa): custo R\$ 43,48 / contrib. R\$ 56,52 | Validado (`test_tech_spec_reference_without_variable_fee`) |
| Referência Tech Spec (10% taxa): contrib. R\$ 46,52 / margem 46,52% | Validado (`test_tech_spec_reference_with_10pct_variable_fee` + painel + BI) |
| Lote fechado (3 peças por R\$ 50,00 sem perda de centavo) | Validado (`test_closed_lot_price_preserves_exact_cents_and_snapshot` + BI) |
| Receber R\$ 40 + R\$ 60 (saldo 0); estornar R\$ 10 (saldo R\$ 10); bloquear excedente | Validado (`test_payment_partial_refund_and_stage_blocking_rules`) |
| `orcamento` fora de contratado/a receber e sem entrada; `cancelado` bloqueia entrada e permite estorno | Validado (`test_payment_partial_refund_and_stage_blocking_rules`) |
| Estoque 1.000 g − 80 g = 920 g; saída > 920 g rejeitada sem efeito | Validado (`test_stock_ledger_blocks_negative_balance_and_links_purchase_expense`) |
| Reconciliação XLSX (pagamentos, despesas, estoque) e separação de datas | Validado (`test_dashboard_reconciliation_and_xlsx_export_on_synthetic_data`) |
| Reconciliação ETL Modelo Estrela V2 e privacidade do modo portfólio | Validado (`tests/integration/test_bi_etl_v2.py`) |
| Backup consistente e restauração em cópia isolada | Validado (`test_backup_and_restore_preserve_data_and_integrity`) |
| Logging sem nomes/telefones/observações (RNF06) | Validado (`test_logging_excludes_pii_fields`) |
| README com instruções, testes e screenshots sintéticos | Concluído (`docs/images/`) |
| Piloto presencial com dados reais e tempos medidos | Pendente — roteiro em [PILOT_CHECKLIST.md](docs/PILOT_CHECKLIST.md) |
| Montagem visual do projeto Power BI Desktop (`.pbip`) | Concluído ([bi/powerbi_projeto/](bi/powerbi_projeto/README.md)) |

## Testes, lint e benchmark (RNF05)

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe -v -s
```

Última execução registrada (`Windows-11-10.0.26300-SP0`, Python 3.12.10):
- **Ruff:** `All checks passed!`
- **pytest:** **`65 passed in 9.75s`**
- **Benchmark RNF05** (5.000 pedidos, 5.000 itens, 4.000 pagamentos, 500 despesas, 20 materiais
  e 100 movimentações — meta ≤ 2.000 ms):
  - `build_dashboard`: **`179,2 ms`**
  - `list_orders`: **`82,5 ms`**

## Licença

Distribuído sob a licença [MIT](LICENSE).
