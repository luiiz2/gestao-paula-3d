"""Camada de acesso a dados SQLite: conexão, esquema SQL, CRUD e baixa atômica."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

# Carrega variáveis locais do arquivo .env (não sobrescreve variáveis já definidas no ambiente)
load_dotenv(override=False)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "gestao_paula3d.db"

STATUS_PEDIDOS: tuple[str, ...] = (
    "Orçamento",
    "Fila de Impressão",
    "Pintura/Acabamento",
    "Pronto",
    "Entregue",
)
# Status que disparam a baixa automática do filamento principal (apenas uma vez por pedido)
STATUS_DISPARA_BAIXA: frozenset[str] = frozenset({"Fila de Impressão", "Pronto"})
UNIDADES_INSUMO: tuple[str, ...] = ("g", "ml", "un")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS insumos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL UNIQUE CHECK (length(trim(nome)) > 0),
    categoria TEXT NOT NULL CHECK (length(trim(categoria)) > 0),
    unidade TEXT NOT NULL CHECK (unidade IN ('g', 'ml', 'un')),
    quantidade_atual REAL NOT NULL DEFAULT 0 CHECK (quantidade_atual >= 0),
    estoque_minimo REAL NOT NULL DEFAULT 0 CHECK (estoque_minimo >= 0),
    -- Convenção: R$/kg quando unidade='g'; R$/ml quando 'ml'; R$/un quando 'un'
    custo_unitario REAL NOT NULL DEFAULT 0 CHECK (custo_unitario >= 0),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS pedidos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data_pedido TEXT NOT NULL, -- YYYY-MM-DD
    cliente TEXT NOT NULL CHECK (length(trim(cliente)) > 0),
    produto TEXT NOT NULL CHECK (length(trim(produto)) > 0),
    status TEXT NOT NULL CHECK (
        status IN (
            'Orçamento',
            'Fila de Impressão',
            'Pintura/Acabamento',
            'Pronto',
            'Entregue'
        )
    ),
    insumo_principal_id INTEGER REFERENCES insumos(id) ON DELETE RESTRICT,
    consumo_gramas REAL NOT NULL DEFAULT 0 CHECK (consumo_gramas >= 0),
    custo_producao REAL NOT NULL DEFAULT 0 CHECK (custo_producao >= 0),
    preco_venda REAL NOT NULL DEFAULT 0 CHECK (preco_venda >= 0),
    prazo_entrega TEXT, -- YYYY-MM-DD
    -- Controle anti-baixa dupla ao passar por 'Fila de Impressão' e depois 'Pronto'
    estoque_baixado INTEGER NOT NULL DEFAULT 0 CHECK (estoque_baixado IN (0, 1)),
    criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS movimentacoes_estoque (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    insumo_id INTEGER NOT NULL REFERENCES insumos(id) ON DELETE RESTRICT,
    pedido_id INTEGER REFERENCES pedidos(id) ON DELETE RESTRICT,
    tipo TEXT NOT NULL CHECK (tipo IN ('Entrada', 'Saída')),
    quantidade REAL NOT NULL CHECK (quantidade > 0),
    data TEXT NOT NULL, -- YYYY-MM-DD HH:MM:SS
    observacao TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_pedidos_data_status ON pedidos(data_pedido, status);
CREATE INDEX IF NOT EXISTS idx_pedidos_insumo ON pedidos(insumo_principal_id);
CREATE INDEX IF NOT EXISTS idx_mov_insumo_data ON movimentacoes_estoque(insumo_id, data);
CREATE INDEX IF NOT EXISTS idx_mov_pedido ON movimentacoes_estoque(pedido_id);
"""


def _ler_segredo_streamlit(chave: str) -> str:
    """Lê configuração em st.secrets (Streamlit Community Cloud) sem quebrar fora da UI."""
    try:
        import streamlit as st

        valor = st.secrets.get(chave, "")
        return str(valor).strip() if valor is not None else ""
    except Exception:
        return ""


def get_db_path() -> Path:
    """Resolve o caminho do banco SQLite via DB_PATH (.env / ambiente / st.secrets)."""
    configured = os.getenv("DB_PATH", "").strip() or _ler_segredo_streamlit("DB_PATH")
    if configured:
        candidate = Path(configured).expanduser()
        path = candidate if candidate.is_absolute() else PROJECT_ROOT / candidate
    else:
        path = DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _agora_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def conectar(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Abre conexão SQLite com chaves estrangeiras ativas e garante fechamento."""
    target = Path(db_path) if db_path is not None else get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transacao(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Controla transação imediata para evitar corrida ou atualização parcial."""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    else:
        if conn.in_transaction:
            conn.execute("COMMIT;")


def init_db(db_path: Path | None = None) -> Path:
    """Cria as tabelas e índices necessários caso ainda não existam."""
    target = Path(db_path) if db_path is not None else get_db_path()
    with conectar(target) as conn:
        conn.executescript(SCHEMA_SQL)
    return target


def banco_vazio(db_path: Path | None = None) -> bool:
    """Retorna True se o banco não existir ou se ambas as tabelas insumos e pedidos forem vazias."""
    target = Path(db_path) if db_path is not None else get_db_path()
    if not target.is_file() or target.stat().st_size == 0:
        return True
    with conectar(target) as conn:
        tabelas = {
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('insumos', 'pedidos');"
            ).fetchall()
        }
        if not {"insumos", "pedidos"}.issubset(tabelas):
            return True
        total_insumos = int(conn.execute("SELECT COUNT(*) FROM insumos;").fetchone()[0])
        total_pedidos = int(conn.execute("SELECT COUNT(*) FROM pedidos;").fetchone()[0])
    return total_insumos == 0 and total_pedidos == 0


def limpar_dados(db_path: Path | None = None) -> None:
    """Remove registros de todas as tabelas (uso exclusivo em seed --reset e testes)."""
    with conectar(db_path) as conn, transacao(conn):
        conn.execute("DELETE FROM movimentacoes_estoque;")
        conn.execute("DELETE FROM pedidos;")
        conn.execute("DELETE FROM insumos;")
        conn.execute(
            "DELETE FROM sqlite_sequence "
            "WHERE name IN ('insumos', 'pedidos', 'movimentacoes_estoque');"
        )


# ---------------------------------------------------------------------------
# Operações de Insumos e Movimentações
# ---------------------------------------------------------------------------


def listar_insumos(db_path: Path | None = None) -> list[dict]:
    """Retorna todos os insumos ordenados por categoria e nome."""
    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, nome, categoria, unidade, quantidade_atual,
                   estoque_minimo, custo_unitario, atualizado_em
            FROM insumos
            ORDER BY categoria ASC, nome COLLATE NOCASE ASC;
            """
        ).fetchall()
    return [dict(row) for row in rows]


def listar_insumos_criticos(db_path: Path | None = None) -> list[dict]:
    """Lista insumos ativos com quantidade atual no mínimo ou abaixo."""
    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, nome, categoria, unidade, quantidade_atual,
                   estoque_minimo, custo_unitario, atualizado_em
            FROM insumos
            WHERE estoque_minimo > 0 AND quantidade_atual <= estoque_minimo
            ORDER BY (quantidade_atual / estoque_minimo) ASC, nome ASC;
            """
        ).fetchall()
    return [dict(row) for row in rows]


def criar_insumo(
    db_path: Path | None = None,
    *,
    nome: str,
    categoria: str,
    unidade: str,
    quantidade_atual: float,
    estoque_minimo: float,
    custo_unitario: float,
    data_mov: str | None = None,
) -> int:
    """Cadastra novo insumo e, se houver saldo inicial, registra entrada no histórico."""
    nome_limpo = nome.strip()
    cat_limpa = categoria.strip()
    if not nome_limpo:
        raise ValueError("O nome do insumo é obrigatório.")
    if not cat_limpa:
        raise ValueError("A categoria do insumo é obrigatória.")
    if unidade not in UNIDADES_INSUMO:
        raise ValueError(f"Unidade inválida: {unidade!r}. Use g, ml ou un.")
    if quantidade_atual < 0 or estoque_minimo < 0 or custo_unitario < 0:
        raise ValueError("Quantidades e custo unitário não podem ser negativos.")

    agora = data_mov or _agora_str()
    with conectar(db_path) as conn, transacao(conn):
        cursor = conn.execute(
            """
            INSERT INTO insumos (
                nome, categoria, unidade, quantidade_atual,
                estoque_minimo, custo_unitario, atualizado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                nome_limpo,
                cat_limpa,
                unidade,
                round(float(quantidade_atual), 3),
                round(float(estoque_minimo), 3),
                round(float(custo_unitario), 4),
                agora,
            ),
        )
        insumo_id = int(cursor.lastrowid)
        if quantidade_atual > 0:
            conn.execute(
                """
                INSERT INTO movimentacoes_estoque (
                    insumo_id, pedido_id, tipo, quantidade, data, observacao
                )
                VALUES (?, NULL, 'Entrada', ?, ?, 'Saldo inicial no cadastro');
                """,
                (insumo_id, round(float(quantidade_atual), 3), agora),
            )
    return insumo_id


def atualizar_parametros_insumo(
    db_path: Path | None = None,
    insumo_id: int = 0,
    *,
    estoque_minimo: float,
    custo_unitario: float,
) -> None:
    """Atualiza estoque mínimo e custo unitário de um insumo existente."""
    if estoque_minimo < 0 or custo_unitario < 0:
        raise ValueError("Estoque mínimo e custo unitário não podem ser negativos.")
    with conectar(db_path) as conn, transacao(conn):
        cursor = conn.execute(
            """
            UPDATE insumos
            SET estoque_minimo = ?, custo_unitario = ?, atualizado_em = ?
            WHERE id = ?;
            """,
            (
                round(float(estoque_minimo), 3),
                round(float(custo_unitario), 4),
                _agora_str(),
                insumo_id,
            ),
        )
        if cursor.rowcount == 0:
            raise ValueError(f"Insumo #{insumo_id} não encontrado.")


def registrar_movimentacao_insumo(
    db_path: Path | None = None,
    *,
    insumo_id: int,
    tipo: str,
    quantidade: float,
    observacao: str = "",
    data_mov: str | None = None,
) -> float:
    """Registra entrada ou saída manual de insumo, bloqueando saldo negativo."""
    if tipo not in ("Entrada", "Saída"):
        raise ValueError("O tipo deve ser 'Entrada' ou 'Saída'.")
    qtd = round(float(quantidade), 3)
    if qtd <= 0:
        raise ValueError("A quantidade movimentada deve ser maior que zero.")

    agora = data_mov or _agora_str()
    obs_limpa = observacao.strip() or f"{tipo} manual de estoque"

    with conectar(db_path) as conn, transacao(conn):
        row = conn.execute(
            "SELECT nome, unidade, quantidade_atual FROM insumos WHERE id = ?;",
            (insumo_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Insumo #{insumo_id} não encontrado.")

        saldo_atual = float(row["quantidade_atual"])
        novo_saldo = saldo_atual + qtd if tipo == "Entrada" else saldo_atual - qtd
        if novo_saldo < 0:
            raise ValueError(
                f"Saldo insuficiente para '{row['nome']}': disponível "
                f"{saldo_atual:.2f} {row['unidade']}, saída solicitada {qtd:.2f} {row['unidade']}."
            )

        novo_saldo = round(novo_saldo, 3)
        conn.execute(
            "UPDATE insumos SET quantidade_atual = ?, atualizado_em = ? WHERE id = ?;",
            (novo_saldo, agora, insumo_id),
        )
        conn.execute(
            """
            INSERT INTO movimentacoes_estoque (
                insumo_id, pedido_id, tipo, quantidade, data, observacao
            )
            VALUES (?, NULL, ?, ?, ?, ?);
            """,
            (insumo_id, tipo, qtd, agora, obs_limpa),
        )
    return novo_saldo


def listar_movimentacoes(db_path: Path | None = None, *, limit: int = 200) -> list[dict]:
    """Lista movimentações recentes com nome e unidade do insumo."""
    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT m.id, m.insumo_id, i.nome AS insumo_nome, i.unidade,
                   m.pedido_id, m.tipo, m.quantidade, m.data, m.observacao
            FROM movimentacoes_estoque m
            INNER JOIN insumos i ON i.id = m.insumo_id
            ORDER BY m.data DESC, m.id DESC
            LIMIT ?;
            """,
            (int(limit),),
        ).fetchall()
    return [dict(row) for row in rows]


# ---------------------------------------------------------------------------
# Operações de Pedidos e Baixa Automática Atômica
# ---------------------------------------------------------------------------


def _executar_baixa_pedido(
    conn: sqlite3.Connection,
    *,
    pedido_id: int,
    insumo_id: int,
    consumo_gramas: float,
    status_destino: str,
    data_mov: str,
) -> None:
    """Desconta filamento do insumo e registra saída no histórico (dentro de transação ativa)."""
    row = conn.execute(
        "SELECT nome, unidade, quantidade_atual FROM insumos WHERE id = ?;",
        (insumo_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Insumo principal #{insumo_id} não encontrado.")

    saldo_atual = float(row["quantidade_atual"])
    qtd_baixa = round(float(consumo_gramas), 3)
    if saldo_atual < qtd_baixa:
        raise ValueError(
            f"Saldo insuficiente de '{row['nome']}' para mover o pedido #{pedido_id} "
            f"para '{status_destino}': disponível {saldo_atual:.1f} {row['unidade']}, "
            f"necessário {qtd_baixa:.1f} {row['unidade']}."
        )

    novo_saldo = round(saldo_atual - qtd_baixa, 3)
    conn.execute(
        "UPDATE insumos SET quantidade_atual = ?, atualizado_em = ? WHERE id = ?;",
        (novo_saldo, data_mov, insumo_id),
    )
    conn.execute(
        """
        INSERT INTO movimentacoes_estoque (
            insumo_id, pedido_id, tipo, quantidade, data, observacao
        )
        VALUES (?, ?, 'Saída', ?, ?, ?);
        """,
        (
            insumo_id,
            pedido_id,
            qtd_baixa,
            data_mov,
            f"Baixa automática — Pedido #{pedido_id} ({status_destino})",
        ),
    )
    conn.execute("UPDATE pedidos SET estoque_baixado = 1 WHERE id = ?;", (pedido_id,))


def listar_pedidos(db_path: Path | None = None) -> list[dict]:
    """Retorna todos os pedidos com o nome do insumo principal associado."""
    with conectar(db_path) as conn:
        rows = conn.execute(
            """
            SELECT p.id, p.data_pedido, p.cliente, p.produto, p.status,
                   p.insumo_principal_id, i.nome AS insumo_nome,
                   i.unidade AS insumo_unidade, p.consumo_gramas,
                   p.custo_producao, p.preco_venda, p.prazo_entrega,
                   p.estoque_baixado, p.criado_em
            FROM pedidos p
            LEFT JOIN insumos i ON i.id = p.insumo_principal_id
            ORDER BY p.data_pedido DESC, p.id DESC;
            """
        ).fetchall()
    return [dict(row) for row in rows]


def criar_pedido(
    db_path: Path | None = None,
    *,
    data_pedido: str,
    cliente: str,
    produto: str,
    status: str,
    insumo_principal_id: int | None,
    consumo_gramas: float,
    custo_producao: float,
    preco_venda: float,
    prazo_entrega: str | None = None,
    data_mov: str | None = None,
) -> tuple[int, bool]:
    """Cadastra pedido e executa baixa automática se já entrar em status de produção."""
    cliente_limpo = cliente.strip()
    produto_limpo = produto.strip()
    if not cliente_limpo:
        raise ValueError("Informe o nome do cliente.")
    if not produto_limpo:
        raise ValueError("Informe o nome/descrição do produto.")
    if status not in STATUS_PEDIDOS:
        raise ValueError(f"Status inválido: {status!r}.")
    if consumo_gramas < 0 or custo_producao < 0 or preco_venda < 0:
        raise ValueError("Consumo, custo e preço de venda não podem ser negativos.")

    agora = data_mov or _agora_str()
    baixou_estoque = False

    with conectar(db_path) as conn, transacao(conn):
        cursor = conn.execute(
            """
            INSERT INTO pedidos (
                data_pedido, cliente, produto, status, insumo_principal_id,
                consumo_gramas, custo_producao, preco_venda, prazo_entrega,
                estoque_baixado, criado_em
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?);
            """,
            (
                data_pedido,
                cliente_limpo,
                produto_limpo,
                status,
                insumo_principal_id,
                round(float(consumo_gramas), 3),
                round(float(custo_producao), 2),
                round(float(preco_venda), 2),
                prazo_entrega,
                agora,
            ),
        )
        pedido_id = int(cursor.lastrowid)

        if (
            status in STATUS_DISPARA_BAIXA
            and insumo_principal_id is not None
            and consumo_gramas > 0
        ):
            _executar_baixa_pedido(
                conn,
                pedido_id=pedido_id,
                insumo_id=insumo_principal_id,
                consumo_gramas=consumo_gramas,
                status_destino=status,
                data_mov=agora,
            )
            baixou_estoque = True

    return pedido_id, baixou_estoque


def atualizar_status_pedido(
    db_path: Path | None = None,
    pedido_id: int = 0,
    novo_status: str = "",
    *,
    data_mov: str | None = None,
) -> tuple[bool, str]:
    """Atualiza status do pedido e realiza baixa automática única ao entrar em produção/pronto."""
    if novo_status not in STATUS_PEDIDOS:
        raise ValueError(f"Status inválido: {novo_status!r}.")

    agora = data_mov or _agora_str()
    with conectar(db_path) as conn, transacao(conn):
        row = conn.execute(
            """
            SELECT id, status, insumo_principal_id, consumo_gramas, estoque_baixado
            FROM pedidos
            WHERE id = ?;
            """,
            (pedido_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Pedido #{pedido_id} não encontrado.")

        status_atual = str(row["status"])
        if status_atual == novo_status:
            return False, f"Pedido #{pedido_id} já está em '{novo_status}'."

        conn.execute("UPDATE pedidos SET status = ? WHERE id = ?;", (novo_status, pedido_id))

        baixou_agora = False
        insumo_id = row["insumo_principal_id"]
        consumo = float(row["consumo_gramas"])
        ja_baixado = int(row["estoque_baixado"]) == 1

        if (
            novo_status in STATUS_DISPARA_BAIXA
            and not ja_baixado
            and insumo_id is not None
            and consumo > 0
        ):
            _executar_baixa_pedido(
                conn,
                pedido_id=pedido_id,
                insumo_id=int(insumo_id),
                consumo_gramas=consumo,
                status_destino=novo_status,
                data_mov=agora,
            )
            baixou_agora = True
            msg = (
                f"Pedido #{pedido_id}: '{status_atual}' → '{novo_status}' "
                f"(baixa automática de {consumo:.1f} g registrada)."
            )
        elif ja_baixado and novo_status in STATUS_DISPARA_BAIXA:
            msg = (
                f"Pedido #{pedido_id}: '{status_atual}' → '{novo_status}' "
                "(filamento já havia sido baixado anteriormente)."
            )
        else:
            msg = f"Pedido #{pedido_id}: '{status_atual}' → '{novo_status}'."

    return baixou_agora, msg
