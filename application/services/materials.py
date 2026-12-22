"""Serviço de aplicação para materiais, custo de referência e razão de estoque."""

from __future__ import annotations

from pathlib import Path

from domain.validation import (
    ALLOWED_UNITS,
    ValidationError,
    parse_iso_date,
    require_non_negative_int,
    require_positive_int,
    utc_now_iso,
    validate_qty_milli,
)
from infrastructure.db import connection_scope, transaction
from infrastructure.logging_config import log_operation
from infrastructure.repositories.finance import insert_expense
from infrastructure.repositories.materials import (
    MaterialBalanceRecord,
    MaterialRecord,
    StockMovementRecord,
    get_last_purchase_unit_cost_cents,
    get_material_balance_milli,
    get_material_by_id,
    insert_material,
    insert_stock_movement,
    list_materials_with_balance,
    list_stock_movements,
    set_material_active,
    update_material_reference_cost,
    update_material_row,
)
from infrastructure.repositories.orders import get_order_item_by_id

MOVEMENT_KINDS: tuple[str, ...] = ("entrada", "consumo", "perda", "ajuste")


def _clean_text(value: str, field_name: str, *, required: bool = True) -> str:
    cleaned = value.strip() if isinstance(value, str) else ""
    if required and not cleaned:
        raise ValidationError(f"{field_name} é obrigatório.")
    return cleaned


def create_material(
    db_path: Path,
    *,
    name: str,
    category: str = "outros",
    unit: str,
    min_qty_milli: int = 0,
    reference_unit_cost_cents: int | None = None,
) -> MaterialRecord:
    cleaned_name = _clean_text(name, "Nome do material")
    cleaned_category = _clean_text(category, "Categoria")
    if unit not in ALLOWED_UNITS:
        raise ValidationError(f"Unidade inválida: {unit!r}. Use uma de {ALLOWED_UNITS}.")
    valid_min_qty = validate_qty_milli(
        min_qty_milli,
        unit,
        allow_zero=True,
        allow_negative=False,
        field_name="estoque mínimo",
    )
    ref_cost = (
        require_non_negative_int(reference_unit_cost_cents, "custo de referência")
        if reference_unit_cost_cents is not None
        else None
    )
    now_iso = utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        material_id = insert_material(
            conn,
            name=cleaned_name,
            category=cleaned_category,
            unit=unit,
            min_qty_milli=valid_min_qty,
            reference_unit_cost_cents=ref_cost,
            created_at=now_iso,
        )
        record = get_material_by_id(conn, material_id)
    assert record is not None
    log_operation("material_created", material_id=record.id, unit=record.unit)
    return record


def update_material(
    db_path: Path,
    material_id: int,
    *,
    name: str,
    category: str,
    min_qty_milli: int,
    reference_unit_cost_cents: int | None = None,
) -> MaterialRecord:
    cleaned_name = _clean_text(name, "Nome do material")
    cleaned_category = _clean_text(category, "Categoria")
    ref_cost = (
        require_non_negative_int(reference_unit_cost_cents, "custo de referência")
        if reference_unit_cost_cents is not None
        else None
    )

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        existing = get_material_by_id(conn, material_id)
        if existing is None:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        valid_min_qty = validate_qty_milli(
            min_qty_milli,
            existing.unit,
            allow_zero=True,
            allow_negative=False,
            field_name="estoque mínimo",
        )
        update_material_row(
            conn,
            material_id,
            name=cleaned_name,
            category=cleaned_category,
            min_qty_milli=valid_min_qty,
            reference_unit_cost_cents=ref_cost,
        )
        record = get_material_by_id(conn, material_id)
    assert record is not None
    log_operation("material_updated", material_id=record.id)
    return record


def archive_material(db_path: Path, material_id: int) -> MaterialRecord:
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        updated = set_material_active(conn, material_id, active=False)
        if not updated:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        record = get_material_by_id(conn, material_id)
    assert record is not None
    log_operation("material_archived", material_id=record.id)
    return record


def reactivate_material(db_path: Path, material_id: int) -> MaterialRecord:
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        updated = set_material_active(conn, material_id, active=True)
        if not updated:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        record = get_material_by_id(conn, material_id)
    assert record is not None
    log_operation("material_reactivated", material_id=record.id)
    return record


def get_balance(db_path: Path, material_id: int) -> int:
    with connection_scope(db_path) as conn:
        if get_material_by_id(conn, material_id) is None:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        return get_material_balance_milli(conn, material_id)


def get_suggested_unit_cost_cents(db_path: Path, material_id: int) -> int | None:
    """Retorna custo de referência cadastrado ou da última entrada com custo."""
    with connection_scope(db_path) as conn:
        material = get_material_by_id(conn, material_id)
        if material is None:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        if material.reference_unit_cost_cents is not None:
            return material.reference_unit_cost_cents
        return get_last_purchase_unit_cost_cents(conn, material_id)


def register_movement(
    db_path: Path,
    *,
    material_id: int,
    kind: str,
    signed_qty_milli: int,
    order_item_id: int | None = None,
    unit_cost_cents: int | None = None,
    reason: str = "",
    occurred_at: str | None = None,
) -> tuple[int, int]:
    """Registra movimentação de estoque atomicamente, bloqueando saldo negativo."""
    if kind not in MOVEMENT_KINDS:
        raise ValidationError(f"Tipo de movimentação inválido: {kind!r}.")

    cleaned_reason = reason.strip() if isinstance(reason, str) else ""
    if kind == "ajuste" and not cleaned_reason:
        raise ValidationError("Justificativa obrigatória para ajuste de estoque.")

    valid_cost = (
        require_non_negative_int(unit_cost_cents, "custo unitário")
        if unit_cost_cents is not None
        else None
    )
    timestamp = occurred_at or utc_now_iso()

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        material = get_material_by_id(conn, material_id)
        if material is None:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        if not material.active:
            raise ValidationError("Material arquivado não aceita novas movimentações.")

        qty = validate_qty_milli(
            signed_qty_milli,
            material.unit,
            allow_zero=False,
            allow_negative=(kind != "entrada"),
            field_name="quantidade",
        )
        if kind == "entrada" and qty <= 0:
            raise ValidationError("Movimentação de entrada deve ter quantidade positiva.")
        if kind in ("consumo", "perda") and qty >= 0:
            raise ValidationError(f"Movimentação de {kind} deve ter quantidade negativa.")

        if order_item_id is not None and get_order_item_by_id(conn, order_item_id) is None:
            raise ValidationError(f"Item de pedido #{order_item_id} não encontrado.")

        current_balance = get_material_balance_milli(conn, material_id)
        new_balance = current_balance + qty
        if new_balance < 0:
            raise ValidationError(
                "Saldo insuficiente para esta saída: operação deixaria o estoque negativo."
            )

        movement_id = insert_stock_movement(
            conn,
            material_id=material_id,
            order_item_id=order_item_id,
            kind=kind,
            signed_qty_milli=qty,
            unit_cost_cents=valid_cost,
            reason=cleaned_reason,
            occurred_at=timestamp,
        )

    log_operation(
        "stock_movement_recorded",
        movement_id=movement_id,
        material_id=material_id,
        kind=kind,
        order_item_id=order_item_id,
    )
    return movement_id, new_balance


def register_purchase_entry(
    db_path: Path,
    *,
    material_id: int,
    qty_milli: int,
    unit_cost_cents: int | None = None,
    reason: str = "",
    occurred_at: str | None = None,
    update_reference_cost: bool = False,
    record_expense: bool = False,
    expense_amount_cents: int | None = None,
    expense_paid_on: str | None = None,
    expense_category: str = "Compra de material",
    expense_description: str | None = None,
    expense_notes: str = "",
) -> tuple[int, int, int | None]:
    """Registra entrada de compra e, opcionalmente, custo de referência e despesa de caixa."""
    cleaned_reason = reason.strip() if isinstance(reason, str) else ""
    valid_cost = (
        require_non_negative_int(unit_cost_cents, "custo de referência da compra")
        if unit_cost_cents is not None
        else None
    )
    if update_reference_cost and valid_cost is None:
        raise ValidationError(
            "Informe o custo de referência da compra para atualizar o cadastro do material."
        )

    expense_cents: int | None = None
    cleaned_exp_cat = ""
    cleaned_exp_desc = ""
    cleaned_exp_notes = expense_notes.strip() if isinstance(expense_notes, str) else ""
    if record_expense:
        expense_cents = require_positive_int(expense_amount_cents, "valor da despesa")
        if not expense_paid_on:
            raise ValidationError("Informe a data de pagamento da despesa.")
        parse_iso_date(expense_paid_on, "data de pagamento da despesa")
        cleaned_exp_cat = _clean_text(expense_category, "Categoria da despesa")
        cleaned_exp_desc = (
            expense_description.strip() if isinstance(expense_description, str) else ""
        )

    timestamp = occurred_at or utc_now_iso()
    expense_id: int | None = None

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        material = get_material_by_id(conn, material_id)
        if material is None:
            raise ValidationError(f"Material #{material_id} não encontrado.")
        if not material.active:
            raise ValidationError("Material arquivado não aceita novas compras.")

        qty = validate_qty_milli(
            qty_milli,
            material.unit,
            allow_zero=False,
            allow_negative=False,
            field_name="quantidade comprada",
        )

        current_balance = get_material_balance_milli(conn, material_id)
        new_balance = current_balance + qty

        movement_id = insert_stock_movement(
            conn,
            material_id=material_id,
            order_item_id=None,
            kind="entrada",
            signed_qty_milli=qty,
            unit_cost_cents=valid_cost,
            reason=cleaned_reason or "Entrada por compra",
            occurred_at=timestamp,
        )

        if update_reference_cost and valid_cost is not None:
            update_material_reference_cost(conn, material_id, valid_cost)

        if record_expense and expense_cents is not None and expense_paid_on is not None:
            final_desc = cleaned_exp_desc or f"Compra: {material.name}"
            expense_id = insert_expense(
                conn,
                order_id=None,
                category=cleaned_exp_cat,
                description=final_desc,
                amount_cents=expense_cents,
                paid_on=expense_paid_on,
                notes=cleaned_exp_notes,
                created_at=utc_now_iso(),
            )

    log_operation(
        "purchase_entry_recorded",
        movement_id=movement_id,
        material_id=material_id,
        expense_id=expense_id,
        updated_ref_cost=update_reference_cost,
    )
    return movement_id, new_balance, expense_id


def list_materials_with_balances(
    db_path: Path,
    *,
    include_archived: bool = False,
    category: str | None = None,
    search: str = "",
) -> list[MaterialBalanceRecord]:
    with connection_scope(db_path) as conn:
        return list_materials_with_balance(
            conn,
            include_archived=include_archived,
            category=category,
            search=search,
        )


def list_movements(
    db_path: Path,
    *,
    material_id: int | None = None,
    order_item_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
) -> list[StockMovementRecord]:
    with connection_scope(db_path) as conn:
        return list_stock_movements(
            conn,
            material_id=material_id,
            order_item_id=order_item_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
