# Paula 3D — Painel Power BI (Modelo Estrela V2)

Projeto Power BI Desktop aberto (**`.pbip`** + **PBIR 4.0** + **`model.bim`**) com visual sóbrio,
**24 medidas DAX** (incluindo inteligência temporal) e 100% em português.

## Como abrir

1. Abra **`Paula3D_Gestao.pbip`** no **Power BI Desktop**.
2. Ajuste o parâmetro **`PastaDataset`** para o caminho absoluto da pasta **`sample_data\bi_12m`**
   (série histórica de 12 meses, 210 pedidos, Jan–Dez/2026) — ou `sample_data\bi_synthetic` (base
   reduzida de 5 pedidos de reconciliação):
   - **Transformar dados -> Editar parâmetros -> `PastaDataset` -> OK -> Fechar e Aplicar**.
3. Clique em **Atualizar** (aba *Página Inicial*) para carregar os 7 CSVs em memória.

## Páginas do painel

1. **Visão Geral (10 visuais):** filtro por mês, 4 KPIs (*Vendas Confirmadas*, *Lucro Estimado*,
   *Fluxo de Caixa*, *Estoque em Alerta*), *Vendas e lucro por produto*, *Pedidos por situação*,
   tabela *Resumo de pedidos* e gráfico de linha *Evolução mensal (vendas e média 3M)*.
2. **Caixa e Despesas (8 visuais):** filtro por mês, 3 KPIs (*Recebimentos Líquidos*,
   *Despesas Pagas*, *Saldo a Receber*), *Despesas por categoria*, *Meios de pagamento* e tabela
   *Despesas pagas*.
3. **Estoque (6 visuais):** filtro por tipo de material, 2 KPIs (*Itens Abaixo do Mínimo*,
   *Pedidos Confirmados*), *Saldo por material* (unidade própria: `g`, `ml` ou `un`) e tabela
   *Conferência de estoque*.

## Medidas DAX adicionais (pasta `6. Inteligência Temporal e Decisão`)

- `Ticket Médio (BRL)`
- `Faturamento Mês Anterior (BRL)` (`DATEADD`)
- `Crescimento MoM %`
- `Faturamento Acumulado Ano (BRL)` (`TOTALYTD`)
- `Média Móvel 3M (BRL)` (média correta por mês, não por dia)

## Documentação relacionada

- Guia de relacionamentos e reconciliação: [`../POWER_BI_MODEL.md`](../POWER_BI_MODEL.md)
- Medidas DAX completas: [`../measures.dax`](../measures.dax)
- Consultas Power Query M: [`../power_query.m`](../power_query.m)
- Gerador da base 12 meses: `../../scripts/seed_bi_12m.py`
