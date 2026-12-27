# Gestão Paula 3D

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
│   └── seed.py              # Carga fictícia determinística de 12 meses (janeiro até hoje)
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

1. **Visão Geral:** alerta de estoque mínimo, filtros por período/status, 5 KPIs
   (`Faturamento`, `Lucro líquido`, `Margem média`, `Filamento consumido`, `Pedidos em aberto`),
   próximas entregas e 3 gráficos executivos.
2. **Pedidos:** cadastro com cálculo automático em tempo real de custo, lucro e margem; cards
   com avanço rápido de status e edição em lote (`st.data_editor`) com **baixa automática e
   atômica** do filamento ao iniciar impressão ou marcar como pronto.
3. **Estoque e Alertas:** status visual **Crítico** (vermelho), **Atenção** (amarelo) e **Normal**
   (verde), reposição/saída manual, cadastro/parâmetros, histórico e botão **Verificar e disparar
   alertas WhatsApp** com registro completo do disparo.
4. **Relatórios:** pré-visualização filtrada e download em memória de **Excel (`.xlsx`)**
   estilizado (4 abas) e **CSV** (base de pedidos e resumo financeiro mensal).

## Capturas de Tela

### Visão Geral — estado inicial limpo (sem dados fictícios)
![Visão Geral zerada com botão para carregar demonstração](docs/images/01_visao_geral_inicial.png)

### Visão Geral — KPIs e próximas entregas (dados de demonstração)
![Visão Geral com indicadores, alerta de estoque e entregas](docs/images/02_visao_geral_graficos.png)

### Visão Geral — gráficos executivos
![Gráficos de faturamento, distribuição por status e produtos mais lucrativos](docs/images/02b_graficos_bi.png)

### Pedidos — cadastro com cálculo automático e avanço rápido de status
![Tela de Pedidos com cards de status](docs/images/03_pedidos.png)

### Estoque e Alertas — barras de saldo e controle de mínimo
![Tela de Estoque e Alertas com barras de saldo](docs/images/04_estoque_alertas.png)

### Relatórios — exportação em Excel (.xlsx) e CSV
![Tela de Relatórios e exportação](docs/images/05_relatorios.png)

## Como abrir rápido (Windows — 2 cliques)

Não é necessário abrir o PowerShell ou digitar comandos:

1. **Atalho na Área de Trabalho ("Gestão Paula 3D"):** abre **direto** a versão simples
   (`--run-enxuta`, porta `8501`) no navegador, sem exibir menu. Se o sistema já estiver rodando,
   apenas reabre a aba no navegador. Para recriar o atalho em outro computador, dê 2 cliques em
   `Criar_Atalho_Area_de_Trabalho.vbs`.
2. **Menu avançado (`Abrir_Gestao_Paula_3D.bat`):** ao abrir o `.bat` diretamente, você escolhe:
   - **`[1]`** Versão Simples (Cloud) — porta `8501`
   - **`[2]`** Versão Completa (`main` — 8 páginas) — porta `8502`
   - **`[3]`** As duas ao mesmo tempo (`8501` e `8502` em janelas separadas)
   - **`[4]`** Gerar/Atualizar tabelas do Power BI (ETL da `main`) e abrir a pasta de saída
   - **`[0]`** Sair
3. Se o worktree `..\Gestao_Paula_3D_Main` não existir ao usar as opções `[2]`, `[3]` ou `[4]`,
   ele é recriado automaticamente.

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

Cria **8 insumos** e **180 pedidos** distribuídos desde **janeiro** até a data atual
(colecionáveis, chaveiros, bustos pintados à mão, suportes e luminárias), com crescimento
sazonal e deixando propositalmente 2 insumos em nível crítico e 1 em nível de atenção para
demonstração imediata dos alertas e filtros de data.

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
| `AUTO_SEED_IF_EMPTY` | `false` | Se `true`, popula automaticamente os 2 meses demo se o banco iniciar vazio. Com `false`, inicia zerado com botão para carregar demonstração |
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

> **Início zerado, demonstração sob demanda e modo simulação:** por padrão
> (`AUTO_SEED_IF_EMPTY=false`), o sistema inicia **limpo**, sem dados fictícios, exibindo o botão
> **Carregar dados de demonstração** na **Visão Geral** (e no menu lateral, onde também há **Limpar
> base (zerar dados)**). Se desejar carga automática de 2 meses de exemplo ao subir no Streamlit
> Community Cloud, defina `AUTO_SEED_IF_EMPTY = "true"` nos *Secrets* — a rotina é idempotente e
> não duplica nem apaga dados existentes. Quando `WHATSAPP_WEBHOOK_URL` não está configurada no
> `.env` nem nos *Secrets*, os alertas rodam em **modo simulação** (com log completo e sem enviar
> mensagens reais).

> **Nota sobre persistência no Cloud:** o sistema de arquivos do Streamlit Community Cloud é
> efêmero entre reinícios; para operação real contínua, utilize execução local com backup ou
> banco externo (ex.: PostgreSQL/Supabase).

## Licença

Distribuído sob a licença [MIT](LICENSE).
