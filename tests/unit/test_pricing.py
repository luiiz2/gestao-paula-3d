"""Testes unitários de precificação, taxas variáveis, lote fechado e snapshot JSON."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from domain.pricing import (
    CostInputs,
    build_quote_snapshot_json,
    estimate_cost,
    evaluate_quote,
    suggest_price,
)
from domain.validation import ValidationError


def _tech_spec_reference_inputs() -> CostInputs:
    # 80 g a R$ 100/kg, 4 h a 120 W, R$ 1/kWh, R$ 30 mão de obra, R$ 5 adicionais
    return CostInputs(
        filament_grams=Decimal("80"),
        filament_price_per_kg_cents=10_000,
        other_materials_cents=500,
        printer_power_watts=Decimal("120"),
        print_hours=Decimal("4"),
        energy_tariff_per_kwh_cents=100,
        modeling_hours=Decimal("1"),
        labor_rate_per_hour_cents=3_000,
    )


def test_tech_spec_reference_without_variable_fee() -> None:
    inputs = _tech_spec_reference_inputs()
    evaluation = evaluate_quote(inputs, quantity=1, line_total_cents=10_000, variable_rate_bps=0)

    assert evaluation.breakdown.filament_cents == 800
    assert evaluation.breakdown.energy_cents == 48
    assert evaluation.breakdown.labor_cents == 3_000
    assert evaluation.breakdown.other_materials_cents == 500
    assert evaluation.breakdown.cost_base_cents == 4_348
    assert evaluation.estimated_fee_cents == 0
    assert evaluation.estimated_contribution_cents == 5_652
    assert evaluation.estimated_margin_pct == Decimal("56.52")


def test_tech_spec_reference_with_10pct_variable_fee() -> None:
    inputs = _tech_spec_reference_inputs()
    evaluation = evaluate_quote(
        inputs,
        quantity=1,
        line_total_cents=10_000,
        variable_rate_bps=1_000,
    )

    assert evaluation.breakdown.cost_base_cents == 4_348
    assert evaluation.estimated_fee_cents == 1_000
    assert evaluation.estimated_contribution_cents == 4_652
    assert evaluation.estimated_margin_pct == Decimal("46.52")


def test_closed_lot_price_preserves_exact_cents_and_snapshot() -> None:
    inputs = CostInputs(
        filament_grams=Decimal("50"),
        filament_price_per_kg_cents=10_000,
        labor_rate_per_hour_cents=2_000,
        packaging_hours=Decimal("0.5"),
    )
    evaluation = evaluate_quote(inputs, quantity=3, line_total_cents=5_000, variable_rate_bps=0)

    # 3 peças por R$ 50,00 não perde 1 centavo (5000 exato no lote)
    assert evaluation.line_total_cents == 5_000
    assert evaluation.breakdown.cost_base_cents == 1_500
    assert evaluation.estimated_contribution_cents == 3_500
    assert evaluation.estimated_margin_pct == Decimal("70.00")
    assert evaluation.derived_unit_price_brl.quantize(Decimal("0.01")) == Decimal("16.67")

    snapshot_raw = build_quote_snapshot_json(evaluation, inputs)
    snapshot = json.loads(snapshot_raw)
    assert snapshot["schema_version"] == 1
    assert snapshot["quote"]["line_total_cents"] == 5_000
    assert snapshot["breakdown"]["cost_base_cents"] == 1_500


def test_suggest_price_and_invalid_rates() -> None:
    # Custo base R$ 40,00, margem alvo 50% (5000 bps), taxa variável 10% (1000 bps)
    # 4000 / (1 - 0.5 - 0.1) = 10000
    assert suggest_price(4_000, 5_000, 1_000) == 10_000
    assert suggest_price(4_348, 0, 0) == 4_348

    with pytest.raises(ValidationError):
        suggest_price(4_000, 6_000, 4_000)  # soma == 100%
    with pytest.raises(ValidationError):
        suggest_price(4_000, 7_000, 4_000)  # soma > 100%
    with pytest.raises(ValidationError):
        suggest_price(4_000, -100, 0)
    with pytest.raises(ValidationError):
        suggest_price(4_000, 1_000, 10_000)


def test_zero_price_quote_has_none_margin_and_rejects_negative_cost() -> None:
    evaluation = evaluate_quote(CostInputs(), quantity=1, line_total_cents=0, variable_rate_bps=0)
    assert evaluation.estimated_margin_pct is None

    with pytest.raises(ValidationError):
        estimate_cost(CostInputs(filament_grams=Decimal("-1")))
    with pytest.raises(ValidationError):
        evaluate_quote(CostInputs(), quantity=0, line_total_cents=1_000)
