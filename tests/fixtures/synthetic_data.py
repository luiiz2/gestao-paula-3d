"""Massa de dados sintéticos determinística para testes, demonstração e piloto simulado."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from application.services.admin import (
    PricingDefaults,
    save_pricing_defaults,
)
from application.services.customers import archive_customer, create_customer
from application.services.finance import add_expense, record_payment, record_refund
from application.services.materials import (
    create_material,
    register_movement,
    register_purchase_entry,
)
from application.services.orders import (
    OrderItemInput,
    cancel_order,
    change_stage,
    confirm_order,
    create_order,
)
from domain.pricing import CostInputs
from infrastructure.db import migrate

SYNTHETIC_REFERENCE_DATE_ISO = "2026-12-21"


@dataclass(frozen=True)
class SyntheticSeedSummary:
    """Resumo de IDs criados pela carga sintética."""

    customer_ids: dict[str, int]
    order_ids: dict[str, int]
    material_ids: dict[str, int]


def seed_synthetic_database(db_path: Path) -> SyntheticSeedSummary:
    """Popula banco novo (ou isolado) com dados sintéticos cobrindo todos os fluxos da V1."""
    migrate(db_path)

    save_pricing_defaults(
        db_path,
        PricingDefaults(
            printer_power_watts=Decimal("120"),
            energy_tariff_per_kwh_cents=100,
            labor_rate_per_hour_cents=3_000,
            machine_wear_rate_per_hour_cents=150,
            default_variable_rate_bps=1_000,
            default_target_margin_bps=4_000,
        ),
    )

    # Clientes (todos fictícios)
    c_ana = create_customer(
        db_path,
        name="Ana Sintética",
        phone="11900000001",
        notes="Cliente de demonstração",
    )
    c_bruno = create_customer(
        db_path,
        name="Bruno Exemplo",
        phone="11900000002",
        notes="Pedidos recorrentes",
    )
    c_carla = create_customer(db_path, name="Carla Modelo", phone=None, notes="")
    c_antigo = create_customer(db_path, name="Cliente Arquivado Demo", phone="11900000009")
    archive_customer(db_path, c_antigo.id)

    # Materiais nas 3 unidades (g, ml, un)
    m_pla_branco = create_material(
        db_path,
        name="PLA Branco (Demo)",
        category="Filamento",
        unit="g",
        min_qty_milli=200_000,
        reference_unit_cost_cents=10_000,  # R$ 100,00/kg
    )
    m_pla_preto = create_material(
        db_path,
        name="PLA Preto (Demo)",
        category="Filamento",
        unit="g",
        min_qty_milli=300_000,
        reference_unit_cost_cents=11_000,
    )
    m_tinta = create_material(
        db_path,
        name="Tinta Acrílica Fosca (Demo)",
        category="Tinta",
        unit="ml",
        min_qty_milli=50_000,
        reference_unit_cost_cents=18_000,  # R$ 180,00/L
    )
    m_caixa = create_material(
        db_path,
        name="Caixa Kraft P (Demo)",
        category="Embalagem",
        unit="un",
        min_qty_milli=5_000,
        reference_unit_cost_cents=350,  # R$ 3,50/un
    )

    # Entradas de estoque (parte com despesa de caixa vinculada)
    register_purchase_entry(
        db_path,
        material_id=m_pla_branco.id,
        qty_milli=1_000_000,
        unit_cost_cents=10_000,
        reason="Compra rolo 1kg PLA branco",
        occurred_at="2026-12-01T12:00:00+00:00",
        record_expense=True,
        expense_amount_cents=10_000,
        expense_paid_on="2026-12-01",
        expense_description="Rolo 1kg PLA Branco (Demo)",
    )
    register_purchase_entry(
        db_path,
        material_id=m_pla_preto.id,
        qty_milli=250_000,  # Abaixo do mínimo de 300 g para demonstrar alerta
        unit_cost_cents=11_000,
        reason="Saldo inicial PLA preto",
        occurred_at="2026-12-02T12:00:00+00:00",
    )
    register_purchase_entry(
        db_path,
        material_id=m_tinta.id,
        qty_milli=200_000,
        unit_cost_cents=18_000,
        reason="Compra frasco 200ml",
        occurred_at="2026-12-02T15:00:00+00:00",
        record_expense=True,
        expense_amount_cents=3_600,
        expense_paid_on="2026-12-02",
        expense_description="Tinta acrílica 200ml (Demo)",
    )
    register_purchase_entry(
        db_path,
        material_id=m_caixa.id,
        qty_milli=20_000,
        unit_cost_cents=350,
        reason="Pacote 20 caixas kraft",
        occurred_at="2026-12-03T10:00:00+00:00",
        record_expense=True,
        expense_amount_cents=7_000,
        expense_paid_on="2026-12-03",
        expense_description="20 caixas kraft P (Demo)",
    )

    # Despesa operacional não ligada a estoque
    add_expense(
        db_path,
        category="Energia",
        description="Rateio conta de luz (Demo)",
        amount_cents=2_500,
        paid_on="2026-12-10",
    )

    # Pedido 1: referência da Tech Spec com 10% taxa variável (entregue e quitado)
    ref_cost = CostInputs(
        filament_grams=Decimal("80"),
        filament_price_per_kg_cents=10_000,
        other_materials_cents=500,
        printer_power_watts=Decimal("120"),
        print_hours=Decimal("4"),
        energy_tariff_per_kwh_cents=100,
        modeling_hours=Decimal("1"),
        labor_rate_per_hour_cents=3_000,
    )
    p_ref = create_order(
        db_path,
        customer_id=c_ana.id,
        ordered_on="2026-12-01",
        due_on="2026-12-08",
        notes="Referência Tech Spec (10% taxa)",
        items=[
            OrderItemInput(
                description="Luminária geométrica (Demo)",
                quantity=1,
                line_total_cents=10_000,
                cost_inputs=ref_cost,
                variable_rate_bps=1_000,
            )
        ],
    )
    confirm_order(
        db_path,
        p_ref.order.id,
        confirmed_on="2026-12-02",
        initial_payment_cents=4_000,
        initial_payment_method="Pix",
    )
    register_movement(
        db_path,
        material_id=m_pla_branco.id,
        kind="consumo",
        signed_qty_milli=-80_000,
        order_item_id=p_ref.items[0].id,
        reason="Impressão da luminária",
        occurred_at="2026-12-04T14:00:00+00:00",
    )
    register_movement(
        db_path,
        material_id=m_caixa.id,
        kind="consumo",
        signed_qty_milli=-1_000,
        order_item_id=p_ref.items[0].id,
        reason="Embalagem final",
        occurred_at="2026-12-06T11:00:00+00:00",
    )
    change_stage(db_path, p_ref.order.id, to_stage="impressao", reason="Arquivo pronto")
    change_stage(db_path, p_ref.order.id, to_stage="embalagem", reason="Sem pintura")
    change_stage(db_path, p_ref.order.id, to_stage="pronto")
    change_stage(db_path, p_ref.order.id, to_stage="entregue")
    record_payment(
        db_path,
        order_id=p_ref.order.id,
        amount_cents=6_000,
        method="Pix",
        occurred_on="2026-12-07",
        notes="Saldo na entrega",
    )

    # Pedido 2: lote fechado (3 peças por R$ 50,00) atrasado em impressão
    p_lote = create_order(
        db_path,
        customer_id=c_bruno.id,
        ordered_on="2026-12-05",
        due_on="2026-12-18",
        notes="Kit 3 miniaturas (atrasado)",
        items=[
            OrderItemInput(
                description="Kit 3 suportes de celular (Demo)",
                quantity=3,
                line_total_cents=5_000,
                cost_inputs=CostInputs(
                    filament_grams=Decimal("50"),
                    filament_price_per_kg_cents=10_000,
                    packaging_hours=Decimal("0.5"),
                    labor_rate_per_hour_cents=2_000,
                ),
                variable_rate_bps=0,
            )
        ],
    )
    confirm_order(
        db_path,
        p_lote.order.id,
        confirmed_on="2026-12-06",
        initial_payment_cents=2_000,
        initial_payment_method="Dinheiro",
    )
    change_stage(db_path, p_lote.order.id, to_stage="impressao", reason="Sem modelagem extra")
    register_movement(
        db_path,
        material_id=m_pla_branco.id,
        kind="perda",
        signed_qty_milli=-15_000,
        order_item_id=p_lote.items[0].id,
        reason="Falha na primeira camada",
        occurred_at="2026-12-12T10:00:00+00:00",
    )

    # Pedido 3: pronto porém atrasado (deve aparecer em atrasados!)
    p_pronto = create_order(
        db_path,
        customer_id=c_carla.id,
        ordered_on="2026-12-08",
        due_on="2026-12-19",
        notes="Aguardando retirada",
        items=[
            OrderItemInput(
                description="Vaso decorativo (Demo)",
                quantity=1,
                line_total_cents=8_000,
                cost_inputs=CostInputs(
                    filament_grams=Decimal("120"),
                    filament_price_per_kg_cents=10_000,
                    modeling_hours=Decimal("0.5"),
                    labor_rate_per_hour_cents=3_000,
                ),
                variable_rate_bps=0,
            )
        ],
    )
    confirm_order(db_path, p_pronto.order.id, confirmed_on="2026-12-09")
    change_stage(db_path, p_pronto.order.id, to_stage="pronto", reason="Finalizado")

    # Pedido 4: cancelado com valor retido (recebeu R$ 30, estornou R$ 10 -> retido R$ 20)
    p_cancelado = create_order(
        db_path,
        customer_id=c_ana.id,
        ordered_on="2026-12-10",
        due_on="2026-12-28",
        notes="Cancelado pelo cliente",
        items=[
            OrderItemInput(
                description="Troféu personalizado (Demo)",
                quantity=1,
                line_total_cents=12_000,
                cost_inputs=CostInputs(
                    filament_grams=Decimal("150"),
                    filament_price_per_kg_cents=11_000,
                ),
                variable_rate_bps=0,
            )
        ],
    )
    confirm_order(
        db_path,
        p_cancelado.order.id,
        confirmed_on="2026-12-11",
        initial_payment_cents=3_000,
        initial_payment_method="Pix",
    )
    cancel_order(db_path, p_cancelado.order.id, reason="Desistência após confirmação")
    record_refund(
        db_path,
        order_id=p_cancelado.order.id,
        amount_cents=1_000,
        method="Pix",
        occurred_on="2026-12-14",
        notes="Estorno parcial",
    )

    # Pedido 5: orçamento em aberto (fora de contratado, a receber e contribuição)
    p_orcamento = create_order(
        db_path,
        customer_id=c_bruno.id,
        ordered_on="2026-12-15",
        due_on="2026-12-30",
        notes="Aguardando aprovação",
        items=[
            OrderItemInput(
                description="Chaveiros personalizados (Demo)",
                quantity=10,
                line_total_cents=15_000,
                cost_inputs=CostInputs(
                    filament_grams=Decimal("200"),
                    filament_price_per_kg_cents=10_000,
                ),
                variable_rate_bps=500,
            )
        ],
    )

    return SyntheticSeedSummary(
        customer_ids={
            "ana": c_ana.id,
            "bruno": c_bruno.id,
            "carla": c_carla.id,
            "arquivado": c_antigo.id,
        },
        order_ids={
            "referencia": p_ref.order.id,
            "lote": p_lote.order.id,
            "pronto": p_pronto.order.id,
            "cancelado": p_cancelado.order.id,
            "orcamento": p_orcamento.order.id,
        },
        material_ids={
            "pla_branco": m_pla_branco.id,
            "pla_preto": m_pla_preto.id,
            "tinta": m_tinta.id,
            "caixa": m_caixa.id,
        },
    )
