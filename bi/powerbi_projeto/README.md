# Paula 3D — Painel Power BI (Modelo Estrela V2)

Projeto Power BI Desktop aberto (**`.pbip`** + **PBIR 4.0** + **`model.bim`**) em grade executiva
`1280×720`, com **4 páginas focadas**, **25 medidas DAX** e 100% em português.

## Como abrir

1. Abra **`Paula3D_Gestao.pbip`** no **Power BI Desktop**.
2. Ajuste o parâmetro **`PastaDataset`** para o caminho absoluto de **`sample_data\bi_12m`**
   (12 meses, 210 pedidos, Jan–Dez/2026) — ou `sample_data\bi_synthetic` (5 pedidos de teste):
   - **Transformar dados -> Editar parâmetros -> `PastaDataset` -> OK -> Fechar e Aplicar**.
3. Clique em **Atualizar** (aba *Página Inicial*) para carregar os 7 CSVs.

## Estrutura das 4 páginas

1. **Resumo Executivo (`13 visuais`)** — *Como está o negócio no ano e mês a mês?*
   - Filtros: `Mês` e `Situação`.
   - 5 KPIs: *Valor Contratado*, *Contribuição Est.*, *Margem Estimada*, *Ticket Médio* e *Variação MoM*.
   - Gráfico principal (combo): *Evolução Mensal: Vendas, Contribuição e Média Móvel 3M*.
   - Ranking: *Contribuição por Produto*.
   - Base: *Pedidos por Situação (R\$)*, *Caixa Mensal: Entradas vs. Despesas* e tabela *Desempenho por Produto*.
2. **Caixa e Financeiro (`14 visuais`)** — *Quanto entrou, quanto saiu e o que falta receber?*
   - Filtros: `Mês` e `Forma`.
   - 5 KPIs: *Recebimentos Brutos*, *Estornos*, *Recebimentos Líquidos*, *Despesas Pagas* e *Fluxo de Caixa*.
   - Gráficos: *Entradas Líquidas vs. Despesas Pagas (Mensal)*, *Despesas por Categoria* e *Meios de Pagamento*.
   - Base: *Saldo a Receber*, *Retido em Cancelados* e tabela *Detalhe de Despesas*.
3. **Funil e Conversão (`12 visuais`)** — *Quantos orçamentos viram venda e onde estão os custos?*
   - Filtros: `Mês` e `Situação`.
   - 4 KPIs: *Orçamentos Criados*, *Já Confirmados*, *Conversão Geral* e *Conversão Efetiva*.
   - Gráficos: *Orçamentos vs. Confirmados por Mês* e *Vendas, Custo Base e Contribuição por Produto*.
   - Base: *Custo Base Estimado*, *Taxas Variáveis Est.* e tabela *Pagamentos e Estornos*.
4. **Estoque e Operação (`9 visuais`)** — *O que precisa comprar e onde estão os movimentos?*
   - Filtros: `Categoria` e `Material`.
   - 3 KPIs: *Itens Abaixo do Mínimo*, *Pedidos Confirmados* e *Movimentações de Estoque*.
   - Gráfico + conferência: *Saldo Físico Atual por Material* (unidade própria: `g`, `ml`, `un`) e *Conferência: Saldo vs. Mínimo*.
   - Base: *Histórico de Movimentações de Estoque*.

## Documentação relacionada

- Modelo e reconciliação: [`../POWER_BI_MODEL.md`](../POWER_BI_MODEL.md)
- Medidas DAX (25): [`../measures.dax`](../measures.dax)
- Consultas Power Query M: [`../power_query.m`](../power_query.m)
- Base 12 meses: `../../scripts/seed_bi_12m.py`
