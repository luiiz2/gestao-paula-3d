"""Backup consistente, verificação de integridade e restauração do SQLite."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class IntegrityReport:
    """Resultado das verificações PRAGMA integrity_check e foreign_key_check."""

    ok: bool
    integrity_messages: tuple[str, ...]
    foreign_key_violations: int


@dataclass(frozen=True)
class BackupResult:
    """Resultado de uma operação de backup ou restauração validada."""

    backup_path: Path
    integrity: IntegrityReport


def _timestamp_slug() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")


def verify_database(db_path: Path) -> IntegrityReport:
    """Verifica integridade estrutural e chaves estrangeiras de um arquivo SQLite."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Arquivo de banco não encontrado: {db_path}")

    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        integrity_rows = conn.execute("PRAGMA integrity_check;").fetchall()
        integrity_messages = tuple(str(row[0]) for row in integrity_rows)
        fk_rows = conn.execute("PRAGMA foreign_key_check;").fetchall()
        fk_violations = len(fk_rows)
    finally:
        conn.close()

    ok = integrity_messages == ("ok",) and fk_violations == 0
    return IntegrityReport(
        ok=ok,
        integrity_messages=integrity_messages,
        foreign_key_violations=fk_violations,
    )


def _remove_wal_sidecars(db_path: Path) -> None:
    for suffix in ("-wal", "-shm"):
        sidecar = db_path.with_name(f"{db_path.name}{suffix}")
        if sidecar.exists():
            sidecar.unlink()


def create_backup(
    source_db_path: Path,
    backup_path: Path,
    *,
    clean_wal_sidecars: bool = False,
) -> BackupResult:
    """Cria cópia consistente usando sqlite3.Connection.backup e valida a integridade."""
    if not source_db_path.is_file():
        raise FileNotFoundError(f"Banco de origem não encontrado: {source_db_path}")

    backup_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = backup_path.with_name(f".{backup_path.name}.{os.getpid()}.tmp")

    if tmp_path.exists():
        tmp_path.unlink()

    src_conn = sqlite3.connect(source_db_path, timeout=5.0)
    dst_conn = sqlite3.connect(tmp_path, timeout=5.0)
    try:
        src_conn.execute("PRAGMA busy_timeout = 5000;")
        dst_conn.execute("PRAGMA busy_timeout = 5000;")
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    try:
        report = verify_database(tmp_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    if not report.ok:
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(
            "Backup reprovado na verificação de integridade: "
            f"integrity={report.integrity_messages}, fk_violations={report.foreign_key_violations}"
        )

    if clean_wal_sidecars:
        _remove_wal_sidecars(backup_path)
    os.replace(tmp_path, backup_path)
    return BackupResult(backup_path=backup_path, integrity=report)


def restore_backup(
    backup_path: Path,
    target_db_path: Path,
    *,
    safety_backup_dir: Path | None = None,
) -> BackupResult:
    """Restaura backup validado em destino controlado, gerando cópia prévia se existir."""
    source_report = verify_database(backup_path)
    if not source_report.ok:
        raise RuntimeError(
            "Arquivo de backup inválido para restauração: "
            f"integrity={source_report.integrity_messages}, "
            f"fk_violations={source_report.foreign_key_violations}"
        )

    if target_db_path.is_file() and safety_backup_dir is not None:
        safety_backup_dir.mkdir(parents=True, exist_ok=True)
        safety_path = safety_backup_dir / f"pre_restore_{_timestamp_slug()}.db"
        create_backup(target_db_path, safety_path)

    return create_backup(backup_path, target_db_path, clean_wal_sidecars=True)
