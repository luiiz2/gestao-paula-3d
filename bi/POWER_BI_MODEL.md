# Modelo Analítico Power BI Desktop (V2)

Este guia documenta a carga manual do **Modelo Estrela V2** gerado pelo ETL
(`reporting/bi_etl.py` / `scripts/export_bi_dataset.py`) no Power BI Desktop.

> **Nota:** o Power BI Desktop não está instalado neste ambiente de desenvolvimento; portanto,
> o repositório entrega o dataset sintético validado (`sample_data/bi_synthetic/`), as consultas
> Power Query ([power_query.m](power_query.m)) e as medidas DAX ([measures.dax](measures.dax)),
> mas não inclui um arquivo `.pbix` compilado.

## Diagrama do Modelo Estrela

```mermaid
erDiagram
  DimData ||--o{ FatoPedidoItem : "confirmed_date_key (ativo)"
  DimData ||--o{ FatoPedidoItem : "ordered_date_key (inativo)"
  DimData ||--o{ FatoPedidoItem : "due_date_key (inativo)"
  DimProduto ||--o{ FatoPedidoItem : "product_key"
  DimData ||--o{ FatoPagamento : "occurred_date_key"
  DimData ||--o{ FatoDespesa : "paid_date_key"
  DimData ||--o{ FatoEstoque : "occurred_date_key"
  DimMaterial ||--o{ FatoEstoque : "material_key"
  DimCliente ||--o{ FatoPedidoItem : "customer_key (somente modo private)"
  DimCliente ||--o{ FatoPagamento : "customer_key (somente modo private)"
```

## Relacionamentos obrigatórios (direção única: Dimensão → Fato)

| Origem (1) | Destino (*) | Ativo | Observação |
|---|---|---|---|
| `DimData[date_key]` | `FatoPedidoItem[confirmed_date_key]` | Sim | Data-base de Valor Contratado e Contribuição Estimada |
| `DimData[date_key]` | `FatoPedidoItem[ordered_date_key]` | Não | Ativado via `USERELATIONSHIP` para taxa de conversão |
| `DimData[date_key]` | `FatoPedidoItem[due_date_key]` | Não | Uso opcional para análise de prazos |
| `DimProduto[product_key]` | `FatoPedidoItem[product_key]` | Sim | Descrição padronizada |
| `DimData[date_key]` | `FatoPagamento[occurred_date_key]` | Sim | Data-base de recebimentos/estornos |
| `DimData[date_key]` | `FatoDespesa[paid_date_key]` | Sim | Data-base de despesas pagas |
| `DimData[date_key]` | `FatoEstoque[occurred_date_key]` | Sim | Data da movimentação física |
| `DimMaterial[material_key]` | `FatoEstoque[material_key]` | Sim | Material e unidade (nunca somar `g` + `ml` + `un` juntos!) |
| `DimCliente[customer_key]` | `FatoPedidoItem[customer_key]` | Sim | **Apenas no modo `private`** (base local privada) |
| `DimCliente[customer_key]` | `FatoPagamento[customer_key]` | Sim | **Apenas no modo `private`** (base local privada) |

Nunca crie relacionamentos diretos entre `FatoPedidoItem`, `FatoPagamento`, `FatoDespesa` e
`FatoEstoque`.

## Passo a passo de carga manual no Power BI Desktop

1. Gerar ou reutilizar os dados:
   - Portfólio sintético já pronto: `sample_data/bi_synthetic/`
   - Base operacional privada (fora do Git):
     ```powershell
     .\.venv\Scripts\python.exe scripts\export_bi_dataset.py --db-path "$env:LOCALAPPDATA\Paula3DGestao\data\paula3d.db" --mode private --output-dir "$env:LOCALAPPDATA\Paula3DGestao\exports\bi_privado"
     ```
2. No Power BI Desktop, crie o parâmetro `PastaDataset` apontando para o diretório gerado.
3. Crie as consultas usando os blocos de [power_query.m](power_query.m) (locale `"en-US"` já
   configurado para leitura correta de decimais `.` nos CSVs UTF-8).
4. Configure os relacionamentos da tabela acima (cardinalidade `1:*`, filtro único).
5. Marque `DimData` como tabela de datas (`date_iso`).
6. Crie uma tabela de medidas `_Medidas` e cole as fórmulas de [measures.dax](measures.dax).

## Valores de reconciliação esperados (massa sintética `sample_data/bi_synthetic/`)

| Indicador | Valor esperado |
|---|---|
| Valor Contratado (BRL) | R\$ 230,00 |
| Contribuição Estimada (BRL) | R\$ 134,52 (caso referência 10%: R\$ 46,52 / 46,52%) |
| Recebimentos Líquidos (BRL) | R\$ 140,00 (bruto R\$ 150,00 − estorno R\$ 10,00) |
| Despesas Pagas (BRL) | R\$ 231,00 |
| Fluxo de Caixa (BRL) | −R\$ 91,00 |
| Taxa de Conversão (já confirmados) | 80,00% (4 de 5 pedidos) |
| Taxa de Conversão Efetiva (não cancelados) | 60,00% (3 de 5 pedidos) |
| Saldo PLA Branco (Demo) | 905 g |
| Saldo PLA Preto (Demo) | 250 g (abaixo do mínimo de 300 g) |
| Saldo Tinta Acrílica Fosca (Demo) | 200 ml |
| Saldo Caixa Kraft P (Demo) | 19 un |
