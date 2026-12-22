"""Testes de integração de clientes, pedidos, orçamentos e fotografia imutável."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from application.services.customers import (
    archive_customer,
    create_customer,
    list_customers,
    reactivate_customer,
    update_customer,
)
from application.services.orders import (
    OrderItemInput,
    cancel_order,
    confirm_order,
    create_order,
    get_order_detail,
    list_orders,
    update_order_notes_and_due,
    update_quote_order,
)
from domain.pricing import CostInputs
from domain.validation import ValidationError
from infrastructure.db import migrate


def test_customer_crud_search_and_archive_preserves_history(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)

    customer = create_customer(db_path, name="  Ana Paula  ", phone=" 11912345678 ", notes=" VIP ")
    assert customer.name == "Ana Paula"
    assert customer.phone == "11912345678"
    assert customer.active is True

    updated = update_customer(db_path, customer.id, name="Ana P.", phone="", notes="Recorrente")
    assert updated.name == "Ana P."
    assert updated.phone is None

    order = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-20",
        items=[OrderItemInput("Vaso", 1, 5_000, CostInputs())],
    )

    archived = archive_customer(db_path, customer.id)
    assert archived.active is False
    assert list_customers(db_path, include_archived=False) == []
    assert len(list_customers(db_path, include_archived=True)) == 1
    assert list_customers(db_path, query="Ana", include_archived=True)[0].id == customer.id

    # Cliente arquivado não recebe novo orçamento, mas histórico permanece intacto
    with pytest.raises(ValidationError, match="arquivado"):
        create_order(
            db_path,
            customer_id=customer.id,
            ordered_on="2026-12-21",
            items=[OrderItemInput("Outro", 1, 1_000, CostInputs())],
        )
    assert get_order_detail(db_path, order.order.id).customer.name == "Ana P."

    reactivated = reactivate_customer(db_path, customer.id)
    assert reactivated.active is True


def test_order_quote_update_confirm_freeze_and_snapshot(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    customer = create_customer(db_path, name="Bruno")

    ref_inputs = CostInputs(
        filament_grams=Decimal("80"),
        filament_price_per_kg_cents=10_000,
        other_materials_cents=500,
        printer_power_watts=Decimal("120"),
        print_hours=Decimal("4"),
        energy_tariff_per_kwh_cents=100,
        modeling_hours=Decimal("1"),
        labor_rate_per_hour_cents=3_000,
    )
    created = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-01",
        due_on="2026-12-10",
        items=[
            OrderItemInput("Luminária", 1, 10_000, ref_inputs, variable_rate_bps=1_000),
        ],
    )
    assert created.order.current_stage == "orcamento"
    assert created.order.confirmed_on is None
    assert created.receivable_cents == 0
    assert created.estimated_contribution_cents == 4_652
    assert created.estimated_margin_pct == Decimal("46.52")

    # Ainda em orçamento: pode atualizar explicitamente incluindo lote fechado (3 por R$ 50)
    updated = update_quote_order(
        db_path,
        created.order.id,
        ordered_on="2026-12-02",
        due_on="2026-12-12",
        notes="Revisado",
        items=[
            OrderItemInput("Luminária", 1, 10_000, ref_inputs, variable_rate_bps=1_000),
            OrderItemInput("Kit 3 peças", 3, 5_000, CostInputs(), variable_rate_bps=0),
        ],
    )
    assert updated.order_total_cents == 15_000
    assert len(updated.items) == 2

    # Confirmar com sinal na mesma transação
    confirmed = confirm_order(
        db_path,
        created.order.id,
        confirmed_on="2026-12-03",
        initial_payment_cents=4_000,
        initial_payment_method="Pix",
    )
    assert confirmed.order.current_stage == "confirmado"
    assert confirmed.order.confirmed_on == "2026-12-03"
    assert confirmed.net_received_cents == 4_000
    assert confirmed.receivable_cents == 11_000
    assert len(confirmed.stage_events) == 2

    # Snapshot preservado
    snap = json.loads(confirmed.items[0].quote_snapshot_json)
    assert snap["breakdown"]["cost_base_cents"] == 4_348
    assert snap["quote"]["estimated_fee_cents"] == 1_000

    # Após confirmação, orçamento está congelado
    with pytest.raises(ValidationError, match="não confirmados"):
        update_quote_order(
            db_path,
            created.order.id,
            ordered_on="2026-12-02",
            items=[OrderItemInput("Novo", 1, 1_000, CostInputs())],
        )

    # Metadados (prazo/notas) continuam editáveis sem tocar itens
    meta = update_order_notes_and_due(
        db_path,
        created.order.id,
        due_on="2026-12-15",
        notes="Atualizado",
    )
    assert meta.order.due_on == "2026-12-15"
    assert meta.order_total_cents == 15_000

    # Listagem usa CTEs separadas (sem dupla contagem com múltiplos itens)
    summaries = list_orders(db_path)
    assert len(summaries) == 1
    assert summaries[0].item_count == 2
    assert summaries[0].order_total_cents == 15_000
    assert summaries[0].net_received_cents == 4_000

    # Cancelamento preserva histórico e move recebido para conciliação separada
    cancelled = cancel_order(db_path, created.order.id, reason="Desistência")
    assert cancelled.order.current_stage == "cancelado"
    assert cancelled.receivable_cents == 0
    assert cancelled.retained_reconciliation_cents == 4_000
    assert cancelled.order.confirmed_on == "2026-12-03"


def test_confirm_order_rejects_signal_above_total_atomically(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    customer = create_customer(db_path, name="Carla")
    order = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-21",
        items=[OrderItemInput("Peça", 1, 5_000, CostInputs())],
    )

    with pytest.raises(ValidationError, match="exceder"):
        confirm_order(
            db_path,
            order.order.id,
            confirmed_on="2026-12-21",
            initial_payment_cents=6_000,
            initial_payment_method="Pix",
        )

    after = get_order_detail(db_path, order.order.id)
    assert after.order.current_stage == "orcamento"
    assert after.net_received_cents == 0
