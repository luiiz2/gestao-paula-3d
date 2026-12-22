"""Serviço de aplicação para pagamentos, estornos e despesas."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from domain.production import can_record_receipt, can_record_refund
from domain.validation import ValidationError, parse_iso_date, require_positive_int, utc_now_iso
from infrastructure.db import connection_scope, transaction
from infrastructure.logging_config import log_operation
from infrastructure.repositories.finance import (
    ExpenseRecord,
    PaymentRecord,
    get_order_payment_totals,
    get_order_total_cents,
    insert_expense,
    insert_payment,
    list_expenses_rows,
    list_payments_rows,
)
from infrastructure.repositories.orders import get_order_by_id


@dataclass(frozen=True)
class OrderFinancialSummary:
    """Resumo financeiro reconciliado de um pedido."""

    order_id: int
    current_stage: str
    order_total_cents: int
    receipts_cents: int
    refunds_cents: int
    net_received_cents: int
    receivable_cents: int
    retained_reconciliation_cents: int


def _clean_required(value: str, field_name: str) -> str:
    cleaned = value.strip() if isinstance(value, str) else ""
    if not cleaned:
        raise ValidationError(f"{field_name} é obrigatório.")
    return cleaned


def record_payment(
    db_path: Path,
    *,
    order_id: int,
    amount_cents: int,
    method: str,
    occurred_on: str,
    notes: str = "",
) -> int:
    """Registra recebimento em pedido confirmado ou posterior sem exceder o valor acordado."""
    amount = require_positive_int(amount_cents, "valor do recebimento")
    cleaned_method = _clean_required(method, "Método de pagamento")
    parse_iso_date(occurred_on, "data do recebimento")
    cleaned_notes = notes.strip() if isinstance(notes, str) else ""
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        order = get_order_by_id(conn, order_id)
        if order is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        if not can_record_receipt(order.current_stage):
            if order.current_stage == "orcamento":
                raise ValidationError(
                    "Orçamento não aceita recebimento antes de ser confirmado."
                )
            raise ValidationError("Pedido cancelado não aceita novos recebimentos.")

        order_total = get_order_total_cents(conn, order_id)
        totals = get_order_payment_totals(conn, order_id)
        if totals.net_received_cents + amount > order_total:
            raise ValidationError(
                "Recebimento excede o saldo a receber do pedido (valor acordado)."
            )

        payment_id = insert_payment(
            conn,
            order_id=order_id,
            kind="receipt",
            amount_cents=amount,
            method=cleaned_method,
            occurred_on=occurred_on,
            notes=cleaned_notes,
            created_at=now_iso,
        )

    log_operation("payment_recorded", payment_id=payment_id, order_id=order_id, kind="receipt")
    return payment_id


def record_refund(
    db_path: Path,
    *,
    order_id: int,
    amount_cents: int,
    method: str,
    occurred_on: str,
    notes: str = "",
) -> int:
    """Registra estorno (inclusive pós-cancelamento) sem exceder o valor líquido recebido."""
    amount = require_positive_int(amount_cents, "valor do estorno")
    cleaned_method = _clean_required(method, "Método de pagamento")
    parse_iso_date(occurred_on, "data do estorno")
    cleaned_notes = notes.strip() if isinstance(notes, str) else ""
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        order = get_order_by_id(conn, order_id)
        if order is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        if not can_record_refund(order.current_stage):
            raise ValidationError("Orçamentos não confirmados não possuem recebimentos a estornar.")

        totals = get_order_payment_totals(conn, order_id)
        if amount > totals.net_received_cents:
            raise ValidationError(
                "Estorno não pode ser superior ao total líquido recebido no pedido."
            )

        payment_id = insert_payment(
            conn,
            order_id=order_id,
            kind="refund",
            amount_cents=amount,
            method=cleaned_method,
            occurred_on=occurred_on,
            notes=cleaned_notes,
            created_at=now_iso,
        )

    log_operation("refund_recorded", payment_id=payment_id, order_id=order_id, kind="refund")
    return payment_id


def add_expense(
    db_path: Path,
    *,
    category: str,
    description: str,
    amount_cents: int,
    paid_on: str,
    order_id: int | None = None,
    notes: str = "",
) -> int:
    """Registra despesa paga de caixa, opcionalmente vinculada a um pedido."""
    cleaned_category = _clean_required(category, "Categoria")
    cleaned_description = _clean_required(description, "Descrição da despesa")
    amount = require_positive_int(amount_cents, "valor da despesa")
    parse_iso_date(paid_on, "data de pagamento")
    cleaned_notes = notes.strip() if isinstance(notes, str) else ""
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        if order_id is not None and get_order_by_id(conn, order_id) is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        expense_id = insert_expense(
            conn,
            order_id=order_id,
            category=cleaned_category,
            description=cleaned_description,
            amount_cents=amount,
            paid_on=paid_on,
            notes=cleaned_notes,
            created_at=now_iso,
        )

    log_operation("expense_added", expense_id=expense_id, order_id=order_id)
    return expense_id


def get_order_financial_summary(db_path: Path, order_id: int) -> OrderFinancialSummary:
    with connection_scope(db_path) as conn:
        order = get_order_by_id(conn, order_id)
        if order is None:
            raise ValidationError(f"Pedido #{order_id} não encontrado.")
        order_total = get_order_total_cents(conn, order_id)
        totals = get_order_payment_totals(conn, order_id)

    if order.current_stage == "cancelado":
        receivable = 0
        retained = max(0, totals.net_received_cents)
    elif order.current_stage == "orcamento":
        receivable = 0
        retained = 0
    else:
        receivable = max(0, order_total - totals.net_received_cents)
        retained = 0

    return OrderFinancialSummary(
        order_id=order.id,
        current_stage=order.current_stage,
        order_total_cents=order_total,
        receipts_cents=totals.receipts_cents,
        refunds_cents=totals.refunds_cents,
        net_received_cents=totals.net_received_cents,
        receivable_cents=receivable,
        retained_reconciliation_cents=retained,
    )


def list_payments(
    db_path: Path,
    *,
    order_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[PaymentRecord]:
    if start_date is not None:
        parse_iso_date(start_date, "data inicial")
    if end_date is not None:
        parse_iso_date(end_date, "data final")
    with connection_scope(db_path) as conn:
        return list_payments_rows(
            conn,
            order_id=order_id,
            start_date=start_date,
            end_date=end_date,
        )


def list_expenses(
    db_path: Path,
    *,
    order_id: int | None = None,
    category: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[ExpenseRecord]:
    if start_date is not None:
        parse_iso_date(start_date, "data inicial")
    if end_date is not None:
        parse_iso_date(end_date, "data final")
    with connection_scope(db_path) as conn:
        return list_expenses_rows(
            conn,
            order_id=order_id,
            category=category,
            start_date=start_date,
            end_date=end_date,
        )
