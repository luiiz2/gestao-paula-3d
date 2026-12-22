"""Repositório SQL parametrizado para materiais e razão de movimentações de estoque."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class MaterialRecord:
    """Registro persistido da tabela materials."""

    id: int
    name: str
    category: str
    unit: str
    min_qty_milli: int
    reference_unit_cost_cents: int | None
    active: bool
    created_at: str


@dataclass(frozen=True)
class MaterialBalanceRecord:
    """Material com saldo derivado da soma das movimentações."""

    id: int
    name: str
    category: str
    unit: str
    min_qty_milli: int
    reference_unit_cost_cents: int | None
    active: bool
    created_at: str
    balance_milli: int
    below_minimum: bool


@dataclass(frozen=True)
class StockMovementRecord:
    """Movimentação de estoque com metadados do material."""

    id: int
    material_id: int
    material_name: str
    unit: str
    order_item_id: int | None
    kind: str
    signed_qty_milli: int
    unit_cost_cents: int | None
    reason: str
    occurred_at: str


def _row_to_material(row: sqlite3.Row) -> MaterialRecord:
    return MaterialRecord(
        id=int(row["id"]),
        name=str(row["name"]),
        category=str(row["category"]),
        unit=str(row["unit"]),
        min_qty_milli=int(row["min_qty_milli"]),
        reference_unit_cost_cents=(
            int(row["reference_unit_cost_cents"])
            if row["reference_unit_cost_cents"] is not None
            else None
        ),
        active=bool(row["active"]),
        created_at=str(row["created_at"]),
    )


def insert_material(
    conn: sqlite3.Connection,
    *,
    name: str,
    category: str,
    unit: str,
    min_qty_milli: int,
    reference_unit_cost_cents: int | None,
    created_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO materials (
            name, category, unit, min_qty_milli,
            reference_unit_cost_cents, active, created_at
        )
        VALUES (?, ?, ?, ?, ?, 1, ?);
        """,
        (name, category, unit, min_qty_milli, reference_unit_cost_cents, created_at),
    )
    return int(cursor.lastrowid)


def update_material_row(
    conn: sqlite3.Connection,
    material_id: int,
    *,
    name: str,
    category: str,
    min_qty_milli: int,
    reference_unit_cost_cents: int | None,
) -> bool:
    cursor = conn.execute(
        """
        UPDATE materials
        SET name = ?, category = ?, min_qty_milli = ?, reference_unit_cost_cents = ?
        WHERE id = ?;
        """,
        (name, category, min_qty_milli, reference_unit_cost_cents, material_id),
    )
    return cursor.rowcount > 0


def update_material_reference_cost(
    conn: sqlite3.Connection,
    material_id: int,
    reference_unit_cost_cents: int,
) -> bool:
    cursor = conn.execute(
        "UPDATE materials SET reference_unit_cost_cents = ? WHERE id = ?;",
        (reference_unit_cost_cents, material_id),
    )
    return cursor.rowcount > 0


def set_material_active(
    conn: sqlite3.Connection,
    material_id: int,
    *,
    active: bool,
) -> bool:
    cursor = conn.execute(
        "UPDATE materials SET active = ? WHERE id = ?;",
        (1 if active else 0, material_id),
    )
    return cursor.rowcount > 0


def get_material_by_id(conn: sqlite3.Connection, material_id: int) -> MaterialRecord | None:
    row = conn.execute(
        """
        SELECT id, name, category, unit, min_qty_milli,
               reference_unit_cost_cents, active, created_at
        FROM materials
        WHERE id = ?;
        """,
        (material_id,),
    ).fetchone()
    return _row_to_material(row) if row is not None else None


def get_material_balance_milli(conn: sqlite3.Connection, material_id: int) -> int:
    row = conn.execute(
        """
        SELECT COALESCE(SUM(signed_qty_milli), 0) AS balance_milli
        FROM stock_movements
        WHERE material_id = ?;
        """,
        (material_id,),
    ).fetchone()
    return int(row["balance_milli"]) if row is not None else 0


def get_last_purchase_unit_cost_cents(conn: sqlite3.Connection, material_id: int) -> int | None:
    row = conn.execute(
        """
        SELECT unit_cost_cents
        FROM stock_movements
        WHERE material_id = ? AND kind = 'entrada' AND unit_cost_cents IS NOT NULL
        ORDER BY occurred_at DESC, id DESC
        LIMIT 1;
        """,
        (material_id,),
    ).fetchone()
    return int(row["unit_cost_cents"]) if row is not None else None


def list_materials_with_balance(
    conn: sqlite3.Connection,
    *,
    include_archived: bool = False,
    category: str | None = None,
    search: str = "",
) -> list[MaterialBalanceRecord]:
    conditions: list[str] = []
    params: list[object] = []

    if not include_archived:
        conditions.append("m.active = 1")

    if category and category.strip():
        conditions.append("m.category = ?")
        params.append(category.strip())

    cleaned_search = search.strip()
    if cleaned_search:
        pattern = f"%{cleaned_search}%"
        conditions.append("(m.name LIKE ? OR m.category LIKE ?)")
        params.extend([pattern, pattern])

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        WITH balances AS (
            SELECT material_id, COALESCE(SUM(signed_qty_milli), 0) AS balance_milli
            FROM stock_movements
            GROUP BY material_id
        )
        SELECT
            m.id,
            m.name,
            m.category,
            m.unit,
            m.min_qty_milli,
            m.reference_unit_cost_cents,
            m.active,
            m.created_at,
            COALESCE(b.balance_milli, 0) AS balance_milli
        FROM materials m
        LEFT JOIN balances b ON b.material_id = m.id
        {where_sql}
        ORDER BY m.active DESC, m.category ASC, m.name COLLATE NOCASE ASC, m.id ASC;
        """,
        params,
    ).fetchall()

    results: list[MaterialBalanceRecord] = []
    for row in rows:
        min_qty = int(row["min_qty_milli"])
        balance = int(row["balance_milli"])
        results.append(
            MaterialBalanceRecord(
                id=int(row["id"]),
                name=str(row["name"]),
                category=str(row["category"]),
                unit=str(row["unit"]),
                min_qty_milli=min_qty,
                reference_unit_cost_cents=(
                    int(row["reference_unit_cost_cents"])
                    if row["reference_unit_cost_cents"] is not None
                    else None
                ),
                active=bool(row["active"]),
                created_at=str(row["created_at"]),
                balance_milli=balance,
                below_minimum=bool(row["active"]) and min_qty > 0 and balance <= min_qty,
            )
        )
    return results


def insert_stock_movement(
    conn: sqlite3.Connection,
    *,
    material_id: int,
    order_item_id: int | None,
    kind: str,
    signed_qty_milli: int,
    unit_cost_cents: int | None,
    reason: str,
    occurred_at: str,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO stock_movements (
            material_id, order_item_id, kind, signed_qty_milli,
            unit_cost_cents, reason, occurred_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?);
        """,
        (material_id, order_item_id, kind, signed_qty_milli, unit_cost_cents, reason, occurred_at),
    )
    return int(cursor.lastrowid)


def list_stock_movements(
    conn: sqlite3.Connection,
    *,
    material_id: int | None = None,
    order_item_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
) -> list[StockMovementRecord]:
    conditions: list[str] = []
    params: list[object] = []

    if material_id is not None:
        conditions.append("sm.material_id = ?")
        params.append(material_id)
    if order_item_id is not None:
        conditions.append("sm.order_item_id = ?")
        params.append(order_item_id)
    if start_date is not None:
        conditions.append("substr(sm.occurred_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("substr(sm.occurred_at, 1, 10) <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)

    rows = conn.execute(
        f"""
        SELECT
            sm.id,
            sm.material_id,
            m.name AS material_name,
            m.unit,
            sm.order_item_id,
            sm.kind,
            sm.signed_qty_milli,
            sm.unit_cost_cents,
            sm.reason,
            sm.occurred_at
        FROM stock_movements sm
        INNER JOIN materials m ON m.id = sm.material_id
        {where_sql}
        ORDER BY sm.occurred_at DESC, sm.id DESC
        LIMIT ?;
        """,
        params,
    ).fetchall()

    return [
        StockMovementRecord(
            id=int(row["id"]),
            material_id=int(row["material_id"]),
            material_name=str(row["material_name"]),
            unit=str(row["unit"]),
            order_item_id=int(row["order_item_id"]) if row["order_item_id"] is not None else None,
            kind=str(row["kind"]),
            signed_qty_milli=int(row["signed_qty_milli"]),
            unit_cost_cents=(
                int(row["unit_cost_cents"]) if row["unit_cost_cents"] is not None else None
            ),
            reason=str(row["reason"]),
            occurred_at=str(row["occurred_at"]),
        )
        for row in rows
    ]
