"""Repositório SQL parametrizado para pedidos, itens e histórico de etapas."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class OrderRecord:
    """Registro persistido da tabela orders."""

    id: int
    customer_id: int
    current_stage: str
    ordered_on: str
    confirmed_on: str | None
    due_on: str | None
    notes: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class OrderItemRecord:
    """Registro persistido da tabela order_items."""

    id: int
    order_id: int
    description: str
    quantity: int
    line_total_cents: int
    quote_snapshot_json: str
    cost_base_cents: int
    variable_rate_bps: int
    estimated_fee_cents: int


@dataclass(frozen=True)
class StageEventRecord:
    """Registro persistido da tabela stage_events."""

    id: int
    order_id: int
    from_stage: str | None
    to_stage: str
    reason: str
    changed_at: str


@dataclass(frozen=True)
class OrderSummaryRecord:
    """Visão consolidada de pedido sem dupla contagem entre itens e pagamentos."""

    id: int
    customer_id: int
    customer_name: str
    current_stage: str
    ordered_on: str
    confirmed_on: str | None
    due_on: str | None
    notes: str
    item_count: int
    order_total_cents: int
    cost_base_total_cents: int
    estimated_fee_total_cents: int
    net_received_cents: int


def _row_to_order(row: sqlite3.Row) -> OrderRecord:
    return OrderRecord(
        id=int(row["id"]),
        customer_id=int(row["customer_id"]),
        current_stage=str(row["current_stage"]),
        ordered_on=str(row["ordered_on"]),
        confirmed_on=str(row["confirmed_on"]) if row["confirmed_on"] is not None else None,
        due_on=str(row["due_on"]) if row["due_on"] is not None else None,
        notes=str(row["notes"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_order_item(row: sqlite3.Row) -> OrderItemRecord:
    return OrderItemRecord(
        id=int(row["id"]),
        order_id=int(row["order_id"]),
        description=str(row["description"]),
        quantity=int(row["quantity"]),
        line_total_cents=int(row["line_total_cents"]),
        quote_snapshot_json=str(row["quote_snapshot_json"]),
        cost_base_cents=int(row["cost_base_cents"]),
        variable_rate_bps=int(row["variable_rate_bps"]),
        estimated_fee_cents=int(row["estimated_fee_cents"]),
    )


def _row_to_stage_event(row: sqlite3.Row) -> StageEventRecord:
    return StageEventRecord(
        id=int(row["id"]),
        order_id=int(row["order_id"]),
        from_stage=str(row["from_stage"]) if row["from_stage"] is not None else None,
        to_stage=str(row["to_stage"]),
        reason=str(row["reason"]),
        changed_at=str(row["changed_at"]),
    )


def insert_order(
    conn: sqlite3.Connection,
    *,
    customer_id: int,
    current_stage: str,
    ordered_on: str,
    confirmed_on: str | None,
    due_on: str | None,
    notes: str,
    created_at: str,
    updated_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO orders (
            customer_id, current_stage, ordered_on, confirmed_on,
            due_on, notes, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            customer_id,
            current_stage,
            ordered_on,
            confirmed_on,
            due_on,
            notes,
            created_at,
            updated_at,
        ),
    )
    return int(cursor.lastrowid)


def insert_order_item(
    conn: sqlite3.Connection,
    *,
    order_id: int,
    description: str,
    quantity: int,
    line_total_cents: int,
    quote_snapshot_json: str,
    cost_base_cents: int,
    variable_rate_bps: int,
    estimated_fee_cents: int,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO order_items (
            order_id, description, quantity, line_total_cents,
            quote_snapshot_json, cost_base_cents, variable_rate_bps, estimated_fee_cents
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            order_id,
            description,
            quantity,
            line_total_cents,
            quote_snapshot_json,
            cost_base_cents,
            variable_rate_bps,
            estimated_fee_cents,
        ),
    )
    return int(cursor.lastrowid)


def delete_order_items(conn: sqlite3.Connection, order_id: int) -> None:
    """Remove itens de um orçamento ainda não confirmado antes de substituí-los."""
    conn.execute("DELETE FROM order_items WHERE order_id = ?;", (order_id,))


def insert_stage_event(
    conn: sqlite3.Connection,
    *,
    order_id: int,
    from_stage: str | None,
    to_stage: str,
    reason: str,
    changed_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO stage_events (order_id, from_stage, to_stage, reason, changed_at)
        VALUES (?, ?, ?, ?, ?);
        """,
        (order_id, from_stage, to_stage, reason, changed_at),
    )
    return int(cursor.lastrowid)


def update_order_stage(
    conn: sqlite3.Connection,
    order_id: int,
    *,
    to_stage: str,
    confirmed_on: str | None,
    updated_at: str,
) -> bool:
    cursor = conn.execute(
        """
        UPDATE orders
        SET current_stage = ?, confirmed_on = ?, updated_at = ?
        WHERE id = ?;
        """,
        (to_stage, confirmed_on, updated_at, order_id),
    )
    return cursor.rowcount > 0


def update_order_quote_header(
    conn: sqlite3.Connection,
    order_id: int,
    *,
    ordered_on: str,
    due_on: str | None,
    notes: str,
    updated_at: str,
) -> bool:
    cursor = conn.execute(
        """
        UPDATE orders
        SET ordered_on = ?, due_on = ?, notes = ?, updated_at = ?
        WHERE id = ?;
        """,
        (ordered_on, due_on, notes, updated_at, order_id),
    )
    return cursor.rowcount > 0


def update_order_metadata(
    conn: sqlite3.Connection,
    order_id: int,
    *,
    due_on: str | None,
    notes: str,
    updated_at: str,
) -> bool:
    cursor = conn.execute(
        """
        UPDATE orders
        SET due_on = ?, notes = ?, updated_at = ?
        WHERE id = ?;
        """,
        (due_on, notes, updated_at, order_id),
    )
    return cursor.rowcount > 0


def get_order_by_id(conn: sqlite3.Connection, order_id: int) -> OrderRecord | None:
    row = conn.execute(
        """
        SELECT id, customer_id, current_stage, ordered_on, confirmed_on,
               due_on, notes, created_at, updated_at
        FROM orders
        WHERE id = ?;
        """,
        (order_id,),
    ).fetchone()
    return _row_to_order(row) if row is not None else None


def get_order_item_by_id(conn: sqlite3.Connection, order_item_id: int) -> OrderItemRecord | None:
    row = conn.execute(
        """
        SELECT id, order_id, description, quantity, line_total_cents,
               quote_snapshot_json, cost_base_cents, variable_rate_bps, estimated_fee_cents
        FROM order_items
        WHERE id = ?;
        """,
        (order_item_id,),
    ).fetchone()
    return _row_to_order_item(row) if row is not None else None


def list_order_items(conn: sqlite3.Connection, order_id: int) -> list[OrderItemRecord]:
    rows = conn.execute(
        """
        SELECT id, order_id, description, quantity, line_total_cents,
               quote_snapshot_json, cost_base_cents, variable_rate_bps, estimated_fee_cents
        FROM order_items
        WHERE order_id = ?
        ORDER BY id ASC;
        """,
        (order_id,),
    ).fetchall()
    return [_row_to_order_item(row) for row in rows]


def list_stage_events(conn: sqlite3.Connection, order_id: int) -> list[StageEventRecord]:
    rows = conn.execute(
        """
        SELECT id, order_id, from_stage, to_stage, reason, changed_at
        FROM stage_events
        WHERE order_id = ?
        ORDER BY changed_at ASC, id ASC;
        """,
        (order_id,),
    ).fetchall()
    return [_row_to_stage_event(row) for row in rows]


def order_has_stock_movements(conn: sqlite3.Connection, order_id: int) -> bool:
    row = conn.execute(
        """
        SELECT 1
        FROM stock_movements sm
        INNER JOIN order_items oi ON oi.id = sm.order_item_id
        WHERE oi.order_id = ?
        LIMIT 1;
        """,
        (order_id,),
    ).fetchone()
    return row is not None


def list_orders_summary(
    conn: sqlite3.Connection,
    *,
    customer_id: int | None = None,
    stages: Sequence[str] | None = None,
    search: str = "",
    due_before: str | None = None,
    order_by_due: bool = False,
) -> list[OrderSummaryRecord]:
    """Lista pedidos agregando itens e pagamentos em CTEs separadas (sem dupla contagem)."""
    conditions: list[str] = []
    params: list[object] = []

    if customer_id is not None:
        conditions.append("o.customer_id = ?")
        params.append(customer_id)

    if stages:
        placeholders = ", ".join("?" for _ in stages)
        conditions.append(f"o.current_stage IN ({placeholders})")
        params.extend(stages)

    cleaned_search = search.strip()
    if cleaned_search:
        pattern = f"%{cleaned_search}%"
        if cleaned_search.isdigit():
            conditions.append("(o.id = ? OR c.name LIKE ? OR o.notes LIKE ?)")
            params.extend([int(cleaned_search), pattern, pattern])
        else:
            conditions.append("(c.name LIKE ? OR o.notes LIKE ?)")
            params.extend([pattern, pattern])

    if due_before is not None:
        conditions.append("o.due_on IS NOT NULL AND o.due_on < ?")
        params.append(due_before)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    order_sql = (
        "ORDER BY (o.due_on IS NULL) ASC, o.due_on ASC, o.id ASC"
        if order_by_due
        else "ORDER BY o.id DESC"
    )

    rows = conn.execute(
        f"""
        WITH item_totals AS (
            SELECT
                order_id,
                COUNT(*) AS item_count,
                COALESCE(SUM(line_total_cents), 0) AS order_total_cents,
                COALESCE(SUM(cost_base_cents), 0) AS cost_base_total_cents,
                COALESCE(SUM(estimated_fee_cents), 0) AS estimated_fee_total_cents
            FROM order_items
            GROUP BY order_id
        ),
        payment_totals AS (
            SELECT
                order_id,
                COALESCE(
                    SUM(CASE WHEN kind = 'receipt' THEN amount_cents ELSE -amount_cents END),
                    0
                ) AS net_received_cents
            FROM payments
            GROUP BY order_id
        )
        SELECT
            o.id,
            o.customer_id,
            c.name AS customer_name,
            o.current_stage,
            o.ordered_on,
            o.confirmed_on,
            o.due_on,
            o.notes,
            COALESCE(it.item_count, 0) AS item_count,
            COALESCE(it.order_total_cents, 0) AS order_total_cents,
            COALESCE(it.cost_base_total_cents, 0) AS cost_base_total_cents,
            COALESCE(it.estimated_fee_total_cents, 0) AS estimated_fee_total_cents,
            COALESCE(pt.net_received_cents, 0) AS net_received_cents
        FROM orders o
        INNER JOIN customers c ON c.id = o.customer_id
        LEFT JOIN item_totals it ON it.order_id = o.id
        LEFT JOIN payment_totals pt ON pt.order_id = o.id
        {where_sql}
        {order_sql};
        """,
        params,
    ).fetchall()

    return [
        OrderSummaryRecord(
            id=int(row["id"]),
            customer_id=int(row["customer_id"]),
            customer_name=str(row["customer_name"]),
            current_stage=str(row["current_stage"]),
            ordered_on=str(row["ordered_on"]),
            confirmed_on=str(row["confirmed_on"]) if row["confirmed_on"] is not None else None,
            due_on=str(row["due_on"]) if row["due_on"] is not None else None,
            notes=str(row["notes"]),
            item_count=int(row["item_count"]),
            order_total_cents=int(row["order_total_cents"]),
            cost_base_total_cents=int(row["cost_base_total_cents"]),
            estimated_fee_total_cents=int(row["estimated_fee_total_cents"]),
            net_received_cents=int(row["net_received_cents"]),
        )
        for row in rows
    ]
