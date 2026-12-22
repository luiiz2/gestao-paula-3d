"""Utilitários de formatação pt-BR e helpers de UI (sem regras de negócio)."""

from __future__ import annotations

from decimal import Decimal

import streamlit as st

from domain.production import STAGE_LABELS_PT
from domain.validation import ValidationError, format_cents_brl, format_date_br

COST_UNIT_LABELS: dict[str, str] = {
    "g": "R$/kg",
    "ml": "R$/L",
    "un": "R$/un",
}

MOVEMENT_KIND_LABELS: dict[str, str] = {
    "entrada": "Entrada",
    "consumo": "Consumo",
    "perda": "Perda",
    "ajuste": "Ajuste",
}


def format_stage(stage: str) -> str:
    return STAGE_LABELS_PT.get(stage, stage)


def format_opt_date_br(value: str | None) -> str:
    return format_date_br(value) if value else "—"


def format_margin_pct(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2f}%".replace(".", ",")


def format_qty_milli(milli: int, unit: str) -> str:
    dec = Decimal(milli) / Decimal("1000")
    if unit == "un":
        return f"{int(dec)} un"
    text = f"{dec:,.3f}".rstrip("0").rstrip(".")
    text = text.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{text} {unit}"


def format_cost_ref(cents: int | None, unit: str) -> str:
    if cents is None:
        return "—"
    label = COST_UNIT_LABELS.get(unit, "")
    return f"{format_cents_brl(cents)} ({label})"


def show_error(exc: Exception) -> None:
    if isinstance(exc, (ValidationError, FileNotFoundError)):
        st.error(str(exc))
    else:
        st.error(f"Operação não concluída: {exc}")


def set_flash_success(message: str) -> None:
    st.session_state["paula3d_flash_success"] = message


def show_flash_success() -> None:
    message = st.session_state.pop("paula3d_flash_success", None)
    if message:
        st.success(message)
