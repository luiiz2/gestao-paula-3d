"""Repositório SQL parametrizado para configurações (tabela settings)."""

from __future__ import annotations

import sqlite3


def get_setting_json(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute(
        "SELECT value_json FROM settings WHERE key = ?;",
        (key,),
    ).fetchone()
    return str(row["value_json"]) if row is not None else None


def upsert_setting_json(
    conn: sqlite3.Connection,
    key: str,
    value_json: str,
    updated_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO settings (key, value_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            value_json = excluded.value_json,
            updated_at = excluded.updated_at;
        """,
        (key, value_json, updated_at),
    )


def list_all_settings(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT key, value_json FROM settings ORDER BY key ASC;").fetchall()
    return {str(row["key"]): str(row["value_json"]) for row in rows}
