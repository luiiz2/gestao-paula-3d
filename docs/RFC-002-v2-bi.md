# RFC 002 — Camada analítica V2 (ETL Modelo Estrela e Power BI Desktop)

| Campo | Valor |
|---|---|
| ID | RFC-002 |
| Autor | Luiz Artur — projeto pessoal |
| Data | 22/12/2026 |
| Status | Aceita — ETL e artefatos implementados (montagem `.pbix` manual no Power BI Desktop) |
| Referências | [RFC 001](RFC-001.md) · [SAD](SAD.md) · [Tech Spec](TECH_SPEC.md) · [Modelo Power BI](../bi/POWER_BI_MODEL.md) |

## 1. Resumo

Definir e implementar a arquitetura analítica **V2** do Paula 3D Gestão prevista na etapa F da
RFC-001 e na Seção 8 do SAD: extração SQL parametrizada + transformação em Pandas para um
**Modelo Estrela** validado, exportado em CSV/XLSX para carga manual no **Power BI Desktop**.

## 2. Motivação e escopo

A V1 resolve o controle operacional no SQLite local com relatórios XLSX. Para análises temporais,
taxa de conversão de orçamentos (`ordered_on` → `confirmed_on`) e portfólio de BI, é necessário um
conjunto tabular normalizado em dimensões e fatos sem relacionar tabelas fato diretamente e sem
expor dados pessoais em demonstrações públicas.

**Dentro do escopo V2:**
- ETL local determinístico (`reporting/bi_etl.py` + `scripts/export_bi_dataset.py`).
- Dois modos explícitos: `portfolio` (anonimizado, sem `DimCliente`) e `private` (com `DimCliente`).
- Validação automática de colunas, tipos (`Int64` sem sufixo `.0` em CSV), integridade referencial
  Fato → Dimensão, ausência de vazamento de PII no modo `portfolio` e reconciliação exata em
  centavos/milésimos contra o painel operacional (`build_dashboard`).
- Artefatos Power BI prontos para importação manual (`bi/measures.dax`, `bi/power_query.m` e
  `bi/POWER_BI_MODEL.md`).
- Dataset sintético versionado em `sample_data/bi_synthetic/`.

**Fora do escopo V2:**
- Atualização automática em nuvem (Power BI Service / gateway) ou banco servidor remoto.
- Publicação de dados reais de clientes, valores comerciais ou arquivos `.pbix` contendo base real.

## 3. Decisões técnicas

1. **Grãos separados e sem join fato–fato:** `FatoPedidoItem` (item de lote), `FatoPagamento`
   (movimentação de caixa), `FatoDespesa` (despesa paga) e `FatoEstoque` (movimentação física).
   Apenas dimensões (`DimData`, `DimMaterial`, `DimProduto` e, no modo privado, `DimCliente`)
   filtram fatos.
2. **Datas explícitas:** `FatoPedidoItem` guarda `ordered_date_key` (relacionamento inativo),
   `confirmed_date_key` (relacionamento ativo) e `due_date_key` (relacionamento inativo).
   `FatoPagamento` usa `occurred_date_key`, `FatoDespesa` usa `paid_date_key` e `FatoEstoque` usa
   `occurred_date_key`.
3. **Separação estrita entre margem estimada e fluxo de caixa:** nenhuma medida DAX soma
   contribuição estimada ao fluxo de caixa. Compras de material aparecem em `FatoDespesa` (caixa) e
   em `FatoEstoque` (físico); consumos não geram saída financeira.
4. **Privacidade por padrão:** o modo padrão do ETL é `portfolio`, omitindo `DimCliente`, notas
   livres e executando varredura automática contra vazamento de `name`/`phone` nas colunas
   exportadas.

## 4. Critérios de aceite

- `build_star_schema` e `export_bi_star_schema` validam 100% das FKs e reconciliam em centavos com
  `build_dashboard` e com saldos de estoque do SQLite.
- Taxa de conversão calculada com `is_first_item_of_order = 1` (80,00% já confirmados e 60,00%
  efetivos não cancelados na massa sintética).
- Dataset sintético em `sample_data/bi_synthetic/` validado por testes automatizados (`pytest`).
- Montagem visual do arquivo `.pbix` ocorre manualmente no Power BI Desktop usando
  [POWER_BI_MODEL.md](../bi/POWER_BI_MODEL.md) (pois o Power BI Desktop não está instalado neste
  ambiente Windows).
