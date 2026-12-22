"""Gerenciamento de conexões SQLite, transações e migrações numeradas."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from domain.validation import utc_now_iso
from infrastructure.backup import create_backup, verify_database

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def connect(db_path: Path) -> sqlite3.Connection:
    """Abre nova conexão SQLite configurada (FK, busy_timeout e WAL), sem estado global."""
    conn = sqlite3.connect(db_path, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def connection_scope(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Abre uma conexão SQLite para o escopo do bloco e garante seu fechamento."""
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(
    conn: sqlite3.Connection,
    *,
    immediate: bool = False,
) -> Iterator[sqlite3.Connection]:
    """Controla uma transação SQLite explícita com commit/rollback determinísticos."""
    begin_sql = "BEGIN IMMEDIATE;" if immediate else "BEGIN;"
    conn.execute(begin_sql)
    try:
        yield conn
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    else:
        if conn.in_transaction:
            conn.execute("COMMIT;")


def _strip_comment_lines(sql_chunk: str) -> str:
    kept: list[str] = []
    for line in sql_chunk.splitlines():
        if line.strip().startswith("--"):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


def split_sql_statements(sql: str) -> list[str]:
    """Divide script SQL em instruções completas usando sqlite3.complete_statement."""
    statements: list[str] = []
    buffer_lines: list[str] = []

    for line in sql.splitlines():
        if not buffer_lines and (not line.strip() or line.strip().startswith("--")):
            continue
        buffer_lines.append(line)
        candidate = "\n".join(buffer_lines)
        if sqlite3.complete_statement(candidate):
            cleaned = _strip_comment_lines(candidate)
            if cleaned:
                statements.append(cleaned)
            buffer_lines = []

    leftover = _strip_comment_lines("\n".join(buffer_lines))
    if leftover:
        raise ValueError(f"Instrução SQL incompleta na migração: {leftover!r}")

    return statements


def list_migration_files(migrations_dir: Path = MIGRATIONS_DIR) -> list[Path]:
    """Lista arquivos de migração SQL ordenados por nome."""
    if not migrations_dir.is_dir():
        raise FileNotFoundError(f"Diretório de migrações não encontrado: {migrations_dir}")
    return sorted(migrations_dir.glob("*.sql"), key=lambda path: path.name)


def get_applied_migrations(conn: sqlite3.Connection) -> list[str]:
    """Retorna versões já registradas em schema_migrations."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations';"
    ).fetchone()
    if row is None:
        return []
    rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version ASC;").fetchall()
    return [str(item["version"]) for item in rows]


def _pending_migrations(db_path: Path, migrations_dir: Path) -> list[Path]:
    files = list_migration_files(migrations_dir)
    if not db_path.is_file() or db_path.stat().st_size == 0:
        return files
    with connection_scope(db_path) as conn:
        applied = set(get_applied_migrations(conn))
    return [path for path in files if path.stem not in applied]


def migrate(
    db_path: Path,
    *,
    migrations_dir: Path = MIGRATIONS_DIR,
    backup_dir: Path | None = None,
) -> list[str]:
    """Aplica migrações pendentes de forma transacional, com backup prévio opcional."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_existed = db_path.is_file() and db_path.stat().st_size > 0
    pending = _pending_migrations(db_path, migrations_dir)

    if not pending:
        return []

    if db_existed and backup_dir is not None:
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
        backup_path = backup_dir / f"pre_migration_{timestamp}.db"
        create_backup(db_path, backup_path)

    applied_now: list[str] = []
    with connection_scope(db_path) as conn:
        for migration_file in pending:
            sql = migration_file.read_text(encoding="utf-8")
            statements = split_sql_statements(sql)
            version = migration_file.stem
            with transaction(conn, immediate=True):
                for statement in statements:
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?);",
                    (version, utc_now_iso()),
                )
            applied_now.append(version)

    report = verify_database(db_path)
    if not report.ok:
        raise RuntimeError(
            "Falha na verificação de integridade após migração: "
            f"integrity={report.integrity_messages}, fk_violations={report.foreign_key_violations}"
        )

    return applied_now
