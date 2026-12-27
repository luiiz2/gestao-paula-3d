"""Gera dataset analítico sintético de 12 meses (Jan–Dez/2026) via ETL Modelo Estrela V2.

Preserva sample_data/bi_synthetic/ (5 pedidos de referência) intacto para testes de reconciliação.
"""

from __future__ import annotations

import calendar
import random
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from application.services.admin import PricingDefaults, save_pricing_defaults  # noqa: E402
from application.services.customers import create_customer  # noqa: E402
from application.services.finance import add_expense, record_payment, record_refund  # noqa: E402
from application.services.materials import (  # noqa: E402
    create_material,
    register_movement,
    register_purchase_entry,
)
from application.services.orders import (  # noqa: E402
    OrderItemInput,
    cancel_order,
    change_stage,
    confirm_order,
    create_order,
)
from domain.pricing import CostInputs  # noqa: E402
from infrastructure.db import migrate  # noqa: E402
from reporting.bi_etl import export_bi_star_schema  # noqa: E402

CATALOG: tuple[tuple[str, int, int, int, int, str, int], ...] = (
    # (descrição, qty_min, qty_max, preco_cents, gramas, print_h, extra_cents)
    ("Diorama Miniatura RPG (Pintado)", 1, 1, 24_900, 230, 8, 2_200),
    ("Busto Colecionável 18cm (Pintado)", 1, 1, 18_900, 190, 6, 1_800),
    ("Mascote Pet Personalizado 12cm", 1, 1, 16_900, 130, 5, 1_500),
    ("Luminária Litofania Casal", 1, 2, 13_900, 160, 5, 1_200),
    ("Troféu Evento Personalizado 20cm", 1, 3, 14_900, 220, 6, 900),
    ("Suporte Controle Gamer", 1, 2, 11_900, 210, 5, 600),
    ("Vaso Geométrico Seda", 1, 2, 9_400, 175, 4, 400),
    ("Kit 5 Chaveiros Personalizados", 5, 10, 7_400, 95, 2, 500),
    ("Chaveiro Corporativo (Lote 10)", 10, 10, 10_900, 120, 3, 700),
    ("Kit 3 Suportes de Celular", 3, 3, 5_900, 65, 2, 300),
)

# Sazonalidade mensal (Jan–Dez/2026): crescimento orgânico + pico Nov/Dez
MONTHLY_ORDERS: dict[int, int] = {
    1: 10,
    2: 11,
    3: 13,
    4: 14,
    5: 16,
    6: 15,
    7: 17,
    8: 18,
    9: 20,
    10: 22,
    11: 28,
    12: 26,
}


def generate_12m_database(db_path: Path, seed: int = 2026) -> dict[str, int]:
    """Cria e popula um banco isolado com 12 meses de operação sintética (sem PII real)."""
    rng = random.Random(seed)
    migrate(db_path)

    save_pricing_defaults(
        db_path,
        PricingDefaults(
            printer_power_watts=Decimal("120"),
            energy_tariff_per_kwh_cents=100,
            labor_rate_per_hour_cents=3_000,
            machine_wear_rate_per_hour_cents=150,
            default_variable_rate_bps=800,
            default_target_margin_bps=4_000,
        ),
    )

    customer_ids = [
        create_customer(db_path, name=f"Cliente Demo {i:02d}", phone=f"1190000{i:04d}").id
        for i in range(1, 21)
    ]

    m_pla_branco = create_material(
        db_path, name="PLA Branco", category="Filamento", unit="g",
        min_qty_milli=1_000_000, reference_unit_cost_cents=10_000,
    )
    m_pla_preto = create_material(
        db_path, name="PLA Preto", category="Filamento", unit="g",
        min_qty_milli=1_000_000, reference_unit_cost_cents=10_800,
    )
    m_pla_cinza = create_material(
        db_path, name="PLA Cinza", category="Filamento", unit="g",
        min_qty_milli=800_000, reference_unit_cost_cents=11_200,
    )
    m_pla_seda = create_material(
        db_path, name="PLA Vermelho Seda", category="Filamento", unit="g",
        min_qty_milli=500_000, reference_unit_cost_cents=13_500,
    )
    m_tinta = create_material(
        db_path, name="Tinta Acrílica Fosca", category="Tinta", unit="ml",
        min_qty_milli=150_000, reference_unit_cost_cents=18_000,
    )
    m_caixa = create_material(
        db_path, name="Caixa Kraft P", category="Embalagem", unit="un",
        min_qty_milli=20_000, reference_unit_cost_cents=350,
    )
    filamentos = [m_pla_branco, m_pla_preto, m_pla_cinza, m_pla_seda]

    # Entradas de estoque trimestrais + despesas mensais fixas (Jan–Dez/2026)
    balances: dict[int, int] = {m.id: 0 for m in [*filamentos, m_tinta, m_caixa]}
    for month in range(1, 13):
        month_start = f"2026-{month:02d}-01"
        if month in {1, 4, 7, 10}:
            for mat, qty_m, cost_c, exp_c, desc in [
                (m_pla_branco, 4_000_000, 10_000, 40_000, f"Compra 4kg PLA Branco Q{(month+2)//3}"),
                (m_pla_preto, 4_000_000, 10_800, 43_200, f"Compra 4kg PLA Preto Q{(month+2)//3}"),
                (m_pla_cinza, 3_000_000, 11_200, 33_600, f"Compra 3kg PLA Cinza Q{(month+2)//3}"),
                (m_pla_seda, 2_000_000, 13_500, 27_000, f"Compra 2kg PLA Seda Q{(month+2)//3}"),
                (m_tinta, 400_000, 18_000, 7_200, f"Compra 400ml Tinta Q{(month+2)//3}"),
                (m_caixa, 80_000, 350, 28_000, f"Compra 80 Caixas Kraft Q{(month+2)//3}"),
            ]:
                register_purchase_entry(
                    db_path,
                    material_id=mat.id,
                    qty_milli=qty_m,
                    unit_cost_cents=cost_c,
                    reason=desc,
                    occurred_at=f"{month_start}T10:00:00+00:00",
                    record_expense=True,
                    expense_amount_cents=exp_c,
                    expense_paid_on=month_start,
                    expense_description=desc,
                )
                balances[mat.id] += qty_m

        # Despesas operacionais mensais recorrentes
        add_expense(
            db_path, category="Energia",
            description=f"Rateio energia elétrica 2026-{month:02d}",
            amount_cents=8_500 + month * 300,
            paid_on=f"2026-{month:02d}-10",
        )
        add_expense(
            db_path, category="Manutenção",
            description=f"Bicos, lubrificante e revisão 2026-{month:02d}",
            amount_cents=rng.choice([0, 4_500, 6_000, 9_000]) or 4_500,
            paid_on=f"2026-{month:02d}-15",
        )
        add_expense(
            db_path, category="Marketing",
            description=f"Impulsionamento catálogo 2026-{month:02d}",
            amount_cents=12_000 if month >= 9 else 7_500,
            paid_on=f"2026-{month:02d}-20",
        )

    total_orders = 0
    for month in range(1, 13):
        last_day = calendar.monthrange(2026, month)[1]
        count = MONTHLY_ORDERS[month]
        for _ in range(count):
            total_orders += 1
            order_day = rng.randint(1, min(last_day - 2, 26))
            ordered = date(2026, month, order_day)
            due = ordered + timedelta(days=rng.randint(6, 12))
            desc, q_min, q_max, price_c, grams, print_h, extra_c = rng.choice(CATALOG)
            qty = rng.randint(q_min, q_max)
            adj = rng.choice([-1_000, -500, 0, 0, 500, 1_500])
            line_total = max(3_500, price_c + adj)
            mat = rng.choice(filamentos)
            var_bps = rng.choice([0, 500, 800, 1_000])
            labor_h = Decimal("1.0") if "Pintado" in desc else Decimal("0.4")

            res = create_order(
                db_path,
                customer_id=rng.choice(customer_ids),
                ordered_on=ordered.isoformat(),
                due_on=due.isoformat(),
                notes="Pedido sintético 12M",
                items=[
                    OrderItemInput(
                        description=desc,
                        quantity=qty,
                        line_total_cents=line_total,
                        cost_inputs=CostInputs(
                            filament_grams=Decimal(str(grams)),
                            filament_price_per_kg_cents=mat.reference_unit_cost_cents or 10_500,
                            other_materials_cents=extra_c,
                            printer_power_watts=Decimal("120"),
                            print_hours=Decimal(str(print_h)),
                            energy_tariff_per_kwh_cents=100,
                            modeling_hours=labor_h,
                            labor_rate_per_hour_cents=3_000,
                        ),
                        variable_rate_bps=var_bps,
                    )
                ],
            )
            order_id = res.order.id
            item_id = res.items[0].id

            # Probabilidades realistas: ~12% orçamento aberto (mais em Dez), ~7% cancelado
            roll = rng.random()
            is_quote = (month == 12 and roll < 0.22) or (month < 12 and roll < 0.08)
            if is_quote:
                continue

            confirm_date = min(ordered + timedelta(days=rng.randint(0, 2)), date(2026, 12, 28))
            method = rng.choices(["Pix", "Cartão", "Dinheiro"], weights=[60, 28, 12])[0]
            deposit = (line_total * rng.choice([30, 40, 50])) // 100
            confirm_order(
                db_path,
                order_id,
                confirmed_on=confirm_date.isoformat(),
                initial_payment_cents=deposit,
                initial_payment_method=method,
            )

            # Cancelamento após confirmação (~7%)
            if roll > 0.93:
                if rng.random() < 0.7:
                    refund_c = deposit if rng.random() < 0.6 else deposit // 2
                    refund_date = min(confirm_date + timedelta(days=2), date(2026, 12, 29))
                    record_refund(
                        db_path,
                        order_id=order_id,
                        amount_cents=refund_c,
                        method=method,
                        occurred_on=refund_date.isoformat(),
                        notes="Estorno cancelamento demo",
                    )
                cancel_order(db_path, order_id, reason="Desistência do cliente (demo)")
                continue

            # Consumo físico se houver saldo disponível
            consume_m = grams * 1_000
            if balances[mat.id] >= consume_m:
                register_movement(
                    db_path, material_id=mat.id, kind="consumo",
                    signed_qty_milli=-consume_m, order_item_id=item_id,
                    reason="Consumo produção",
                    occurred_at=f"{confirm_date.isoformat()}T14:00:00+00:00",
                )
                balances[mat.id] -= consume_m
            if balances[m_caixa.id] >= 1_000 and month <= 11:
                register_movement(
                    db_path, material_id=m_caixa.id, kind="consumo",
                    signed_qty_milli=-1_000, order_item_id=item_id,
                    reason="Embalagem pedido",
                    occurred_at=f"{confirm_date.isoformat()}T16:00:00+00:00",
                )
                balances[m_caixa.id] -= 1_000

            # Avança produção; Dezembro mantém alguns pedidos em andamento
            change_stage(db_path, order_id, to_stage="impressao", reason="Início impressão")
            if month == 12 and roll > 0.78:
                continue
            change_stage(db_path, order_id, to_stage="embalagem", reason="Acabamento concluído")
            change_stage(db_path, order_id, to_stage="pronto")
            if month == 12 and roll > 0.65:
                continue
            change_stage(db_path, order_id, to_stage="entregue")
            pay_date = min(confirm_date + timedelta(days=rng.randint(3, 8)), date(2026, 12, 30))
            remaining = line_total - deposit
            if remaining > 0:
                record_payment(
                    db_path,
                    order_id=order_id,
                    amount_cents=remaining,
                    method=method,
                    occurred_on=pay_date.isoformat(),
                    notes="Quitação na entrega",
                )

    # Ajuste final realista para deixar PLA Preto abaixo do mínimo (alerta no BI)
    if balances[m_pla_preto.id] > 750_000:
        diff = balances[m_pla_preto.id] - 750_000
        register_movement(
            db_path, material_id=m_pla_preto.id, kind="perda",
            signed_qty_milli=-diff, reason="Calibração e suportes (ajuste anual demo)",
            occurred_at="2026-12-20T18:00:00+00:00",
        )

    return {"customers": len(customer_ids), "orders": total_orders}


def main() -> int:
    output_dir = REPO_ROOT / "sample_data" / "bi_12m"
    with tempfile.TemporaryDirectory(prefix="p3d_bi_12m_") as tmp:
        db_path = Path(tmp) / "paula3d_12m.db"
        summary = generate_12m_database(db_path)
        result = export_bi_star_schema(db_path, output_dir, mode="portfolio")
    rep = result.report
    print(f"Dataset 12M exportado em: {output_dir}")
    print(f"Clientes sintéticos: {summary['customers']} | Pedidos: {summary['orders']}")
    print(
        f"Reconciliação OK={rep.ok} | Contratado={rep.reconciled_contracted_cents/100:.2f} | "
        f"Contribuição={rep.reconciled_contribution_cents/100:.2f} | "
        f"Caixa={rep.reconciled_cash_flow_cents/100:.2f} | "
        f"Conversão={rep.quote_conversion_rate_pct}% (efetiva {rep.effective_conversion_rate_pct}%)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
