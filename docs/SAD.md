# Paula 3D Gestão — Documento de Arquitetura de Software (DAS / SAD)

| Campo | Valor |
|---|---|
| Versão | 0.1 |
| Data | 21/12/2026 |
| Estado | V1 e ETL V2 implementados — aguardando piloto real e `.pbix` manual |
| Referências | [Tech Spec](TECH_SPEC.md) · [RFC 001](RFC-001.md) · [RFC 002 (V2 BI)](RFC-002-v2-bi.md) |

## 1. Direcionadores

Construir um monólito modular de baixo custo operacional, executado localmente. Priorizar integridade de dados, regras testáveis, privacidade, backup e simplicidade. A arquitetura deverá permitir migrar para um banco servidor e outra camada de apresentação sem reescrever as regras centrais.

**Premissa:** uma pessoa, um computador, uma instância de aplicação. Concorrência entre vários operadores, internet e sincronização não são requisitos V1.

## 2. Contexto do sistema

```mermaid
flowchart LR
  U["Operador da Paula 3D"] -->|Navegador local| A["Paula 3D Gestão"]
  A -->|Leitura e escrita| D[("SQLite local")]
  A -->|Exportação| E["Excel (.xlsx)"]
  A -->|Backup consistente| B["Arquivo de backup protegido"]
  E -.->|V2: carga manual| P["Power BI Desktop"]
```

Sistema independente do site comercial existente. Não há integração com a impressora, marketplaces ou APIs na V1. Os dados são alimentados manualmente. Excel é saída de relatório, não a fonte oficial de dados.

## 3. Visão de contêineres e dependências

```mermaid
flowchart TB
  UI["Streamlit · páginas e sessão"] --> S["Serviços de aplicação"]
  S --> C["Domínio · cálculos e regras puras"]
  S --> R["Repositórios · SQL parametrizado"]
  R --> D[("SQLite")]
  S --> Q["Consultas de relatórios"]
  Q --> R
  Q --> DF["Pandas"]
  DF --> X["OpenPyXL / XLSX"]
  S --> BK["Serviço de backup"]
  BK --> D
```

Todos os blocos de aplicação executam no mesmo processo Python; não são microserviços. Interface chama serviços, serviços coordenam domínio e persistência, repositórios convertem dados do banco. A camada de domínio não importa Streamlit ou sqlite3. Pandas é usado para relatórios, não para CRUD transacional.

### 3.1 Módulos

| Módulo | Responsabilidade | Interface de serviço proposta |
|---|---|---|
| Clientes | Cadastro, busca e arquivamento | create_customer, update_customer, archive_customer |
| Pedidos | Itens, preço acordado, orçamento | create_order, confirm_order, cancel_order |
| Custos | Estimativas e preço sugerido | estimate_cost, suggest_price |
| Produção | Transições e histórico | change_stage, list_overdue |
| Materiais | Cadastro, custo de referência, saldo e movimentações | register_movement, register_purchase_entry, get_balance |
| Financeiro | Pagamentos, estornos e despesas | record_payment, record_refund, add_expense |
| Relatórios | Indicadores e exportação | build_dashboard, export_xlsx |
| Administração | Migrações, configurações e backup | migrate, create_backup, restore_backup |

Nomes ilustram interfaces internas, não endpoints REST existentes. A integração entre módulos ocorre por chamadas Python aos serviços/repositórios, sem fila ou chamadas HTTP internas.

## 4. Modelo de dados lógico

```mermaid
erDiagram
  CUSTOMER ||--o{ ORDERS : tem
  ORDERS ||--|{ ORDER_ITEM : inclui
  ORDERS ||--o{ STAGE_EVENT : registra
  ORDERS ||--o{ PAYMENT : recebe
  ORDER_ITEM o|--o{ STOCK_MOVEMENT : consome
  MATERIAL ||--o{ STOCK_MOVEMENT : movimenta
  ORDERS o|--o{ EXPENSE : referencia
```

| Tabela | Atributos mínimos |
|---|---|
| customers | id PK, name, phone opcional, notes, active, created_at |
| orders | id PK, customer_id FK, current_stage, ordered_on, confirmed_on opcional, due_on, notes, created_at, updated_at |
| order_items | id PK, order_id FK, description, quantity, line_total_cents, quote_snapshot_json, cost_base_cents, variable_rate_bps, estimated_fee_cents |
| stage_events | id PK, order_id FK, from_stage, to_stage, reason, changed_at |
| materials | id PK, name, unit, min_qty_milli, reference_unit_cost_cents opcional, active |
| stock_movements | id PK, material_id FK, order_item_id FK opcional, kind, signed_qty_milli, unit_cost_cents opcional, reason, occurred_at |
| payments | id PK, order_id FK, kind (receipt/refund), amount_cents positivo, method, occurred_on, notes |
| expenses | id PK, order_id FK opcional, category, description, amount_cents positivo, paid_on |
| settings | key PK, value_json, updated_at |
| schema_migrations | version PK, applied_at |

PK: chave primária; FK: chave estrangeira. Valores monetários em centavos; taxa em pontos-base (10.000 bps = 100%); quantidades de estoque em milésimos da unidade do cadastro (1.000 representa 1 g, 1 ml ou 1 unidade). Insumos cuja unidade é indivisível aceitam apenas múltiplos de 1.000. Data comercial em ISO 8601 YYYY-MM-DD (calendário local); instantes de auditoria em UTC. A interface converte datas para apresentação local.

Estágios válidos de `orders.current_stage`: `orcamento`, `confirmado`, `modelagem`, `impressao`, `pintura_acabamento`, `embalagem`, `pronto`, `entregue` e `cancelado`. `ordered_on` registra a criação do orçamento/pedido, enquanto `confirmed_on` guarda a data comercial da confirmação (`NULL` enquanto permanecer em `orcamento` ou se for cancelado sem confirmação).

Preço total do pedido é derivado por `SUM(line_total_cents)`, sem fonte concorrente. Tanto `line_total_cents` quanto os custos dos itens representam o lote inteiro daquela linha, evitando erros de arredondamento em kits ou valores fechados (ex.: 3 peças por R$ 50,00); o preço unitário é exibido na interface apenas como valor derivado (`line_total_cents ÷ quantity`). Orçamento guarda JSON imutável dos parâmetros usados e valores calculados; nova versão do orçamento antes da confirmação exige atualização explícita. Após confirmação, preço e fotografia congelados na V1.

Por item, a contribuição estimada em centavos é `line_total_cents − cost_base_cents − estimated_fee_cents`. O painel usa o valor das taxas variáveis salvo no orçamento confirmado, com o arredondamento da precificação. A contribuição do pedido é a soma das contribuições dos itens. Quando o preço total for positivo, a margem estimada é a contribuição total dividida por esse preço.

Saldo do estoque é derivado da soma de movimentos. Para saída/consumo/perda signed_qty_milli < 0; entrada > 0; ajuste pode ser positivo ou negativo. Registrar custo de referência se conhecido, sem apuração contábil de custo médio V1. `materials.reference_unit_cost_cents` (ou a última entrada com custo registrado) funciona apenas como sugestão editável na tela de orçamento, sem alterar orçamentos salvos. Na entrada de estoque por compra, a interface pode oferecer a opção explícita de registrar também a despesa correspondente em `expenses` dentro da mesma transação; movimentos de consumo nunca geram despesas.

### 4.1 Integridade e índices

- FK com ON DELETE RESTRICT para dados históricos; arquivar clientes e materiais em vez de apagar.
- CHECK de valores positivos, quantidade e enums; constraints de nulidade para campos obrigatórios.
- Índices: orders(customer_id), orders(current_stage, due_on), orders(confirmed_on), order_items(order_id), stage_events(order_id, changed_at), stock_movements(material_id, occurred_at), payments(order_id, occurred_on), expenses(paid_on).
- Consultas SQL parametrizadas; PRAGMA foreign_keys=ON e busy_timeout em cada conexão. Não manter uma conexão global compartilhada entre sessões.
- Migrações SQL incrementais numeradas com execução transacional; backup consistente antes de qualquer alteração de esquema.

## 5. Fluxos críticos

### 5.1 Criar pedido e orçamento

```mermaid
sequenceDiagram
  actor U as Operador
  participant I as Streamlit
  participant S as Serviço de pedidos
  participant C as Domínio de custos
  participant D as SQLite
  U->>I: Enviar formulário
  I->>S: Dados validados e itens
  S->>C: Calcular e validar custos
  C-->>S: Estimativa e parâmetros
  S->>D: Transação: pedido, itens, evento inicial
  D-->>S: Commit
  S-->>I: Identificador do pedido
  I-->>U: Exibir confirmação
```

A composição de pedidos com múltiplos itens e o recálculo ao vivo dos custos usam `st.session_state` fora de `st.form` (pois `st.form` congela a reatividade até o envio), enquanto a gravação no banco ocorre apenas em ação explícita de confirmação com proteção contra reenvio/clique duplo, evitando gravações durante reruns do Streamlit. Em caso de erro, rollback e mensagem sem declarar sucesso prematuro.

### 5.2 Consumir material

```mermaid
sequenceDiagram
  actor U as Operador
  participant S as Serviço de materiais
  participant D as SQLite
  U->>S: Registrar consumo e item
  S->>D: BEGIN IMMEDIATE + consultar saldo
  alt Saldo suficiente e insumo válido
    S->>D: Inserir movimentação negativa + COMMIT
    S-->>U: Novo saldo
  else Saldo insuficiente ou erro
    S->>D: ROLLBACK
    S-->>U: Exibir motivo
  end
```

Registrar pagamento ou estorno (`record_payment` e `record_refund`) também usa transação de escrita (`BEGIN IMMEDIATE`), validando o estágio do pedido e os totais no banco dentro da mesma transação: recebimentos (`receipt`) exigem pedido em estágio `confirmado` ou posterior (não cancelado); pedidos `cancelado` bloqueiam novos recebimentos, mas continuam permitindo estornos (`refund`) até zerar eventual valor retido em conciliação. Atualizar etapa e gravar stage_event é uma única operação atômica.

## 6. Estrutura proposta do repositório

```text
paula3d-gestao/
  app.py
  ui/
    pages/
  domain/
    pricing.py
    production.py
    validation.py
  application/
    services/
  infrastructure/
    db.py
    repositories/
    migrations/
      001_initial.sql
    backup.py
  reporting/
    queries.py
    metrics.py
    excel.py
  tests/
    unit/
    integration/
    fixtures/
  docs/
    TECH_SPEC.md
    SAD.md
    RFC-001.md
  data/                   # dev/testes locais, ignorado pelo Git (produção em diretório não sincronizado)
  backups/                # dev/testes locais, ignorado pelo Git (produção em diretório separado)
  exports/                # dev/testes locais, ignorado pelo Git (produção em diretório privado)
  requirements.txt
  pyproject.toml
  .gitignore
  README.md
```

Organização inicial pode agrupar arquivos curtos; separar responsabilidades, sem criar abstrações não utilizadas. SQL explicita fontes e filtros dos indicadores; schemas e fixtures sintéticas são versionados.

## 7. Implantação, operação e recuperação

- Windows: ambiente virtual Python; instalar dependências fixadas; executar streamlit run app.py --server.address 127.0.0.1. O usuário abre o navegador no endereço local exibido. Não expor à rede. O caminho dos dados operacionais é configurável por variável de ambiente (ex.: `PAULA3D_DATA_DIR`).
- Migração no início com cópia prévia se banco já existir; se falhar, interromper inicialização e manter cópia recuperável.
- Backup via API sqlite3.Connection.backup para cópia consistente; não copiar arquivo aberto cegamente. Testar PRAGMA integrity_check (deve retornar ok) e foreign_key_check (sem violações) na cópia.
- Restauração com aplicação parada, backup do banco atual, validação da origem e troca controlada. Pilotar em arquivo separado antes de restaurar dados reais.
- Logs de falhas e operações administrativas, sem nomes, telefones ou observações de clientes. Métricas de negócio não dependem dos logs.
- Manter o banco SQLite ativo em diretório local privado fora de pastas sincronizadas em nuvem (no Windows, ex.: `%LOCALAPPDATA%\Paula3DGestao\`, evitando `Documents` sob OneDrive) para não corromper o arquivo `.db` em uso. Cópias externas devem conter apenas backups consistentes já finalizados. Exportações e cópias podem conter dados pessoais ou comerciais, portanto não publicá-las nem incluí-las no Git.

## 8. Arquitetura analítica (V2 proposta)

SQLite operacional → consulta SQL → extração tabular com Pandas → validação de tipos e contagens → XLSX/CSV sintético para portfólio → Power BI Desktop. Não automatizar atualização na nuvem sem decisão futura.

Modelo estrela sugerido: FatoPedidoItem (granularidade item), FatoPagamento (movimentação), FatoDespesa (despesa paga), FatoEstoque (movimentação), DimData, DimMaterial e DimProduto/descrição padronizada quando houver catálogo. Cliente somente em base privada; dados de demonstração usam identificadores sintéticos. Evitar relacionar diretamente tabelas fato; dimensões filtram fatos. A distinção entre `ordered_on` e `confirmed_on` permite analisar taxa de conversão de orçamentos na V2. Medidas DAX com datas explícitas e reconciliação por período com a aplicação. Não somar margem estimada ao fluxo de caixa.

## 9. Estratégia de testes e qualidade

| Nível | Exemplos |
|---|---|
| Unitário | Precisão de centavos, margem inválida, taxas, transições, datas e validações. |
| Integração | Migração em banco temporário, FK, rollback, estoque insuficiente, pagamento parcial, estorno, bloqueio de recebimento em orçamento/cancelado e estorno pós-cancelamento até zerar saldo retido. |
| Relatórios | Totais em massa sintética conhecida. Conferência da contribuição e da margem com o orçamento em um caso com taxa variável. Verificação de ausência de dupla contagem entre itens e pagamentos e abertura do XLSX com OpenPyXL. |
| Recuperação | Backup e restauração em novo arquivo; contagens e integridade iguais. |
| Piloto | Fluxo do orçamento à entrega, registro de perdas, filtragem, fechamento e exportação. Medição do tempo para registrar sinal, atualizar etapa e lançar consumo nos primeiros pedidos. |

CI configurada em `.github/workflows/ci.yml` executando Ruff, `pytest` e validação da CLI de exportação V2 com dados sintéticos. O piloto presencial na Paula 3D e a montagem visual do `.pbix` no Power BI Desktop permanecem pendentes de validação manual.

## 10. Evolução e limites

| Gatilho | Evolução proposta |
|---|---|
| Dois ou mais operadores simultâneos | PostgreSQL, autenticação individual, autorização e migração validada. |
| Acesso pelo celular fora do computador | Revisar hospedagem, TLS, backup externo, autenticação e proteção dos dados. |
| Notificações automáticas | Serviço agendado, deduplicação, tentativas e auditoria. |
| Integração com marketplaces | Adaptadores isolados, gestão de credenciais, limites e nova RFC. |
| Crescimento de BI | Exportação incremental ou pipeline agendado com reconciliação. |

Aprovar decisões de arquitetura por RFC antes de ampliar a superfície operacional. A arquitetura V1 e o ETL Modelo Estrela V2 estão implementados e verificados em testes automatizados; uso produtivo real depende do piloto presencial ([PILOT_CHECKLIST.md](PILOT_CHECKLIST.md)).
