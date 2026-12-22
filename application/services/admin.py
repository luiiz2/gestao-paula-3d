"""Serviço administrativo: configurações (settings), backup e restauração."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from domain.pricing import BPS_MAX
from domain.validation import ValidationError, parse_decimal, require_non_negative_int, utc_now_iso
from infrastructure.backup import BackupResult, create_backup, restore_backup
from infrastructure.db import connection_scope, transaction
from infrastructure.logging_config import log_operation
from infrastructure.repositories.settings import get_setting_json, upsert_setting_json

PRICING_DEFAULTS_KEY = "pricing_defaults"
PAYMENT_METHODS_KEY = "payment_methods"
EXPENSE_CATEGORIES_KEY = "expense_categories"

DEFAULT_PAYMENT_METHODS: tuple[str, ...] = (
    "Pix",
    "Cartão de crédito",
    "Cartão de débito",
    "Dinheiro",
    "Transferência",
)
DEFAULT_EXPENSE_CATEGORIES: tuple[str, ...] = (
    "Compra de material",
    "Energia",
    "Embalagem",
    "Frete",
    "Manutenção",
    "Taxas",
    "Marketing",
    "Outros",
)


@dataclass(frozen=True)
class PricingDefaults:
    """Parâmetros configuráveis (padrão zero: preencher com medições reais da empresa)."""

    printer_power_watts: Decimal = Decimal("0")
    energy_tariff_per_kwh_cents: int = 0
    labor_rate_per_hour_cents: int = 0
    machine_wear_rate_per_hour_cents: int = 0
    default_variable_rate_bps: int = 0
    default_target_margin_bps: int = 0


def _validate_pricing_defaults(defaults: PricingDefaults) -> PricingDefaults:
    watts = parse_decimal(defaults.printer_power_watts, "potência média da impressora")
    if watts < Decimal("0"):
        raise ValidationError("Potência média da impressora não pode ser negativa.")
    energy = require_non_negative_int(defaults.energy_tariff_per_kwh_cents, "tarifa de energia")
    labor = require_non_negative_int(defaults.labor_rate_per_hour_cents, "taxa de mão de obra")
    wear = require_non_negative_int(
        defaults.machine_wear_rate_per_hour_cents, "taxa de desgaste da máquina"
    )
    var_bps = require_non_negative_int(defaults.default_variable_rate_bps, "taxa variável padrão")
    margin_bps = require_non_negative_int(defaults.default_target_margin_bps, "margem alvo padrão")
    if var_bps >= BPS_MAX or margin_bps >= BPS_MAX or var_bps + margin_bps >= BPS_MAX:
        raise ValidationError(
            "Margem alvo e taxa variável devem ser menores que 100% e somar menos que 100%."
        )
    return PricingDefaults(
        printer_power_watts=watts,
        energy_tariff_per_kwh_cents=energy,
        labor_rate_per_hour_cents=labor,
        machine_wear_rate_per_hour_cents=wear,
        default_variable_rate_bps=var_bps,
        default_target_margin_bps=margin_bps,
    )


def get_pricing_defaults(db_path: Path) -> PricingDefaults:
    with connection_scope(db_path) as conn:
        raw = get_setting_json(conn, PRICING_DEFAULTS_KEY)
    if raw is None:
        return PricingDefaults()
    data = json.loads(raw)
    return _validate_pricing_defaults(
        PricingDefaults(
            printer_power_watts=Decimal(str(data.get("printer_power_watts", "0"))),
            energy_tariff_per_kwh_cents=int(data.get("energy_tariff_per_kwh_cents", 0)),
            labor_rate_per_hour_cents=int(data.get("labor_rate_per_hour_cents", 0)),
            machine_wear_rate_per_hour_cents=int(data.get("machine_wear_rate_per_hour_cents", 0)),
            default_variable_rate_bps=int(data.get("default_variable_rate_bps", 0)),
            default_target_margin_bps=int(data.get("default_target_margin_bps", 0)),
        )
    )


def save_pricing_defaults(db_path: Path, defaults: PricingDefaults) -> PricingDefaults:
    validated = _validate_pricing_defaults(defaults)
    payload = {
        "printer_power_watts": str(validated.printer_power_watts),
        "energy_tariff_per_kwh_cents": validated.energy_tariff_per_kwh_cents,
        "labor_rate_per_hour_cents": validated.labor_rate_per_hour_cents,
        "machine_wear_rate_per_hour_cents": validated.machine_wear_rate_per_hour_cents,
        "default_variable_rate_bps": validated.default_variable_rate_bps,
        "default_target_margin_bps": validated.default_target_margin_bps,
    }
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        upsert_setting_json(
            conn,
            PRICING_DEFAULTS_KEY,
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            utc_now_iso(),
        )
    log_operation("settings_updated", key=PRICING_DEFAULTS_KEY)
    return validated


def _clean_string_list(items: Sequence[str], label: str) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = item.strip() if isinstance(item, str) else ""
        if not text:
            continue
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    if not cleaned:
        raise ValidationError(f"Informe pelo menos um item em {label}.")
    return cleaned


def _get_string_list(db_path: Path, key: str, fallback: tuple[str, ...]) -> list[str]:
    with connection_scope(db_path) as conn:
        raw = get_setting_json(conn, key)
    if raw is None:
        return list(fallback)
    data = json.loads(raw)
    if not isinstance(data, list) or not data:
        return list(fallback)
    return [str(item) for item in data if str(item).strip()]


def _save_string_list(db_path: Path, key: str, items: Sequence[str], label: str) -> list[str]:
    cleaned = _clean_string_list(items, label)
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        upsert_setting_json(conn, key, json.dumps(cleaned, ensure_ascii=False), utc_now_iso())
    log_operation("settings_updated", key=key, count=len(cleaned))
    return cleaned


def get_payment_methods(db_path: Path) -> list[str]:
    return _get_string_list(db_path, PAYMENT_METHODS_KEY, DEFAULT_PAYMENT_METHODS)


def save_payment_methods(db_path: Path, methods: Sequence[str]) -> list[str]:
    return _save_string_list(db_path, PAYMENT_METHODS_KEY, methods, "métodos de pagamento")


def get_expense_categories(db_path: Path) -> list[str]:
    return _get_string_list(db_path, EXPENSE_CATEGORIES_KEY, DEFAULT_EXPENSE_CATEGORIES)


def save_expense_categories(db_path: Path, categories: Sequence[str]) -> list[str]:
    return _save_string_list(db_path, EXPENSE_CATEGORIES_KEY, categories, "categorias de despesa")


def run_backup(
    db_path: Path,
    backups_dir: Path,
    *,
    prefix: str = "manual_backup",
) -> BackupResult:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
    destination = backups_dir / f"{prefix}_{timestamp}.db"
    result = create_backup(db_path, destination)
    log_operation("backup_created", ok=result.integrity.ok)
    return result


def run_restore(
    backup_path: Path,
    target_db_path: Path,
    *,
    safety_backup_dir: Path | None = None,
) -> BackupResult:
    result = restore_backup(
        backup_path,
        target_db_path,
        safety_backup_dir=safety_backup_dir,
    )
    log_operation("backup_restored", ok=result.integrity.ok)
    return result
