"""Testes unitários de transições de etapas, atrasos e elegibilidade financeira."""

from __future__ import annotations

from datetime import date

import pytest

from domain.production import (
    can_record_receipt,
    can_record_refund,
    is_order_overdue,
    validate_stage_transition,
)
from domain.validation import ValidationError


def test_valid_transitions_happy_path_and_skip_reopen_cancel() -> None:
    assert validate_stage_transition("orcamento", "confirmado").kind == "confirm"
    assert validate_stage_transition("orcamento", "cancelado").kind == "cancel"
    assert validate_stage_transition("confirmado", "modelagem").kind == "advance"
    assert validate_stage_transition("modelagem", "impressao").kind == "advance"
    assert validate_stage_transition("impressao", "pintura_acabamento").kind == "advance"
    assert validate_stage_transition("pintura_acabamento", "embalagem").kind == "advance"
    assert validate_stage_transition("embalagem", "pronto").kind == "advance"
    assert validate_stage_transition("pronto", "entregue").kind == "advance"

    skipped = validate_stage_transition("confirmado", "impressao", "Cliente enviou arquivo STL")
    assert skipped.kind == "skip"
    assert skipped.reason == "Cliente enviou arquivo STL"

    reopened = validate_stage_transition("pronto", "pintura_acabamento", "Retoque no acabamento")
    assert reopened.kind == "reopen"

    reopened_delivered = validate_stage_transition("entregue", "pronto", "Ajuste pós-entrega")
    assert reopened_delivered.kind == "reopen"

    cancelled = validate_stage_transition("impressao", "cancelado", "Desistência do cliente")
    assert cancelled.kind == "cancel"


@pytest.mark.parametrize(
    ("from_stage", "to_stage", "reason"),
    [
        ("confirmado", "impressao", ""),  # pulo sem justificativa
        ("confirmado", "impressao", "   "),
        ("pronto", "impressao", ""),  # retorno sem justificativa
        ("entregue", "pronto", ""),  # reabertura sem justificativa
        ("orcamento", "impressao", "apressar"),  # orçamento não pula confirmação
        ("entregue", "cancelado", "estorno"),  # entregue não pode cancelar na V1
        ("entregue", "orcamento", "erro"),
        ("confirmado", "orcamento", "voltar"),  # confirmado não volta a orçamento
        ("cancelado", "confirmado", "retomar"),  # cancelado não muda etapa
        ("confirmado", "confirmado", ""),
        ("invalido", "confirmado", ""),
    ],
)
def test_invalid_transitions_are_rejected(from_stage: str, to_stage: str, reason: str) -> None:
    with pytest.raises(ValidationError):
        validate_stage_transition(from_stage, to_stage, reason)


def test_is_order_overdue_rules() -> None:
    ref = date(2026, 12, 21)
    assert is_order_overdue("confirmado", "2026-12-20", ref) is True
    assert is_order_overdue("pronto", "2026-12-20", ref) is True
    assert is_order_overdue("confirmado", "2026-12-21", ref) is False
    assert is_order_overdue("confirmado", None, ref) is False
    assert is_order_overdue("orcamento", "2026-12-01", ref) is False
    assert is_order_overdue("entregue", "2026-12-01", ref) is False
    assert is_order_overdue("cancelado", "2026-12-01", ref) is False


def test_financial_eligibility_by_stage() -> None:
    assert can_record_receipt("orcamento") is False
    assert can_record_receipt("cancelado") is False
    assert can_record_receipt("confirmado") is True
    assert can_record_receipt("impressao") is True
    assert can_record_receipt("entregue") is True

    assert can_record_refund("orcamento") is False
    assert can_record_refund("confirmado") is True
    assert can_record_refund("entregue") is True
    assert can_record_refund("cancelado") is True
