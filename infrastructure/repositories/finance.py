"""Repositório SQL parametrizado para pagamentos, estornos e despesas."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class PaymentRecord:
    """Registro persistido da tabela payments."""

    id: int
    order_id: int
    kind: str
    amount_cents: int
    method: str
    occurred_on: str
    notes: str
    created_at: str


@dataclass(frozen=True)
class ExpenseRecord:
    """Registro persistido da tabela expenses."""

    id: int
    order_id: int | None
    category: str
    description: str
    amount_cents: int
    paid_on: str
    notes: str
    created_at: str


@dataclass(frozen=True)
class OrderPaymentTotals:
    """Totais financeiros acumulados de um pedido."""

    receipts_cents: int
    refunds_cents: int
    net_received_cents: int


def get_order_payment_totals(conn: sqlite3.Connection, order_id: int) -> OrderPaymentTotals:
    row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN kind = 'receipt' THEN amount_cents ELSE 0 END), 0)
                AS receipts_cents,
            COALESCE(SUM(CASE WHEN kind = 'refund' THEN amount_cents ELSE 0 END), 0)
                AS refunds_cents
        FROM payments
        WHERE order_id = ?;
        """,
        (order_id,),
    ).fetchone()
    receipts = int(row["receipts_cents"]) if row is not None else 0
    refunds = int(row["refunds_cents"]) if row is not None else 0
    return OrderPaymentTotals(
        receipts_cents=receipts,
        refunds_cents=refunds,
        net_received_cents=receipts - refunds,
    )


def get_order_total_cents(conn: sqlite3.Connection, order_id: int) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(line_total_cents), 0) AS total_cents FROM order_items "
        "WHERE order_id = ?;",
        (order_id,),
    ).fetchone()
    return int(row["total_cents"]) if row is not None else 0


def insert_payment(
    conn: sqlite3.Connection,
    *,
    order_id: int,
    kind: str,
    amount_cents: int,
    method: str,
    occurred_on: str,
    notes: str,
    created_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO payments (order_id, kind, amount_cents, method, occurred_on, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        (order_id, kind, amount_cents, method, occurred_on, notes, created_at),
    )
    return int(cursor.lastrowid)


def list_payments_rows(
    conn: sqlite3.Connection,
    *,
    order_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[PaymentRecord]:
    conditions: list[str] = []
    params: list[object] = []

    if order_id is not None:
        conditions.append("order_id = ?")
        params.append(order_id)
    if start_date is not None:
        conditions.append("occurred_on >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("occurred_on <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT id, order_id, kind, amount_cents, method, occurred_on, notes, created_at
        FROM payments
        {where_sql}
        ORDER BY occurred_on DESC, id DESC;
        """,
        params,
    ).fetchall()

    return [
        PaymentRecord(
            id=int(row["id"]),
            order_id=int(row["order_id"]),
            kind=str(row["kind"]),
            amount_cents=int(row["amount_cents"]),
            method=str(row["method"]),
            occurred_on=str(row["occurred_on"]),
            notes=str(row["notes"]),
            created_at=str(row["created_at"]),
        )
        for row in rows
    ]


def insert_expense(
    conn: sqlite3.Connection,
    *,
    order_id: int | None,
    category: str,
    description: str,
    amount_cents: int,
    paid_on: str,
    notes: str,
    created_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO expenses (
            order_id, category, description, amount_cents, paid_on, notes, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        (order_id, category, description, amount_cents, paid_on, notes, created_at),
    )
    return int(cursor.lastrowid)


def list_expenses_rows(
    conn: sqlite3.Connection,
    *,
    order_id: int | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[ExpenseRecord]:
    conditions: list[str] = []
    params: list[object] = []

    if order_id is not None:
        conditions.append("order_id = ?")
        params.append(order_id)
    if category and category.strip():
        conditions.append("category = ?")
        params.append(category.strip())
    if start_date is not None:
        conditions.append("paid_on >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("paid_on <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT id, order_id, category, description, amount_cents, paid_on, notes, created_at
        FROM expenses
        {where_sql}
        ORDER BY paid_on DESC, id DESC;
        """,
        params,
    ).fetchall()

    return [
        ExpenseRecord(
            id=int(row["id"]),
            order_id=int(row["order_id"]) if row["order_id"] is not None else None,
            category=str(row["category"]),
            description=str(row["description"]),
            amount_cents=int(row["amount_cents"]),
            paid_on=str(row["paid_on"]),
            notes=str(row["notes"]),
            created_at=str(row["created_at"]),
        )
        for row in rows
    ]
