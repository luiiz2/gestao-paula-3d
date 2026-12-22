# Paula 3D Gestão — Especificação Técnica

| Campo | Valor |
|---|---|
| Versão | 0.1 |
| Data | 21/12/2026 |
| Estado | V1 e ETL V2 implementados — aguardando piloto real e `.pbix` manual |
| Escopo | MVP V1 + ETL analítico V2 — uso local pela Paula Personalizados 3D |
| Documentos relacionados | [Arquitetura](SAD.md) · [RFC 001](RFC-001.md) · [RFC 002 (V2 BI)](RFC-002-v2-bi.md) · [Checklist do Piloto](PILOT_CHECKLIST.md) |

## 1. Contexto e objetivo

A Paula Personalizados 3D produz peças sob encomenda, envolvendo orçamento, modelagem, impressão, acabamento, pintura e embalagem. O projeto centraliza informações que, quando dispersas, dificultam saber quais pedidos estão pendentes, quais materiais precisam ser repostos e quanto cada encomenda custa.

**Objetivo:** registrar o ciclo completo de uma encomenda, estimar seus custos, acompanhar a produção, conciliar recebimentos e gerar indicadores reproduzíveis. O sistema também servirá como portfólio de Python, SQL, Pandas, Excel e, em uma segunda etapa, Power BI.

**Hipóteses a validar com a empresa:** uso inicial por uma pessoa em um computador Windows; produção com uma Bambu Lab A1; pedidos predominantemente personalizados; preenchimento manual de dados e custos. Não pressupor acesso a históricos, APIs ou dados financeiros existentes.

## 2. Escopo e critérios de sucesso

| ID | Requisito V1 | Critério de aceitação |
|---|---|---|
| RF01 | Clientes | Cadastrar, editar, buscar e arquivar; preservar o histórico de pedidos. Telefone opcional. |
| RF02 | Pedidos e itens | Registrar pelo menos um item, quantidade, preço final acordado do lote da linha, cliente, data, prazo e observações. Identificador único. |
| RF03 | Orçamento e custo | Calcular uma estimativa discriminada; salvar os parâmetros e valores do orçamento como fotografia histórica. Alterar custos futuros não altera o orçamento salvo. |
| RF04 | Produção | Atualizar etapas e registrar data, etapa anterior, etapa nova e observação; listar pedidos por prazo e etapa. |
| RF05 | Materiais | Cadastrar filamentos, tintas, embalagens e outros insumos com custo de referência opcional; registrar entradas (com opção de lançar a despesa correspondente), consumo, perdas e ajustes; informar saldo e mínimo. |
| RF06 | Financeiro | Registrar despesas pagas, pagamentos parciais e estornos; calcular saldo a receber e fluxo de caixa por período. Exigir pedido confirmado para recebimentos, bloquear novos recebimentos em pedidos cancelados (mantendo estorno permitido até zerar valor retido), impedir estorno superior ao total recebido e recebimento líquido acima do preço acordado. |
| RF07 | Painel | Exibir pedidos ativos, atrasos, recebimentos, despesas, saldo de caixa e margem estimada dos pedidos. Usar a mesma regra de contribuição do orçamento e explicitar a data-base dos filtros. |
| RF08 | Exportação | Gerar arquivo Excel com abas de pedidos, itens, pagamentos, despesas e estoque, respeitando filtros de data aplicáveis; incluir dicionário de dados. |
| RF09 | Backup | Criar e restaurar cópia consistente do SQLite localmente; testar restauração em banco separado. |
| RF10 | Qualidade | Validar entradas, testar cálculos e operações críticas, manter dados após reinício e documentar instalação. |

### Fora do escopo V1

- Login multiusuário, sincronização e acesso remoto.
- Integrações Shopee, Mercado Livre, WhatsApp, Bambu Cloud, pagamentos e emissão fiscal.
- IA, previsão de demanda, automação de mensagens e Power BI integrado ao aplicativo.
- Controle de múltiplas impressoras, planejamento automático e contabilidade fiscal oficial.

## 3. Fluxo operacional

1. Cadastrar ou localizar cliente.
2. Criar orçamento e estimar custos dos itens; informar preço acordado do lote de cada linha.
3. Confirmar pedido (registrando a data de confirmação) e lançar eventual sinal — recebimentos exigem pedido confirmado.
4. Atualizar produção: confirmado → modelagem → impressão → pintura/acabamento → embalagem → pronto → entregue. Etapas não aplicáveis podem ser puladas com justificativa. Orçamento pode ser confirmado ou cancelado; qualquer pedido não entregue pode ser cancelado; reabertura de etapa exige justificativa e histórico.
5. Registrar consumo efetivo dos materiais (inclusive perdas) e pagamentos conforme ocorrem.
6. Conferir pendências e caixa; exportar dados e fazer backup.

Cancelamento não apaga lançamentos, não devolve automaticamente material consumido e não cria estorno fictício. Estorno e eventual devolução física são lançamentos explícitos. Pedido entregue não pode ser cancelado na V1; correções financeiras são registradas separadamente. Após o cancelamento, novos recebimentos ficam bloqueados, enquanto estornos continuam permitidos até zerar eventual saldo retido em conciliação.

## 4. Regras de negócio

### 4.1 Precificação

Valores monetários persistidos como inteiros em centavos; cálculo com Decimal e arredondamento HALF_UP para centavo por componente. Filamento em gramas, energia em kWh, horas em decimal. Custo de um item (para o lote inteiro):

- material = (gramas usados ÷ 1.000) × preço do kg + outros insumos;
- energia = (potência média em W ÷ 1.000) × horas de impressão × tarifa por kWh;
- mão de obra = horas de modelagem, pintura, acabamento e embalagem × taxa horária, separadas do tempo da impressora;
- máquina = horas de impressão × taxa de desgaste por hora (configurável);
- perdas previstas e embalagem = valores explícitos, sem duplicar itens já incluídos;
- taxas/impostos variáveis = preço final × percentual configurado; custos fixos de venda = valor informado.

Custo base = soma dos custos operacionais e fixos, antes das taxas percentuais. Para margem alvo m e taxa variável t (frações): preço sugerido = custo base ÷ (1 − m − t), desde que m ≥ 0, t ≥ 0 e m + t < 1. Para preço já acordado: contribuição estimada = preço − custo base − taxas variáveis. Margem estimada = contribuição ÷ preço, quando preço > 0. Quantidades do lote não devem multiplicar novamente custos já agregados. O preço acordado da linha é persistido pelo lote inteiro (mesmo grão dos custos), evitando erros de centavos em lotes fechados (ex.: 3 peças por R$ 50,00), com preço unitário exibido apenas como referência derivada (`preço do lote ÷ quantidade`).

Exemplo de teste: 80 g a R$ 100/kg, 4 h a 120 W, R$ 1/kWh, R$ 30 de mão de obra, R$ 5 de adicionais e demais custos zero: custo base R$ 43,48; a R$ 100 sem taxas, contribuição R$ 56,52; margem 56,52%. Valores ilustrativos.

Para o mesmo item de R$ 100, uma taxa variável de 10% gera R$ 10,00 de taxas, R$ 46,52 de contribuição e 46,52% de margem no orçamento. Após a confirmação, o painel deve mostrar a mesma contribuição e margem.

Não apresentar defaults de tarifa, potência média ou impostos como medições reais. Custo estimado não equivale a lucro contábil; perdas reais, compras e despesas precisam ser registradas.

### 4.2 Estoque

Saldo = soma das movimentações assinadas, por insumo. Considerar unidades conforme cadastro (grama, mililitro ou unidade inteira), sem misturá-las. Bloquear saída que resulte em saldo negativo; correção mediante ajuste com justificativa. Lançar consumo por item de pedido quando possível. Não baixar automaticamente o estoque ao confirmar orçamento. O custo de referência cadastrado no material (ou a última entrada com custo) serve como sugestão editável na tela de orçamento, sem alterar orçamentos salvos. Ao registrar uma entrada por compra, a interface pode oferecer a opção explícita de lançar também a despesa de caixa correspondente na mesma operação, mantendo a regra de que consumo de estoque nunca gera despesa.

### 4.3 Financeiro e indicadores

- Valor contratado: soma dos itens ao preço final acordado apenas de pedidos confirmados ou em etapa posterior, excluindo orçamentos não confirmados e pedidos cancelados; data-base na data de confirmação (`confirmed_on`).
- Recebimentos líquidos: pagamentos confirmados menos estornos, pela data da movimentação.
- Saldo a receber por pedido confirmado ou em etapa posterior não cancelado: valor acordado − recebimentos líquidos. Orçamentos não confirmados não aceitam recebimento nem entram em saldo a receber. Cancelados bloqueiam novos recebimentos, permitem estorno até zerar o valor retido e exibem eventual saldo retido em pendência de conciliação separada, não saldo a receber.
- Fluxo de caixa: recebimentos líquidos − despesas pagas, pela data de movimentação. Compra de material é despesa de caixa (lançada no Financeiro ou opcionalmente no ato da entrada por compra em Materiais); consumo não é nova saída de caixa.
- **Contribuição e margem estimadas.** Para pedidos confirmados ou em etapa posterior e sem cancelamento, somar a contribuição dos itens, com data-base na data de confirmação (`confirmed_on`). Em cada item, subtrair do preço acordado do lote o custo base e o valor das taxas variáveis registrados no orçamento confirmado. A margem do pedido é a contribuição total dividida pelo valor acordado total, quando positivo. Identificar as métricas como estimadas quando forem exportadas.
- Atraso: prazo anterior à data local de referência e pedido confirmado ainda não entregue/cancelado, inclusive pronto.
- Indicadores de situação atual: estoque e pedidos ativos refletem momento da consulta, não são séries históricas sem reconstrução explícita.

## 5. Stack proposta

| Componente | Escolha | Função |
|---|---|---|
| Linguagem | Python 3.12 (baseline proposta) | Lógica, serviços e análises |
| Interface | Streamlit | Formulários, tabelas, indicadores, navegação |
| Persistência | SQLite + sqlite3 da biblioteca padrão | Dados relacionais e transações |
| Análise | Pandas | Consultas transformadas em DataFrames e indicadores |
| Exportação | OpenPyXL | Geração de XLSX com Pandas |
| Qualidade | pytest, Ruff | Testes e análise estática |
| Versionamento | Git e GitHub | Histórico, revisão e documentação |
| BI V2 | Power BI Desktop | Modelo analítico e visualizações a partir de exportações |

Fixar versões compatíveis no arquivo de dependências após a instalação e os testes. Não exigir Docker, servidor HTTP próprio ou banco remoto na V1.

## 6. Interface e dados

Páginas: Visão geral; Clientes; Pedidos; Produção; Materiais; Financeiro; Relatórios; Configurações/backup. Navegação por menu lateral, português brasileiro, moeda BRL e datas visíveis em dd/mm/aaaa. Interface deve funcionar em resolução de notebook; acesso por celular via internet fica para V4. A montagem de orçamento/pedido com múltiplos itens deve recalcular custos de forma interativa antes da confirmação explícita de gravação, distinguindo claramente o preço do lote e o valor unitário derivado.

Estrutura relacional, restrições, responsabilidade de módulos e diagramas: [SAD.md](SAD.md). Arquivos gerados e banco real ficam fora do Git, em diretório local configurável fora de pastas sincronizadas (no Windows, ex.: `%LOCALAPPDATA%\Paula3DGestao\`, evitando `Documents` sob OneDrive); incluir apenas massa sintética claramente identificada.

## 7. Requisitos não funcionais

- RNF01: persistência transacional; chaves estrangeiras habilitadas em toda conexão; alterações críticas atômicas.
- RNF02: servidor Streamlit limitado a localhost, sem autenticação V1; não publicar porta ou túnel. Proteger aparelho e arquivos com permissões do sistema operacional.
- RNF03: coletar somente nome, telefone opcional e informações comerciais necessárias; nenhuma senha, cartão ou documento pessoal.
- RNF04: manter o banco SQLite ativo em diretório local configurável fora de pastas sincronizadas (no Windows, ex.: `%LOCALAPPDATA%\Paula3DGestao\`, evitando `Documents` sob OneDrive); backup antes de migração e periodicamente; cópia externa apenas de arquivos de backup consistentes já concluídos, em local protegido definido pelo usuário; meta provisória: perda máxima de um dia (RPO), restauração até uma hora (RTO), validada em teste.
- RNF05: consultas e indicadores usuais em até 2 s com 5.000 pedidos/itens em hardware de referência a definir; verificar por benchmark, não assumir desempenho.
- RNF06: mensagens de erro compreensíveis; confirmação de ações irreversíveis; logs sem dados pessoais nem segredos.
- RNF07: testes isolados em banco temporário, com fixtures sintéticas; nenhuma alteração no banco real durante testes.

## 8. Plano incremental

| Marco | Entrega | Condição de conclusão |
|---|---|---|
| M0 | Base, esquema, migração, testes e instruções | Ambiente reproduzível; banco novo inicia corretamente. |
| M1 | Clientes, pedidos, custos | Criar pedido, persistir e recuperar; validar exemplo de precificação. |
| M2 | Produção e estoque | Histórico de etapas; consumo de insumo registrado atomicamente. |
| M3 | Financeiro, painel e Excel | Registrar pagamento parcial e estorno. Reconciliar a contribuição e a margem com o orçamento, conferir o caixa com os lançamentos e validar o Excel. |
| M4 | Backup, revisão e piloto | Testes aprovados, cópia restaurada em base separada e fluxo validado na empresa com medição do tempo de lançamento. |
| V2 | Power BI, modelo analítico e ETL | Relatório e medidas reconciliados com dados exportados. |
| V3+ | Notificações, hospedagem e integrações | Nova RFC e revisão de segurança antes de ampliar acesso. |

Após M1, estimar o prazo dos marcos restantes com base nas horas disponíveis e no ritmo observado. Incluir o tempo para conferir a exportação Excel, testar a restauração do backup e realizar o piloto.

Nos primeiros pedidos do piloto, medir o tempo para registrar um sinal, atualizar uma etapa e lançar o consumo de material. Anotar os campos ou passos que tomarem mais tempo ou gerarem retrabalho e usar essas observações para ajustar os formulários.

## 9. Riscos e mitigação

| Risco | Mitigação |
|---|---|
| Escopo excessivo | Fechar RF01–RF10 antes de IA ou integrações. |
| Custos incorretos | Parâmetros ajustáveis, fotografia histórica e testes determinísticos. |
| Perda do único banco | Backup consistente e teste de restauração. |
| Dados sensíveis no GitHub | .gitignore, dados sintéticos e revisão antes de publicar. |
| Uso simultâneo | Limitar V1 a uma sessão operacional; avaliar PostgreSQL se concorrência surgir. |
| Divergência de indicadores | Dicionário de dados, datas-base e reconciliação de totais. |

## 10. Definição de pronto

Código versionado, README com execução e screenshots sintéticos, migrações reproduzíveis, testes aprovados, exportação Excel e dataset Modelo Estrela V2 conferidos, backup restaurado em teste, CI configurada e documentação atualizada. Resta apenas a etapa presencial fora do código: validação do fluxo por um usuário da Paula 3D com registro dos tempos observados no piloto ([PILOT_CHECKLIST.md](PILOT_CHECKLIST.md)) e montagem visual do `.pbix` no Power BI Desktop ([POWER_BI_MODEL.md](../bi/POWER_BI_MODEL.md)).
