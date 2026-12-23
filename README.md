# 🖨️ Gestão Paula 3D

Sistema web enxuto focado em **dados, BI e automação** para gerenciar uma operação de impressão
3D sob encomenda (colecionáveis, chaveiros e peças personalizadas pintadas à mão).

Pronto para execução local e deploy gratuito no **Streamlit Community Cloud**.

## Stack Tecnológica

- **Linguagem:** Python 3.10+
- **Interface Web & Dashboard:** Streamlit
- **Banco de Dados:** SQLite (`sqlite3`, SQL puro parametrizado com `PRAGMA foreign_keys = ON`)
- **Dados & Relatórios:** Pandas e OpenPyXL
- **Gráficos Interativos:** Plotly Express
- **Integrações / Ambiente:** Requests e `python-dotenv` (webhook/API de alertas no WhatsApp)

## Arquitetura e Estrutura de Pastas

```text
gestao-paula-3d/
├── app.py                              # Interface Streamlit com menu lateral (4 abas) e alertas globais
├── Abrir_Gestao_Paula_3D.bat           # Abertura fácil com 2 cliques no Windows
├── Criar_Atalho_Area_de_Trabalho.vbs   # Cria atalho "Gestão Paula 3D" na Área de Trabalho
├── src/
│   ├── __init__.py
│   ├── database.py          # Conexão SQLite, esquema relacional, CRUD e baixa atômica
│   ├── analytics.py         # KPIs, séries para Plotly e exportação XLSX/CSV em memória
│   ├── alerts.py            # Verificação de estoque mínimo e disparo WhatsApp (ou simulação)
│   └── seed.py              # Carga fictícia determinística de 2 meses de operação
├── tests/
│   └── test_core_and_ui.py  # Testes de regras de negócio, BI, alertas e AppTest das 4 abas
├── .streamlit/config.toml   # Configuração compatível com local e Streamlit Cloud
├── requirements.txt         # Dependências Python
├── .env.example             # Modelo de variáveis de ambiente (sem segredos)
├── .gitignore               # Ignora .venv, .env e banco SQLite local
└── README.md
```

```mermaid
flowchart LR
  U["Operador / Portfólio"] --> UI["app.py (Streamlit + Plotly)"]
  UI --> DB["src/database.py (SQLite)"]
  UI --> AN["src/analytics.py (Pandas + OpenPyXL)"]
  UI --> AL["src/alerts.py (Requests + dotenv)"]
  AN --> DB
  AL --> DB
  AL -.-> WA["Webhook / API WhatsApp"]
```

## Esquema do Banco de Dados (SQLite)

- **`insumos`**: `id`, `nome`, `categoria`, `unidade` (`g`/`ml`/`un`), `quantidade_atual`,
  `estoque_minimo`, `custo_unitario` (`R$/kg` para `g`, `R$/ml` ou `R$/un`), `atualizado_em`.
- **`pedidos`**: `id`, `data_pedido`, `cliente`, `produto`, `status`
  (`Orçamento`, `Fila de Impressão`, `Pintura/Acabamento`, `Pronto`, `Entregue`),
  `insumo_principal_id` (FK), `consumo_gramas`, `custo_producao`, `preco_venda`,
  `prazo_entrega`, `estoque_baixado` (controle anti-baixa dupla).
- **`movimentacoes_estoque`**: `id`, `insumo_id` (FK), `pedido_id` (FK opcional), `tipo`
  (`Entrada`/`Saída`), `quantidade`, `data`, `observacao`.

## Funcionalidades por Aba

1. **📊 Dashboard de BI:** banner de alerta quando há insumos abaixo do mínimo, filtros por
   período/status, 5 KPIs (`Faturamento Total`, `Lucro Líquido`, `Margem Média (%)`,
   `Filamento Consumido (kg)`, `Pedidos em Aberto`) e 3 gráficos Plotly Express.
2. **📦 Gestão de Pedidos:** cadastro com cálculo automático em tempo real de custo do filamento,
   lucro e margem; tabela interativa (`st.data_editor`) para mudar status com **baixa automática
   e atômica** do filamento ao entrar em `Fila de Impressão` ou `Pronto` (apenas uma vez por
   pedido, bloqueando saldo insuficiente).
3. **🧪 Estoque e Alertas:** destaque visual **vermelho** (Crítico) e **amarelo** (Atenção),
   reposição/saída manual, cadastro/edição de insumos, histórico de movimentações e botão
   **Verificar e Disparar Alertas WhatsApp** com exibição completa do log/payload.
4. **📑 Relatórios:** pré-visualização filtrada e download em memória de **Excel (`.xlsx`)**
   estilizado (4 abas) e **CSV** (base de pedidos e resumo financeiro mensal).

## Prints Sugeridos para o Portfólio

1. **Dashboard de BI** exibindo o banner vermelho de alerta no topo, os 5 KPIs e os 3 gráficos
   Plotly lado a lado.
2. **Gestão de Pedidos** com o cálculo automático ao vivo de custo/margem e a tabela interativa
   mostrando pedidos com `Baixa feita?` marcada.
3. **Estoque e Alertas** destacando itens em vermelho/amarelo e o painel expandido com o log do
   disparo simulado/real do WhatsApp.
4. **Relatórios** com a pré-visualização mensal e os botões de exportação `.xlsx` / `.csv`.

## Como abrir rápido (Windows — 2 cliques)

Não é necessário abrir o PowerShell ou digitar comandos:

1. Dê **2 cliques** no atalho **"Gestão Paula 3D"** na sua Área de Trabalho (ou diretamente em
   `Abrir_Gestao_Paula_3D.bat`). Se precisar recriar o atalho em outro PC, use
   `Criar_Atalho_Area_de_Trabalho.vbs`.
2. Escolha a opção desejada no menu:
   - **`[1]`** Versão Enxuta (Cloud) — porta `8501`
   - **`[2]`** Versão Completa (`main` — 8 páginas) — porta `8502`
   - **`[3]`** As duas ao mesmo tempo (`8501` e `8502` em janelas separadas)
   - **`[4]`** Gerar/Atualizar tabelas do Power BI (ETL da `main`) e abrir a pasta de saída
   - **`[0]`** Sair
3. Se uma porta já estiver rodando, o menu apenas reabre `http://localhost:PORTA` no navegador.
   Se o worktree `..\Gestao_Paula_3D_Main` não existir, ele é recriado automaticamente.

## Instalação Local (linha de comando)

```bash
# 1. Clonar o repositório e entrar na pasta
git clone <url-do-seu-repositorio>
cd gestao-paula-3d

# 2. Criar e ativar o ambiente virtual
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# 3. Instalar dependências
pip install -r requirements.txt

# 4. Criar seu .env local a partir do exemplo
cp .env.example .env
```

## Como popular os dados fictícios (`seed.py`)

```bash
python -m src.seed --reset
```

Cria **8 insumos** e **36 pedidos** distribuídos nos últimos 2 meses (colecionáveis, chaveiros,
bustos pintados à mão, suportes e luminárias), deixando propositalmente 2 insumos em nível
crítico e 1 em nível de atenção para demonstração imediata dos alertas.

## Executar o App e os Testes

```bash
streamlit run app.py
```

Para rodar lint e testes automatizados (em ambiente com `pytest` e `ruff`):

```bash
ruff check .
pytest -v
```

## Variáveis do `.env.example`

| Variável | Padrão | Descrição |
|---|---|---|
| `DB_PATH` | `data/gestao_paula3d.db` | Caminho do arquivo SQLite local |
| `AUTO_SEED_IF_EMPTY` | `true` | Popula automaticamente os 2 meses demo se o banco iniciar vazio (útil no Cloud) |
| `WHATSAPP_WEBHOOK_URL` | *(vazio)* | URL do webhook/API (Evolution API, Z-API, Make, n8n). **Vazio = modo simulação com log** |
| `WHATSAPP_API_TOKEN` | *(vazio)* | Token Bearer opcional enviado no cabeçalho `Authorization` |
| `WHATSAPP_RECIPIENT` | `5511999999999` | Número destino enviado no payload JSON |

## Deploy Gratuito no Streamlit Community Cloud

1. Publique este repositório (branch `versao-enxuta-cloud` ou `main`) no GitHub.
2. Acesse [share.streamlit.io](https://share.streamlit.io) → **New app**.
3. Selecione o repositório, a branch e o arquivo principal `app.py`.
4. (Opcional) Em **Settings → Secrets**, adicione as mesmas chaves do `.env.example`:
   ```toml
   DB_PATH = "data/gestao_paula3d.db"
   AUTO_SEED_IF_EMPTY = "true"
   WHATSAPP_WEBHOOK_URL = ""
   WHATSAPP_API_TOKEN = ""
   WHATSAPP_RECIPIENT = "5511999999999"
   ```
5. Clique em **Deploy**. O banco SQLite será criado e populado automaticamente na inicialização.

> **Auto-seed idempotente e modo simulação:** quando `AUTO_SEED_IF_EMPTY=true` (padrão), o app
> verifica automaticamente na inicialização se o arquivo `.db` ainda não existe ou se as tabelas
> `insumos` e `pedidos` estão vazias — e popula os 2 meses de demonstração uma única vez.
> Recarregar a página ou reiniciar o servidor com dados já existentes **não duplica nem apaga
> registros**. Quando `WHATSAPP_WEBHOOK_URL` não está configurada no `.env` nem nos Secrets do
> Streamlit Cloud, os alertas funcionam automaticamente em **modo simulação** (com log completo e
> sem enviar mensagens reais).

> **Nota sobre persistência no Cloud:** o sistema de arquivos do Streamlit Community Cloud é
> efêmero entre reinícios; para operação real contínua, utilize execução local com backup ou
> banco externo (ex.: PostgreSQL/Supabase).
