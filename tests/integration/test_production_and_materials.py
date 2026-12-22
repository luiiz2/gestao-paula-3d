"""Testes de integração de etapas de produção e movimentações atômicas de materiais."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from application.services.customers import create_customer
from application.services.finance import list_expenses
from application.services.materials import (
    create_material,
    get_balance,
    get_suggested_unit_cost_cents,
    list_materials_with_balances,
    list_movements,
    register_movement,
    register_purchase_entry,
    update_material,
)
from application.services.orders import (
    OrderItemInput,
    change_stage,
    confirm_order,
    create_order,
    get_order_detail,
    list_overdue,
)
from domain.pricing import CostInputs
from domain.validation import ValidationError
from infrastructure.db import migrate


def test_production_stage_history_and_overdue_listing(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    customer = create_customer(db_path, name="Cliente Produção")

    o_late = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-01",
        due_on="2026-12-10",
        items=[OrderItemInput("Peça A", 1, 4_000, CostInputs())],
    )
    o_quote_late = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-01",
        due_on="2026-12-05",
        items=[OrderItemInput("Orçamento antigo", 1, 3_000, CostInputs())],
    )
    confirm_order(db_path, o_late.order.id, confirmed_on="2026-12-02")

    # Pulo sem justificativa falha e não grava evento
    with pytest.raises(ValidationError, match="Justificativa"):
        change_stage(db_path, o_late.order.id, to_stage="impressao")
    assert len(get_order_detail(db_path, o_late.order.id).stage_events) == 2

    # Pulo com justificativa grava histórico atomicamente
    change_stage(db_path, o_late.order.id, to_stage="impressao", reason="Sem modelagem")
    change_stage(db_path, o_late.order.id, to_stage="pronto", reason="Sem pintura/embalagem")
    assert len(get_order_detail(db_path, o_late.order.id).stage_events) == 4

    # Pronto atrasado entra na lista; orçamento vencido não entra
    overdue = list_overdue(db_path, reference_date=date(2026, 12, 21))
    assert [row.id for row in overdue] == [o_late.order.id]
    assert o_quote_late.order.id not in [row.id for row in overdue]

    # Entregar remove dos atrasados
    change_stage(db_path, o_late.order.id, to_stage="entregue")
    assert list_overdue(db_path, reference_date=date(2026, 12, 21)) == []


def test_stock_ledger_blocks_negative_balance_and_links_purchase_expense(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)

    customer = create_customer(db_path, name="Cliente Estoque")
    order = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-10",
        items=[OrderItemInput("Peça", 1, 10_000, CostInputs())],
    )
    confirm_order(db_path, order.order.id, confirmed_on="2026-12-10")
    item_id = order.items[0].id

    pla = create_material(
        db_path,
        name="PLA Azul",
        category="Filamento",
        unit="g",
        min_qty_milli=100_000,
        reference_unit_cost_cents=None,
    )

    # Compra de 1.000 g com despesa vinculada na mesma transação
    mov_id, new_balance, exp_id = register_purchase_entry(
        db_path,
        material_id=pla.id,
        qty_milli=1_000_000,
        unit_cost_cents=10_000,
        update_reference_cost=True,
        record_expense=True,
        expense_amount_cents=10_000,
        expense_paid_on="2026-12-10",
    )
    assert mov_id > 0
    assert new_balance == 1_000_000
    assert exp_id is not None
    assert len(list_expenses(db_path)) == 1
    assert get_suggested_unit_cost_cents(db_path, pla.id) == 10_000

    # Consumo de 80 g -> saldo 920 g, e NÃO gera nova despesa
    _, after_consume = register_movement(
        db_path,
        material_id=pla.id,
        kind="consumo",
        signed_qty_milli=-80_000,
        order_item_id=item_id,
        reason="Impressão da peça",
    )
    assert after_consume == 920_000
    assert len(list_expenses(db_path)) == 1

    # Saída superior a 920 g é rejeitada sem efeito
    with pytest.raises(ValidationError, match="Saldo insuficiente"):
        register_movement(
            db_path,
            material_id=pla.id,
            kind="consumo",
            signed_qty_milli=-921_000,
            reason="Tentativa inválida",
        )
    assert get_balance(db_path, pla.id) == 920_000

    # Ajuste exige justificativa
    with pytest.raises(ValidationError, match="Justificativa"):
        register_movement(db_path, material_id=pla.id, kind="ajuste", signed_qty_milli=-5_000)

    # Unidade indivisível ('un') bloqueia frações
    box = create_material(
        db_path,
        name="Caixa",
        category="Embalagem",
        unit="un",
        min_qty_milli=2000,
    )
    with pytest.raises(ValidationError, match="indivisível"):
        register_purchase_entry(db_path, material_id=box.id, qty_milli=1500)

    # Atualiza custo de referência e confere alerta de estoque mínimo
    update_material(
        db_path,
        pla.id,
        name="PLA Azul Premium",
        category="Filamento",
        min_qty_milli=950_000,
        reference_unit_cost_cents=12_000,
    )
    materials = list_materials_with_balances(db_path)
    pla_row = next(m for m in materials if m.id == pla.id)
    assert pla_row.below_minimum is True
    assert len(list_movements(db_path, material_id=pla.id)) == 2


def test_purchase_entry_rolls_back_stock_if_expense_invalid(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    pla = create_material(db_path, name="PLA Verde", unit="g", min_qty_milli=0)

    with pytest.raises(ValidationError):
        register_purchase_entry(
            db_path,
            material_id=pla.id,
            qty_milli=1_000_000,
            unit_cost_cents=10_000,
            record_expense=True,
            expense_amount_cents=0,  # inválido
            expense_paid_on="2026-12-10",
        )
    assert get_balance(db_path, pla.id) == 0
    assert list_expenses(db_path) == []
