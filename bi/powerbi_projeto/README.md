# Paula 3D — Painel Power BI (Modelo Estrela V2)

Projeto Power BI Desktop aberto (**`.pbip`** + **PBIR 4.0** + **`model.bim`**) com visual sóbrio,
sem excesso de informação e 100% em português, pronto para abrir com a base sintética deste
repositório (`sample_data/bi_synthetic/`).

## Como abrir

1. Abra **`Paula3D_Gestao.pbip`** no **Power BI Desktop**.
2. Na primeira abertura, ajuste o parâmetro **`PastaDataset`** para apontar para o caminho absoluto
   da sua pasta de CSVs (por exemplo, `<seu-clone>\sample_data\bi_synthetic` ou uma pasta privada
   exportada localmente):
   - **Transformar dados -> Editar parâmetros -> `PastaDataset` -> OK -> Fechar e Aplicar**.
3. Clique em **Atualizar** (aba *Página Inicial*) para carregar os 7 CSVs em memória.

> Os dados sintéticos prontos ficam em `../../sample_data/bi_synthetic/` (sem dados pessoais).
> Para gerar dados reais fora do Git, execute `scripts/export_bi_dataset.py --mode private`.

## Páginas do painel

1. **Visão Geral (10 visuais):** filtro por mês, 4 KPIs (*Vendas Confirmadas*, *Lucro Estimado*,
   *Fluxo de Caixa*, *Estoque em Alerta*), *Vendas e lucro por produto*, *Pedidos por situação*,
   tabela *Resumo de pedidos* e *Entradas vs. despesas*.
2. **Caixa e Despesas (8 visuais):** filtro por mês, 3 KPIs (*Recebimentos Líquidos*,
   *Despesas Pagas*, *Saldo a Receber*), *Despesas por categoria*, *Meios de pagamento* e tabela
   *Despesas pagas*.
3. **Estoque (6 visuais):** filtro por tipo de material, 2 KPIs (*Itens Abaixo do Mínimo*,
   *Pedidos Confirmados*), *Saldo por material* (unidade própria: `g`, `ml` ou `un`) e tabela
   *Conferência de estoque*.

## Documentação relacionada

- Guia de relacionamentos e reconciliação: [`../POWER_BI_MODEL.md`](../POWER_BI_MODEL.md)
- Medidas DAX: [`../measures.dax`](../measures.dax)
- Consultas Power Query M: [`../power_query.m`](../power_query.m)
