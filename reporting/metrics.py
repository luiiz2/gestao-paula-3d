"""Cálculo de indicadores do painel reconciliados com as regras do domínio."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from domain.production import ACTIVE_PRODUCTION_STAGES
from domain.validation import ValidationError, parse_iso_date
from infrastructure.db import connection_scope
from reporting.queries import (
    fetch_expenses_df,
    fetch_orders_df,
    fetch_payments_df,
    fetch_stock_balances_df,
)

_HUNDRED = Decimal("100")
_PCT_QUANT = Decimal("0.01")


@dataclass(frozen=True)
class DashboardMetrics:
    """Indicadores separados explicitamente por data-base e situação atual."""

    start_date: str | None
    end_date: str | None
    reference_date: str
    # Regime de pedidos (data-base: confirmed_on; exclui orcamento e cancelado)
    confirmed_orders_count: int
    contracted_cents: int
    estimated_cost_base_cents: int
    estimated_fees_cents: int
    estimated_contribution_cents: int
    estimated_margin_pct: Decimal | None
    # Fluxo de caixa (data-base: occurred_on / paid_on)
    receipts_cents: int
    refunds_cents: int
    net_receipts_cents: int
    expenses_cents: int
    cash_flow_cents: int
    # Situação atual (ponto no tempo)
    open_quotes_count: int
    active_orders_count: int
    overdue_orders_count: int
    total_receivable_cents: int
    cancelled_retained_count: int
    cancelled_retained_cents: int
    low_stock_materials_count: int


def validate_period(start_date: str | None, end_date: str | None) -> tuple[str | None, str | None]:
    """Valida datas ISO opcionais de filtro de período."""
    start_d = parse_iso_date(start_date, "data inicial") if start_date else None
    end_d = parse_iso_date(end_date, "data final") if end_date else None
    if start_d is not None and end_d is not None and start_d > end_d:
        raise ValidationError("A data inicial não pode ser posterior à data final.")
    return (
        start_d.isoformat() if start_d is not None else None,
        end_d.isoformat() if end_d is not None else None,
    )


def _sum_int_col(values: object) -> int:
    """Soma coluna inteira com precisão exata Python (sem perda de int64/float)."""
    return sum(int(v) for v in values)  # type: ignore[attr-defined]


def build_dashboard(
    db_path: Path,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    reference_date: date | None = None,
) -> DashboardMetrics:
    """Calcula indicadores do painel com reconciliação estrita entre pedidos e caixa."""
    clean_start, clean_end = validate_period(start_date, end_date)
    ref_date = reference_date or date.today()
    ref_iso = ref_date.isoformat()

    with connection_scope(db_path) as conn:
        all_orders_df = fetch_orders_df(conn, only_confirmed_period=False)
        period_orders_df = (
            fetch_orders_df(
                conn,
                start_date=clean_start,
                end_date=clean_end,
                only_confirmed_period=True,
            )
            if (clean_start is not None or clean_end is not None)
            else all_orders_df[
                ~all_orders_df["current_stage"].isin(["orcamento", "cancelado"])
            ]
        )
        payments_df = fetch_payments_df(conn, start_date=clean_start, end_date=clean_end)
        expenses_df = fetch_expenses_df(conn, start_date=clean_start, end_date=clean_end)
        stock_df = fetch_stock_balances_df(conn)

    # Regime de pedidos confirmados
    confirmed_orders_count = len(period_orders_df)
    contracted_cents = _sum_int_col(period_orders_df["order_total_cents"])
    estimated_cost_base_cents = _sum_int_col(period_orders_df["cost_base_total_cents"])
    estimated_fees_cents = _sum_int_col(period_orders_df["estimated_fee_total_cents"])
    estimated_contribution_cents = (
        contracted_cents - estimated_cost_base_cents - estimated_fees_cents
    )

    estimated_margin_pct: Decimal | None = None
    if contracted_cents > 0:
        margin_raw = (Decimal(estimated_contribution_cents) * _HUNDRED) / Decimal(
            contracted_cents
        )
        estimated_margin_pct = margin_raw.quantize(_PCT_QUANT, rounding=ROUND_HALF_UP)

    # Fluxo de caixa no período
    receipts_df = payments_df[payments_df["kind"] == "receipt"]
    refunds_df = payments_df[payments_df["kind"] == "refund"]
    receipts_cents = _sum_int_col(receipts_df["amount_cents"])
    refunds_cents = _sum_int_col(refunds_df["amount_cents"])
    net_receipts_cents = receipts_cents - refunds_cents
    expenses_cents = _sum_int_col(expenses_df["amount_cents"])
    cash_flow_cents = net_receipts_cents - expenses_cents

    # Situação atual (ponto no tempo)
    open_quotes_count = int((all_orders_df["current_stage"] == "orcamento").sum())
    active_mask = all_orders_df["current_stage"].isin(list(ACTIVE_PRODUCTION_STAGES))
    active_orders_df = all_orders_df[active_mask]
    active_orders_count = len(active_orders_df)

    overdue_orders_count = 0
    for due_value in active_orders_df["due_on"]:
        if isinstance(due_value, str) and due_value < ref_iso:
            overdue_orders_count += 1

    total_receivable_cents = _sum_int_col(all_orders_df["receivable_cents"])
    retained_df = all_orders_df[all_orders_df["retained_reconciliation_cents"] > 0]
    cancelled_retained_count = len(retained_df)
    cancelled_retained_cents = _sum_int_col(retained_df["retained_reconciliation_cents"])
    low_stock_materials_count = int((stock_df["below_minimum"] == 1).sum())

    return DashboardMetrics(
        start_date=clean_start,
        end_date=clean_end,
        reference_date=ref_iso,
        confirmed_orders_count=confirmed_orders_count,
        contracted_cents=contracted_cents,
        estimated_cost_base_cents=estimated_cost_base_cents,
        estimated_fees_cents=estimated_fees_cents,
        estimated_contribution_cents=estimated_contribution_cents,
        estimated_margin_pct=estimated_margin_pct,
        receipts_cents=receipts_cents,
        refunds_cents=refunds_cents,
        net_receipts_cents=net_receipts_cents,
        expenses_cents=expenses_cents,
        cash_flow_cents=cash_flow_cents,
        open_quotes_count=open_quotes_count,
        active_orders_count=active_orders_count,
        overdue_orders_count=overdue_orders_count,
        total_receivable_cents=total_receivable_cents,
        cancelled_retained_count=cancelled_retained_count,
        cancelled_retained_cents=cancelled_retained_cents,
        low_stock_materials_count=low_stock_materials_count,
    )
