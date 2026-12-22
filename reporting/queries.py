"""Consultas SQL parametrizadas convertidas em DataFrames Pandas (somente leitura)."""

from __future__ import annotations

import sqlite3

import pandas as pd


def _rows_to_df(rows: list[sqlite3.Row], columns: list[str]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=columns)
    data = [tuple(row[col] for col in columns) for row in rows]
    return pd.DataFrame(data, columns=columns)


def fetch_orders_df(
    conn: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    only_confirmed_period: bool = False,
) -> pd.DataFrame:
    """Extrai pedidos agregando itens e pagamentos em CTEs separadas (sem dupla contagem)."""
    columns = [
        "order_id",
        "customer_id",
        "customer_name",
        "current_stage",
        "ordered_on",
        "confirmed_on",
        "due_on",
        "notes",
        "item_count",
        "order_total_cents",
        "cost_base_total_cents",
        "estimated_fee_total_cents",
        "estimated_contribution_cents",
        "receipts_cents",
        "refunds_cents",
        "net_received_cents",
        "receivable_cents",
        "retained_reconciliation_cents",
    ]
    conditions: list[str] = []
    params: list[object] = []

    if only_confirmed_period:
        conditions.append("o.current_stage NOT IN ('orcamento', 'cancelado')")
        conditions.append("o.confirmed_on IS NOT NULL")
        if start_date is not None:
            conditions.append("o.confirmed_on >= ?")
            params.append(start_date)
        if end_date is not None:
            conditions.append("o.confirmed_on <= ?")
            params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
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
                COALESCE(SUM(CASE WHEN kind = 'receipt' THEN amount_cents ELSE 0 END), 0)
                    AS receipts_cents,
                COALESCE(SUM(CASE WHEN kind = 'refund' THEN amount_cents ELSE 0 END), 0)
                    AS refunds_cents
            FROM payments
            GROUP BY order_id
        )
        SELECT
            o.id AS order_id,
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
            COALESCE(it.order_total_cents, 0)
                - COALESCE(it.cost_base_total_cents, 0)
                - COALESCE(it.estimated_fee_total_cents, 0) AS estimated_contribution_cents,
            COALESCE(pt.receipts_cents, 0) AS receipts_cents,
            COALESCE(pt.refunds_cents, 0) AS refunds_cents,
            COALESCE(pt.receipts_cents, 0) - COALESCE(pt.refunds_cents, 0) AS net_received_cents,
            CASE
                WHEN o.current_stage IN ('orcamento', 'cancelado') THEN 0
                WHEN COALESCE(it.order_total_cents, 0)
                    - (COALESCE(pt.receipts_cents, 0) - COALESCE(pt.refunds_cents, 0)) > 0
                THEN COALESCE(it.order_total_cents, 0)
                    - (COALESCE(pt.receipts_cents, 0) - COALESCE(pt.refunds_cents, 0))
                ELSE 0
            END AS receivable_cents,
            CASE
                WHEN o.current_stage = 'cancelado'
                    AND (COALESCE(pt.receipts_cents, 0) - COALESCE(pt.refunds_cents, 0)) > 0
                THEN COALESCE(pt.receipts_cents, 0) - COALESCE(pt.refunds_cents, 0)
                ELSE 0
            END AS retained_reconciliation_cents
        FROM orders o
        INNER JOIN customers c ON c.id = o.customer_id
        LEFT JOIN item_totals it ON it.order_id = o.id
        LEFT JOIN payment_totals pt ON pt.order_id = o.id
        {where_sql}
        ORDER BY o.id ASC;
        """,
        params,
    ).fetchall()
    return _rows_to_df(rows, columns)


def fetch_order_items_df(
    conn: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    only_confirmed_period: bool = False,
) -> pd.DataFrame:
    """Extrai itens de pedidos com contribuição estimada por lote."""
    columns = [
        "item_id",
        "order_id",
        "customer_name",
        "current_stage",
        "ordered_on",
        "confirmed_on",
        "description",
        "quantity",
        "line_total_cents",
        "cost_base_cents",
        "variable_rate_bps",
        "estimated_fee_cents",
        "estimated_contribution_cents",
    ]
    conditions: list[str] = []
    params: list[object] = []

    if only_confirmed_period:
        conditions.append("o.current_stage NOT IN ('orcamento', 'cancelado')")
        conditions.append("o.confirmed_on IS NOT NULL")
        if start_date is not None:
            conditions.append("o.confirmed_on >= ?")
            params.append(start_date)
        if end_date is not None:
            conditions.append("o.confirmed_on <= ?")
            params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT
            oi.id AS item_id,
            oi.order_id,
            c.name AS customer_name,
            o.current_stage,
            o.ordered_on,
            o.confirmed_on,
            oi.description,
            oi.quantity,
            oi.line_total_cents,
            oi.cost_base_cents,
            oi.variable_rate_bps,
            oi.estimated_fee_cents,
            oi.line_total_cents - oi.cost_base_cents - oi.estimated_fee_cents
                AS estimated_contribution_cents
        FROM order_items oi
        INNER JOIN orders o ON o.id = oi.order_id
        INNER JOIN customers c ON c.id = o.customer_id
        {where_sql}
        ORDER BY oi.order_id ASC, oi.id ASC;
        """,
        params,
    ).fetchall()
    return _rows_to_df(rows, columns)


def fetch_payments_df(
    conn: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pd.DataFrame:
    """Extrai movimentações financeiras (recebimentos e estornos) pela data occurred_on."""
    columns = [
        "payment_id",
        "order_id",
        "customer_name",
        "order_stage",
        "kind",
        "amount_cents",
        "signed_amount_cents",
        "method",
        "occurred_on",
        "notes",
    ]
    conditions: list[str] = []
    params: list[object] = []

    if start_date is not None:
        conditions.append("p.occurred_on >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("p.occurred_on <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT
            p.id AS payment_id,
            p.order_id,
            c.name AS customer_name,
            o.current_stage AS order_stage,
            p.kind,
            p.amount_cents,
            CASE WHEN p.kind = 'receipt' THEN p.amount_cents ELSE -p.amount_cents END
                AS signed_amount_cents,
            p.method,
            p.occurred_on,
            p.notes
        FROM payments p
        INNER JOIN orders o ON o.id = p.order_id
        INNER JOIN customers c ON c.id = o.customer_id
        {where_sql}
        ORDER BY p.occurred_on ASC, p.id ASC;
        """,
        params,
    ).fetchall()
    return _rows_to_df(rows, columns)


def fetch_expenses_df(
    conn: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pd.DataFrame:
    """Extrai despesas pagas pela data paid_on."""
    columns = [
        "expense_id",
        "order_id",
        "category",
        "description",
        "amount_cents",
        "paid_on",
        "notes",
    ]
    conditions: list[str] = []
    params: list[object] = []

    if start_date is not None:
        conditions.append("e.paid_on >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("e.paid_on <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT
            e.id AS expense_id,
            e.order_id,
            e.category,
            e.description,
            e.amount_cents,
            e.paid_on,
            e.notes
        FROM expenses e
        {where_sql}
        ORDER BY e.paid_on ASC, e.id ASC;
        """,
        params,
    ).fetchall()
    return _rows_to_df(rows, columns)


def fetch_stock_balances_df(conn: sqlite3.Connection) -> pd.DataFrame:
    """Extrai situação atual do estoque derivada da soma das movimentações."""
    columns = [
        "material_id",
        "name",
        "category",
        "unit",
        "balance_milli",
        "min_qty_milli",
        "reference_unit_cost_cents",
        "active",
        "below_minimum",
    ]
    rows = conn.execute(
        """
        WITH balances AS (
            SELECT material_id, COALESCE(SUM(signed_qty_milli), 0) AS balance_milli
            FROM stock_movements
            GROUP BY material_id
        )
        SELECT
            m.id AS material_id,
            m.name,
            m.category,
            m.unit,
            COALESCE(b.balance_milli, 0) AS balance_milli,
            m.min_qty_milli,
            m.reference_unit_cost_cents,
            m.active,
            CASE
                WHEN m.active = 1 AND m.min_qty_milli > 0
                    AND COALESCE(b.balance_milli, 0) <= m.min_qty_milli
                THEN 1
                ELSE 0
            END AS below_minimum
        FROM materials m
        LEFT JOIN balances b ON b.material_id = m.id
        ORDER BY m.active DESC, m.category ASC, m.name COLLATE NOCASE ASC;
        """
    ).fetchall()
    return _rows_to_df(rows, columns)


def fetch_stock_movements_df(
    conn: sqlite3.Connection,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pd.DataFrame:
    """Extrai histórico de movimentações de estoque filtrado por data."""
    columns = [
        "movement_id",
        "material_id",
        "material_name",
        "unit",
        "order_item_id",
        "kind",
        "signed_qty_milli",
        "unit_cost_cents",
        "reason",
        "occurred_at",
    ]
    conditions: list[str] = []
    params: list[object] = []

    if start_date is not None:
        conditions.append("substr(sm.occurred_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("substr(sm.occurred_at, 1, 10) <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = conn.execute(
        f"""
        SELECT
            sm.id AS movement_id,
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
        ORDER BY sm.occurred_at ASC, sm.id ASC;
        """,
        params,
    ).fetchall()
    return _rows_to_df(rows, columns)
