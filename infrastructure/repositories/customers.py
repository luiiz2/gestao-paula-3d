"""Repositório SQL parametrizado para clientes."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class CustomerRecord:
    """Registro persistido da tabela customers."""

    id: int
    name: str
    phone: str | None
    notes: str
    active: bool
    created_at: str


def _row_to_customer(row: sqlite3.Row) -> CustomerRecord:
    return CustomerRecord(
        id=int(row["id"]),
        name=str(row["name"]),
        phone=str(row["phone"]) if row["phone"] is not None else None,
        notes=str(row["notes"]),
        active=bool(row["active"]),
        created_at=str(row["created_at"]),
    )


def insert_customer(
    conn: sqlite3.Connection,
    *,
    name: str,
    phone: str | None,
    notes: str,
    created_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO customers (name, phone, notes, active, created_at)
        VALUES (?, ?, ?, 1, ?);
        """,
        (name, phone, notes, created_at),
    )
    return int(cursor.lastrowid)


def update_customer_row(
    conn: sqlite3.Connection,
    customer_id: int,
    *,
    name: str,
    phone: str | None,
    notes: str,
) -> bool:
    cursor = conn.execute(
        """
        UPDATE customers
        SET name = ?, phone = ?, notes = ?
        WHERE id = ?;
        """,
        (name, phone, notes, customer_id),
    )
    return cursor.rowcount > 0


def set_customer_active(
    conn: sqlite3.Connection,
    customer_id: int,
    *,
    active: bool,
) -> bool:
    cursor = conn.execute(
        "UPDATE customers SET active = ? WHERE id = ?;",
        (1 if active else 0, customer_id),
    )
    return cursor.rowcount > 0


def get_customer_by_id(conn: sqlite3.Connection, customer_id: int) -> CustomerRecord | None:
    row = conn.execute(
        """
        SELECT id, name, phone, notes, active, created_at
        FROM customers
        WHERE id = ?;
        """,
        (customer_id,),
    ).fetchone()
    return _row_to_customer(row) if row is not None else None


def list_customers_rows(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    include_archived: bool = False,
) -> list[CustomerRecord]:
    conditions: list[str] = []
    params: list[object] = []

    if not include_archived:
        conditions.append("active = 1")

    cleaned_query = query.strip()
    if cleaned_query:
        pattern = f"%{cleaned_query}%"
        conditions.append("(name LIKE ? OR COALESCE(phone, '') LIKE ? OR notes LIKE ?)")
        params.extend([pattern, pattern, pattern])

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT id, name, phone, notes, active, created_at
        FROM customers
        {where_sql}
        ORDER BY active DESC, name COLLATE NOCASE ASC, id ASC;
        """,
        params,
    ).fetchall()
    return [_row_to_customer(row) for row in rows]
