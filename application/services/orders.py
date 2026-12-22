"""Serviço de aplicação para pedidos, orçamentos, produção e cancelamento."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from domain.pricing import CostInputs, build_quote_snapshot_json, evaluate_quote
from domain.production import ACTIVE_PRODUCTION_STAGES, validate_stage_transition
from domain.validation import ValidationError, parse_iso_date, require_non_negative_int, utc_now_iso
from infrastructure.db import connection_scope, transaction
from infrastructure.logging_config import log_operation
from infrastructure.repositories.customers import CustomerRecord, get_customer_by_id
from infrastructure.repositories.finance import get_order_payment_totals, insert_payment
from infrastructure.repositories.orders import (
    OrderItemRecord,
    OrderRecord,
    OrderSummaryRecord,
    StageEventRecord,
    delete_order_items,
    get_order_by_id,
    insert_order,
    insert_order_item,
    insert_stage_event,
    list_order_items,
    list_orders_summary,
    list_stage_events,
    order_has_stock_movements,
    update_order_metadata,
    update_order_quote_header,
    update_order_stage,
)

_HUNDRED = Decimal("100")
_PCT_QUANT = Decimal("0.01")


@dataclass(frozen=True)
class OrderItemInput:
    """Entrada para criação ou atualização de um item de orçamento."""

    description: str
    quantity: int
    line_total_cents: int
    cost_inputs: CostInputs
    variable_rate_bps: int = 0


@dataclass(frozen=True)
class OrderDetail:
    """Detalhe completo de pedido com totais financeiros e margem estimada."""

    order: OrderRecord
    customer: CustomerRecord
    items: list[OrderItemRecord]
    stage_events: list[StageEventRecord]
    order_total_cents: int
    cost_base_total_cents: int
    estimated_fee_total_cents: int
    estimated_contribution_cents: int
    estimated_margin_pct: Decimal | None
    receipts_cents: int
    refunds_cents: int
    net_received_cents: int
    receivable_cents: int
    retained_reconciliation_cents: int


@dataclass(frozen=True)
class OrderItemChoice:
    """Opção simplificada de item de pedido para vincular consumos de estoque."""

    item_id: int
    order_id: int
    customer_name: str
    current_stage: str
    description: str
    quantity: int


def _prepare_items(
    items: Sequence[OrderItemInput],
) -> list[tuple[str, int, int, str, int, int, int]]:
    if not items:
        raise ValidationError("O pedido precisa ter pelo menos um item.")

    prepared: list[tuple[str, int, int, str, int, int, int]] = []
    for item in items:
        description = item.description.strip() if isinstance(item.description, str) else ""
        if not description:
            raise ValidationError("A descrição de cada item é obrigatória.")
        evaluation = evaluate_quote(
            item.cost_inputs,
            quantity=item.quantity,
            line_total_cents=item.line_total_cents,
            variable_rate_bps=item.variable_rate_bps,
        )
        snapshot_json = build_quote_snapshot_json(evaluation, item.cost_inputs)
        prepared.append(
            (
                description,
                evaluation.quantity,
                evaluation.line_total_cents,
                snapshot_json,
                evaluation.breakdown.cost_base_cents,
                evaluation.variable_rate_bps,
                evaluation.estimated_fee_cents,
            )
        )
    return prepared


def _validate_optional_iso(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parse_iso_date(cleaned, field_name)
    return cleaned


def _build_order_detail(conn: sqlite3.Connection, order_id: int) -> OrderDetail:
    order = get_order_by_id(conn, order_id)
    if order is None:
        raise ValidationError(f"Pedido #{order_id} não encontrado.")
    customer = get_customer_by_id(conn, order.customer_id)
    assert customer is not None

    items = list_order_items(conn, order_id)
    stage_events = list_stage_events(conn, order_id)
    pay_totals = get_order_payment_totals(conn, order_id)

    order_total_cents = sum(item.line_total_cents for item in items)
    cost_base_total_cents = sum(item.cost_base_cents for item in items)
    estimated_fee_total_cents = sum(item.estimated_fee_cents for item in items)
    estimated_contribution_cents = (
        order_total_cents - cost_base_total_cents - estimated_fee_total_cents
    )

    estimated_margin_pct: Decimal | None = None
    if order_total_cents > 0:
        margin_raw = (Decimal(estimated_contribution_cents) * _HUNDRED) / Decimal(
            order_total_cents
        )
        estimated_margin_pct = margin_raw.quantize(_PCT_QUANT, rounding=ROUND_HALF_UP)

    if order.current_stage == "cancelado":
        receivable_cents = 0
        retained_reconciliation_cents = max(0, pay_totals.net_received_cents)
    elif order.current_stage == "orcamento":
        receivable_cents = 0
        retained_reconciliation_cents = 0
    else:
        receivable_cents = max(0, order_total_cents - pay_totals.net_received_cents)
        retained_reconciliation_cents = 0

    return OrderDetail(
        order=order,
        customer=customer,
        items=items,
        stage_events=stage_events,
        order_total_cents=order_total_cents,
        cost_base_total_cents=cost_base_total_cents,
        estimated_fee_total_cents=estimated_fee_total_cents,
        estimated_contribution_cents=estimated_contribution_cents,
        estimated_margin_pct=estimated_margin_pct,
        receipts_cents=pay_totals.receipts_cents,
        refunds_cents=pay_totals.refunds_cents,
        net_received_cents=pay_totals.net_received_cents,
        receivable_cents=receivable_cents,
        retained_reconciliation_cents=retained_reconciliation_cents,
    )


def create_order(
    db_path: Path,
    *,
    customer_id: int,
    ordered_on: str,
    due_on: str | None = None,
    notes: str = "",
    items: Sequence[OrderItemInput],
) -> OrderDetail:
    """Cria novo pedido em estágio 'orcamento' com itens e fotografia de custos."""
    parse_iso_date(ordered_on, "data do orçamento")
    clean_due_on = _validate_optional_iso(due_on, "prazo")
    clean_notes = notes.strip() if isinstance(notes, str) else ""
    prepared_items = _prepare_items(items)
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        customer = get_customer_by_id(conn, customer_id)
        if customer is None:
            raise ValidationError(f"Cliente #{customer_id} não encontrado.")
        if not customer.active:
            raise ValidationError("Cliente arquivado não pode receber novos orçamentos.")

        order_id = insert_order(
            conn,
            customer_id=customer_id,
            current_stage="orcamento",
            ordered_on=ordered_on,
            confirmed_on=None,
            due_on=clean_due_on,
            notes=clean_notes,
            created_at=now_iso,
            updated_at=now_iso,
        )
        for desc, qty, line_total, snapshot, cost_base, var_bps, est_fee in prepared_items:
            insert_order_item(
                conn,
                order_id=order_id,
                description=desc,
                quantity=qty,
                line_total_cents=line_total,
                quote_snapshot_json=snapshot,
                cost_base_cents=cost_base,
                variable_rate_bps=var_bps,
                estimated_fee_cents=est_fee,
            )
        insert_stage_event(
            conn,
            order_id=order_id,
            from_stage=None,
            to_stage="orcamento",
            reason="Orçamento criado",
            changed_at=now_iso,
        )
        detail = _build_order_detail(conn, order_id)

    log_operation("order_created", order_id=detail.order.id, item_count=len(detail.items))
    return detail


def update_quote_order(
    db_path: Path,
    order_id: int,
    *,
    ordered_on: str,
    due_on: str | None = None,
    notes: str = "",
    items: Sequence[OrderItemInput],
) -> OrderDetail:
    """Atualiza explicitamente os itens e custos de um orçamento ainda não confirmado."""
    parse_iso_date(ordered_on, "data do orçamento")
    clean_due_on = _validate_optional_iso(due_on, "prazo")
    clean_notes = notes.strip() if isinstance(notes, str) else ""
    prepared_items = _prepare_items(items)
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        order = get_order_by_id(conn, order_id)
        if order is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        if order.current_stage != "orcamento":
            raise ValidationError(
                "Apenas orçamentos ainda não confirmados podem ter itens e custos alterados."
            )
        if order_has_stock_movements(conn, order_id):
            raise ValidationError(
                "Não é possível substituir itens de orçamento que já possuem consumo de estoque."
            )

        update_order_quote_header(
            conn,
            order_id,
            ordered_on=ordered_on,
            due_on=clean_due_on,
            notes=clean_notes,
            updated_at=now_iso,
        )
        delete_order_items(conn, order_id)
        for desc, qty, line_total, snapshot, cost_base, var_bps, est_fee in prepared_items:
            insert_order_item(
                conn,
                order_id=order_id,
                description=desc,
                quantity=qty,
                line_total_cents=line_total,
                quote_snapshot_json=snapshot,
                cost_base_cents=cost_base,
                variable_rate_bps=var_bps,
                estimated_fee_cents=est_fee,
            )
        detail = _build_order_detail(conn, order_id)

    log_operation("quote_updated", order_id=order_id, item_count=len(detail.items))
    return detail


def confirm_order(
    db_path: Path,
    order_id: int,
    *,
    confirmed_on: str,
    reason: str = "",
    initial_payment_cents: int | None = None,
    initial_payment_method: str | None = None,
    initial_payment_notes: str = "",
) -> OrderDetail:
    """Confirma um orçamento, congelando itens/custos e registrando eventual sinal."""
    parse_iso_date(confirmed_on, "data de confirmação")
    signal_cents = 0
    if initial_payment_cents is not None:
        signal_cents = require_non_negative_int(initial_payment_cents, "sinal")
    clean_method = initial_payment_method.strip() if isinstance(initial_payment_method, str) else ""
    clean_pay_notes = (
        initial_payment_notes.strip() if isinstance(initial_payment_notes, str) else ""
    )
    if signal_cents > 0 and not clean_method:
        raise ValidationError("Informe o método de pagamento para registrar o sinal.")

    now_iso = utc_now_iso()
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        order = get_order_by_id(conn, order_id)
        if order is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        transition = validate_stage_transition(order.current_stage, "confirmado", reason)

        items = list_order_items(conn, order_id)
        order_total_cents = sum(item.line_total_cents for item in items)
        if signal_cents > order_total_cents:
            raise ValidationError("O sinal não pode exceder o valor total acordado do pedido.")

        update_order_stage(
            conn,
            order_id,
            to_stage=transition.to_stage,
            confirmed_on=confirmed_on,
            updated_at=now_iso,
        )
        insert_stage_event(
            conn,
            order_id=order_id,
            from_stage=transition.from_stage,
            to_stage=transition.to_stage,
            reason=transition.reason or "Pedido confirmado",
            changed_at=now_iso,
        )
        if signal_cents > 0:
            insert_payment(
                conn,
                order_id=order_id,
                kind="receipt",
                amount_cents=signal_cents,
                method=clean_method,
                occurred_on=confirmed_on,
                notes=clean_pay_notes or "Sinal na confirmação",
                created_at=now_iso,
            )
        detail = _build_order_detail(conn, order_id)

    log_operation(
        "order_confirmed",
        order_id=order_id,
        has_signal=signal_cents > 0,
    )
    return detail


def change_stage(
    db_path: Path,
    order_id: int,
    *,
    to_stage: str,
    reason: str = "",
    confirmed_on: str | None = None,
) -> OrderDetail:
    """Altera a etapa do pedido e grava o histórico em operação atômica."""
    with connection_scope(db_path) as conn:
        current = get_order_by_id(conn, order_id)
    if current is None:
        raise ValidationError(f"Pedido #{order_id} não encontrado.")

    if current.current_stage == "orcamento" and to_stage == "confirmado":
        return confirm_order(
            db_path,
            order_id,
            confirmed_on=confirmed_on or date.today().isoformat(),
            reason=reason,
        )

    now_iso = utc_now_iso()
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        order = get_order_by_id(conn, order_id)
        if order is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        transition = validate_stage_transition(order.current_stage, to_stage, reason)
        update_order_stage(
            conn,
            order_id,
            to_stage=transition.to_stage,
            confirmed_on=order.confirmed_on,
            updated_at=now_iso,
        )
        insert_stage_event(
            conn,
            order_id=order_id,
            from_stage=transition.from_stage,
            to_stage=transition.to_stage,
            reason=transition.reason,
            changed_at=now_iso,
        )
        detail = _build_order_detail(conn, order_id)

    log_operation(
        "order_stage_changed",
        order_id=order_id,
        from_stage=transition.from_stage,
        to_stage=transition.to_stage,
        kind=transition.kind,
    )
    return detail


def cancel_order(db_path: Path, order_id: int, *, reason: str = "") -> OrderDetail:
    """Cancela pedido sem apagar histórico, pagamentos ou consumos de estoque."""
    return change_stage(db_path, order_id, to_stage="cancelado", reason=reason)


def update_order_notes_and_due(
    db_path: Path,
    order_id: int,
    *,
    due_on: str | None = None,
    notes: str = "",
) -> OrderDetail:
    """Atualiza prazo e observações sem alterar itens, preço ou fotografia congelada."""
    clean_due_on = _validate_optional_iso(due_on, "prazo")
    clean_notes = notes.strip() if isinstance(notes, str) else ""
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        updated = update_order_metadata(
            conn,
            order_id,
            due_on=clean_due_on,
            notes=clean_notes,
            updated_at=now_iso,
        )
        if not updated:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        detail = _build_order_detail(conn, order_id)

    log_operation("order_metadata_updated", order_id=order_id)
    return detail


def get_order_detail(db_path: Path, order_id: int) -> OrderDetail:
    with connection_scope(db_path) as conn:
        return _build_order_detail(conn, order_id)


def list_orders(
    db_path: Path,
    *,
    customer_id: int | None = None,
    stages: Sequence[str] | None = None,
    search: str = "",
    due_before: str | None = None,
    order_by_due: bool = False,
) -> list[OrderSummaryRecord]:
    with connection_scope(db_path) as conn:
        return list_orders_summary(
            conn,
            customer_id=customer_id,
            stages=stages,
            search=search,
            due_before=due_before,
            order_by_due=order_by_due,
        )


def list_overdue(
    db_path: Path,
    *,
    reference_date: date | None = None,
) -> list[OrderSummaryRecord]:
    ref = reference_date or date.today()
    return list_orders(
        db_path,
        stages=sorted(ACTIVE_PRODUCTION_STAGES),
        due_before=ref.isoformat(),
        order_by_due=True,
    )


def list_order_items_for_consumption(db_path: Path) -> list[OrderItemChoice]:
    """Lista itens de pedidos confirmados ou entregues para vincular consumos de estoque."""
    with connection_scope(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                oi.id AS item_id,
                o.id AS order_id,
                c.name AS customer_name,
                o.current_stage,
                oi.description,
                oi.quantity
            FROM order_items oi
            INNER JOIN orders o ON o.id = oi.order_id
            INNER JOIN customers c ON c.id = o.customer_id
            WHERE o.current_stage NOT IN ('orcamento', 'cancelado')
            ORDER BY o.id DESC, oi.id ASC;
            """
        ).fetchall()
    return [
        OrderItemChoice(
            item_id=int(row["item_id"]),
            order_id=int(row["order_id"]),
            customer_name=str(row["customer_name"]),
            current_stage=str(row["current_stage"]),
            description=str(row["description"]),
            quantity=int(row["quantity"]),
        )
        for row in rows
    ]
