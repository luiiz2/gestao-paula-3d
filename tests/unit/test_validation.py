"""Testes unitários de validação, conversão numérica, datas e pureza do domínio."""

from __future__ import annotations

import ast
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from domain.validation import (
    ValidationError,
    format_cents_brl,
    format_date_br,
    parse_brl_to_cents,
    parse_iso_date,
    to_milli,
    validate_qty_milli,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("cents", "expected"),
    [
        (0, "R$ 0,00"),
        (4348, "R$ 43,48"),
        (-1050, "-R$ 10,50"),
        (123456, "R$ 1.234,56"),
        (100000000, "R$ 1.000.000,00"),
    ],
)
def test_format_cents_brl(cents: int, expected: str) -> None:
    assert format_cents_brl(cents) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("43,48", 4348),
        ("1.234,56", 123456),
        ("10.005", 1001),  # ROUND_HALF_UP
        (Decimal("19.995"), 2000),
        (100, 10000),
    ],
)
def test_parse_brl_to_cents(raw: Decimal | int | str, expected: int) -> None:
    assert parse_brl_to_cents(raw) == expected


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity", "-1,00", "", "abc", True])
def test_parse_brl_to_cents_rejects_invalid(raw: object) -> None:
    with pytest.raises(ValidationError):
        parse_brl_to_cents(raw)  # type: ignore[arg-type]


def test_parse_brl_to_cents_allows_negative_when_requested() -> None:
    assert parse_brl_to_cents("-10,50", allow_negative=True) == -1050


def test_to_milli_units() -> None:
    assert to_milli("80", "g") == 80_000
    assert to_milli("1,25", "ml") == 1_250
    assert to_milli("2", "un") == 2_000
    assert to_milli("0", "g", allow_zero=True) == 0
    assert to_milli("-5", "g", allow_negative=True) == -5_000


def test_to_milli_rejects_fractional_indivisible_unit() -> None:
    with pytest.raises(ValidationError, match="indivisível"):
        to_milli("1.5", "un")
    with pytest.raises(ValidationError, match="indivisível"):
        validate_qty_milli(1500, "un")


def test_to_milli_rejects_invalid_unit_and_excess_precision() -> None:
    with pytest.raises(ValidationError, match="Unidade inválida"):
        to_milli("1", "kg")
    with pytest.raises(ValidationError, match="3 casas decimais"):
        to_milli("1.1234", "g")


def test_date_parsing_and_formatting() -> None:
    assert parse_iso_date("2026-12-21") == date(2026, 12, 21)
    assert format_date_br("2026-12-21") == "21/12/2026"
    assert format_date_br(date(2026, 1, 5)) == "05/01/2026"

    for invalid in ("2026-02-30", "21/12/2026", "2026-1-5", ""):
        with pytest.raises(ValidationError):
            parse_iso_date(invalid)


def test_domain_has_no_streamlit_or_sqlite_imports() -> None:
    forbidden = {"streamlit", "sqlite3"}
    domain_dir = REPO_ROOT / "domain"
    py_files = sorted(domain_dir.glob("*.py"))
    assert py_files

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden, f"{py_file.name} importa {root!r}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden, f"{py_file.name} importa {root!r}"
