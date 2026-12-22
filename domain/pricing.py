"""Regras puras de precificação e fotografia imutável de orçamento."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from domain.validation import (
    ValidationError,
    parse_decimal,
    require_non_negative_int,
    require_positive_int,
)

BPS_MAX = 10_000
_BPS_SCALE = Decimal(BPS_MAX)
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_THOUSAND = Decimal("1000")
_ZERO = Decimal("0")
_PCT_QUANT = Decimal("0.01")


def _round_cents(value: Decimal) -> int:
    return int(value.quantize(_ONE, rounding=ROUND_HALF_UP))


def _require_non_negative_decimal(value: Decimal | int | str, field_name: str) -> Decimal:
    dec_value = parse_decimal(value, field_name)
    if dec_value < _ZERO:
        raise ValidationError(f"{field_name} não pode ser negativo.")
    return dec_value


def _require_rate_bps(value: int, field_name: str) -> int:
    bps = require_non_negative_int(value, field_name)
    if bps >= BPS_MAX:
        raise ValidationError(f"{field_name} deve ser menor que {BPS_MAX} bps (100%).")
    return bps


@dataclass(frozen=True)
class CostInputs:
    """Parâmetros de custo para o lote inteiro de um item de pedido."""

    filament_grams: Decimal = _ZERO
    filament_price_per_kg_cents: int = 0
    other_materials_cents: int = 0
    printer_power_watts: Decimal = _ZERO
    print_hours: Decimal = _ZERO
    energy_tariff_per_kwh_cents: int = 0
    modeling_hours: Decimal = _ZERO
    painting_finishing_hours: Decimal = _ZERO
    packaging_hours: Decimal = _ZERO
    labor_rate_per_hour_cents: int = 0
    machine_wear_rate_per_hour_cents: int = 0
    expected_loss_cents: int = 0
    packaging_cents: int = 0
    fixed_sale_cost_cents: int = 0


@dataclass(frozen=True)
class CostBreakdown:
    """Discriminação dos custos estimados (em centavos) para o lote do item."""

    filament_cents: int
    other_materials_cents: int
    material_total_cents: int
    energy_cents: int
    labor_cents: int
    machine_cents: int
    expected_loss_cents: int
    packaging_cents: int
    fixed_sale_cost_cents: int
    cost_base_cents: int


@dataclass(frozen=True)
class QuoteEvaluation:
    """Resultado completo da avaliação de preço, contribuição e margem de um item."""

    breakdown: CostBreakdown
    quantity: int
    line_total_cents: int
    variable_rate_bps: int
    estimated_fee_cents: int
    estimated_contribution_cents: int
    estimated_margin_pct: Decimal | None
    derived_unit_price_brl: Decimal


def estimate_cost(inputs: CostInputs) -> CostBreakdown:
    """Calcula custo base discriminado com arredondamento HALF_UP por componente."""
    filament_grams = _require_non_negative_decimal(inputs.filament_grams, "gramas de filamento")
    filament_price_kg = require_non_negative_int(
        inputs.filament_price_per_kg_cents, "preço por kg de filamento"
    )
    other_materials_cents = require_non_negative_int(
        inputs.other_materials_cents, "outros materiais"
    )
    printer_power_watts = _require_non_negative_decimal(
        inputs.printer_power_watts, "potência da impressora"
    )
    print_hours = _require_non_negative_decimal(inputs.print_hours, "horas de impressão")
    energy_tariff = require_non_negative_int(
        inputs.energy_tariff_per_kwh_cents, "tarifa de energia por kWh"
    )
    modeling_hours = _require_non_negative_decimal(inputs.modeling_hours, "horas de modelagem")
    painting_finishing_hours = _require_non_negative_decimal(
        inputs.painting_finishing_hours, "horas de pintura e acabamento"
    )
    packaging_hours = _require_non_negative_decimal(inputs.packaging_hours, "horas de embalagem")
    labor_rate = require_non_negative_int(
        inputs.labor_rate_per_hour_cents, "taxa horária de mão de obra"
    )
    machine_rate = require_non_negative_int(
        inputs.machine_wear_rate_per_hour_cents, "taxa horária de desgaste da máquina"
    )
    expected_loss_cents = require_non_negative_int(inputs.expected_loss_cents, "perdas previstas")
    packaging_cents = require_non_negative_int(inputs.packaging_cents, "embalagem")
    fixed_sale_cost_cents = require_non_negative_int(
        inputs.fixed_sale_cost_cents, "custos fixos de venda"
    )

    filament_cents = _round_cents((filament_grams / _THOUSAND) * Decimal(filament_price_kg))
    material_total_cents = filament_cents + other_materials_cents
    energy_cents = _round_cents(
        (printer_power_watts / _THOUSAND) * print_hours * Decimal(energy_tariff)
    )
    labor_hours = modeling_hours + painting_finishing_hours + packaging_hours
    labor_cents = _round_cents(labor_hours * Decimal(labor_rate))
    machine_cents = _round_cents(print_hours * Decimal(machine_rate))

    cost_base_cents = (
        material_total_cents
        + energy_cents
        + labor_cents
        + machine_cents
        + expected_loss_cents
        + packaging_cents
        + fixed_sale_cost_cents
    )

    return CostBreakdown(
        filament_cents=filament_cents,
        other_materials_cents=other_materials_cents,
        material_total_cents=material_total_cents,
        energy_cents=energy_cents,
        labor_cents=labor_cents,
        machine_cents=machine_cents,
        expected_loss_cents=expected_loss_cents,
        packaging_cents=packaging_cents,
        fixed_sale_cost_cents=fixed_sale_cost_cents,
        cost_base_cents=cost_base_cents,
    )


def suggest_price(cost_base_cents: int, target_margin_bps: int, variable_rate_bps: int) -> int:
    """Calcula preço sugerido: custo_base / (1 - margem_alvo - taxa_variavel)."""
    base = require_non_negative_int(cost_base_cents, "custo base")
    margin_bps = _require_rate_bps(target_margin_bps, "margem alvo")
    var_bps = _require_rate_bps(variable_rate_bps, "taxa variável")
    if margin_bps + var_bps >= BPS_MAX:
        raise ValidationError(
            "A soma de margem alvo e taxa variável deve ser menor que 100% (10000 bps)."
        )
    denominator = Decimal(BPS_MAX - margin_bps - var_bps)
    return _round_cents((Decimal(base) * _BPS_SCALE) / denominator)


def calculate_variable_fee(line_total_cents: int, variable_rate_bps: int) -> int:
    """Calcula taxas variáveis em centavos sobre o preço acordado do lote."""
    total = require_non_negative_int(line_total_cents, "preço acordado do lote")
    var_bps = _require_rate_bps(variable_rate_bps, "taxa variável")
    return _round_cents((Decimal(total) * Decimal(var_bps)) / _BPS_SCALE)


def evaluate_quote(
    inputs: CostInputs,
    *,
    quantity: int,
    line_total_cents: int,
    variable_rate_bps: int = 0,
) -> QuoteEvaluation:
    """Avalia custos, taxas, contribuição e margem para o lote de um item."""
    qty = require_positive_int(quantity, "quantidade")
    total_cents = require_non_negative_int(line_total_cents, "preço acordado do lote")
    var_bps = _require_rate_bps(variable_rate_bps, "taxa variável")

    breakdown = estimate_cost(inputs)
    estimated_fee_cents = calculate_variable_fee(total_cents, var_bps)
    estimated_contribution_cents = total_cents - breakdown.cost_base_cents - estimated_fee_cents

    estimated_margin_pct: Decimal | None = None
    if total_cents > 0:
        margin_raw = (Decimal(estimated_contribution_cents) * _HUNDRED) / Decimal(total_cents)
        estimated_margin_pct = margin_raw.quantize(_PCT_QUANT, rounding=ROUND_HALF_UP)

    derived_unit_price_brl = (Decimal(total_cents) / _HUNDRED) / Decimal(qty)

    return QuoteEvaluation(
        breakdown=breakdown,
        quantity=qty,
        line_total_cents=total_cents,
        variable_rate_bps=var_bps,
        estimated_fee_cents=estimated_fee_cents,
        estimated_contribution_cents=estimated_contribution_cents,
        estimated_margin_pct=estimated_margin_pct,
        derived_unit_price_brl=derived_unit_price_brl,
    )


def build_quote_snapshot_json(evaluation: QuoteEvaluation, inputs: CostInputs) -> str:
    """Serializa a fotografia imutável dos parâmetros e valores calculados do orçamento."""
    payload = {
        "schema_version": 1,
        "inputs": {
            "filament_grams": str(inputs.filament_grams),
            "filament_price_per_kg_cents": inputs.filament_price_per_kg_cents,
            "other_materials_cents": inputs.other_materials_cents,
            "printer_power_watts": str(inputs.printer_power_watts),
            "print_hours": str(inputs.print_hours),
            "energy_tariff_per_kwh_cents": inputs.energy_tariff_per_kwh_cents,
            "modeling_hours": str(inputs.modeling_hours),
            "painting_finishing_hours": str(inputs.painting_finishing_hours),
            "packaging_hours": str(inputs.packaging_hours),
            "labor_rate_per_hour_cents": inputs.labor_rate_per_hour_cents,
            "machine_wear_rate_per_hour_cents": inputs.machine_wear_rate_per_hour_cents,
            "expected_loss_cents": inputs.expected_loss_cents,
            "packaging_cents": inputs.packaging_cents,
            "fixed_sale_cost_cents": inputs.fixed_sale_cost_cents,
        },
        "breakdown": {
            "filament_cents": evaluation.breakdown.filament_cents,
            "other_materials_cents": evaluation.breakdown.other_materials_cents,
            "material_total_cents": evaluation.breakdown.material_total_cents,
            "energy_cents": evaluation.breakdown.energy_cents,
            "labor_cents": evaluation.breakdown.labor_cents,
            "machine_cents": evaluation.breakdown.machine_cents,
            "expected_loss_cents": evaluation.breakdown.expected_loss_cents,
            "packaging_cents": evaluation.breakdown.packaging_cents,
            "fixed_sale_cost_cents": evaluation.breakdown.fixed_sale_cost_cents,
            "cost_base_cents": evaluation.breakdown.cost_base_cents,
        },
        "quote": {
            "quantity": evaluation.quantity,
            "line_total_cents": evaluation.line_total_cents,
            "variable_rate_bps": evaluation.variable_rate_bps,
            "estimated_fee_cents": evaluation.estimated_fee_cents,
            "estimated_contribution_cents": evaluation.estimated_contribution_cents,
            "estimated_margin_pct": (
                str(evaluation.estimated_margin_pct)
                if evaluation.estimated_margin_pct is not None
                else None
            ),
            "derived_unit_price_brl": str(evaluation.derived_unit_price_brl),
        },
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)
