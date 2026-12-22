"""Validações, conversões numéricas e formatação pura (sem I/O, Streamlit ou sqlite3)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ALLOWED_UNITS: tuple[str, ...] = ("g", "ml", "un")
INDIVISIBLE_UNITS: frozenset[str] = frozenset({"un"})
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_THOUSAND = Decimal("1000")


class ValidationError(ValueError):
    """Erro de validação de dados de domínio."""


def require_int(value: object, field_name: str) -> int:
    """Garante que o valor é um inteiro real (rejeita bool)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} deve ser um número inteiro.")
    return value


def require_non_negative_int(value: object, field_name: str) -> int:
    """Garante que o valor é um inteiro maior ou igual a zero."""
    int_value = require_int(value, field_name)
    if int_value < 0:
        raise ValidationError(f"{field_name} não pode ser negativo.")
    return int_value


def require_positive_int(value: object, field_name: str) -> int:
    """Garante que o valor é um inteiro estritamente positivo."""
    int_value = require_int(value, field_name)
    if int_value <= 0:
        raise ValidationError(f"{field_name} deve ser maior que zero.")
    return int_value


def parse_decimal(value: Decimal | int | str, field_name: str = "valor") -> Decimal:
    """Converte entrada numérica (incluindo string pt-BR) em Decimal finito."""
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} deve ser um número válido.")

    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, int):
        result = Decimal(value)
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValidationError(f"{field_name} não pode estar vazio.")
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        try:
            result = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValidationError(f"{field_name} inválido: {value!r}.") from exc
    else:
        raise ValidationError(f"{field_name} deve ser um número válido.")

    if not result.is_finite():
        raise ValidationError(f"{field_name} deve ser finito.")
    return result


def parse_brl_to_cents(
    value: Decimal | int | str,
    *,
    allow_negative: bool = False,
    field_name: str = "valor monetário",
) -> int:
    """Converte valor em reais para centavos inteiros usando arredondamento HALF_UP."""
    dec_value = parse_decimal(value, field_name)
    if not allow_negative and dec_value < _ZERO:
        raise ValidationError(f"{field_name} não pode ser negativo.")
    cents = (dec_value * _HUNDRED).quantize(_ONE, rounding=ROUND_HALF_UP)
    return int(cents)


def format_cents_brl(cents: int) -> str:
    """Formata centavos inteiros como moeda brasileira (ex.: 'R$ 1.234,56')."""
    int_cents = require_int(cents, "valor em centavos")
    sign = "-" if int_cents < 0 else ""
    reais, centavos = divmod(abs(int_cents), 100)
    reais_str = f"{reais:,}".replace(",", ".")
    return f"{sign}R$ {reais_str},{centavos:02d}"


def validate_qty_milli(
    qty_milli: int,
    unit: str,
    *,
    allow_zero: bool = False,
    allow_negative: bool = False,
    field_name: str = "quantidade",
) -> int:
    """Valida quantidade já expressa em milésimos da unidade cadastrada."""
    if unit not in ALLOWED_UNITS:
        raise ValidationError(f"Unidade inválida: {unit!r}. Use uma de {ALLOWED_UNITS}.")
    int_milli = require_int(qty_milli, field_name)
    if not allow_zero and int_milli == 0:
        raise ValidationError(f"{field_name} não pode ser zero.")
    if not allow_negative and int_milli < 0:
        raise ValidationError(f"{field_name} não pode ser negativa.")
    if unit in INDIVISIBLE_UNITS and int_milli % 1000 != 0:
        raise ValidationError(
            f"Unidade '{unit}' é indivisível e aceita apenas quantidades inteiras."
        )
    return int_milli


def to_milli(
    value: Decimal | int | str,
    unit: str,
    *,
    allow_zero: bool = False,
    allow_negative: bool = False,
    field_name: str = "quantidade",
) -> int:
    """Converte quantidade decimal na unidade cadastrada para milésimos inteiros."""
    if unit not in ALLOWED_UNITS:
        raise ValidationError(f"Unidade inválida: {unit!r}. Use uma de {ALLOWED_UNITS}.")
    dec_value = parse_decimal(value, field_name)
    if unit in INDIVISIBLE_UNITS and dec_value != dec_value.to_integral_value():
        raise ValidationError(
            f"Unidade '{unit}' é indivisível e aceita apenas quantidades inteiras."
        )
    scaled = dec_value * _THOUSAND
    if scaled != scaled.to_integral_value():
        raise ValidationError(f"{field_name} aceita no máximo 3 casas decimais.")
    return validate_qty_milli(
        int(scaled),
        unit,
        allow_zero=allow_zero,
        allow_negative=allow_negative,
        field_name=field_name,
    )


def parse_iso_date(value: str, field_name: str = "data") -> date:
    """Valida e converte uma data no formato estrito ISO 8601 (YYYY-MM-DD)."""
    if not isinstance(value, str) or not _ISO_DATE_RE.match(value):
        raise ValidationError(f"{field_name} deve estar no formato YYYY-MM-DD.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"{field_name} inválida: {value!r}.") from exc


def format_date_br(value: str | date) -> str:
    """Formata data ISO ou objeto date como dd/mm/aaaa."""
    parsed = parse_iso_date(value) if isinstance(value, str) else value
    if not isinstance(parsed, date):
        raise ValidationError("Data deve ser string YYYY-MM-DD ou objeto date.")
    return parsed.strftime("%d/%m/%Y")


def utc_now_iso() -> str:
    """Retorna o instante atual em UTC no formato ISO 8601."""
    return datetime.now(UTC).isoformat()
