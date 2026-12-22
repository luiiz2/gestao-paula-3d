"""Regras puras de etapas de produção, atrasos e elegibilidade financeira."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from domain.validation import ValidationError, parse_iso_date

PRODUCTION_PIPELINE: tuple[str, ...] = (
    "orcamento",
    "confirmado",
    "modelagem",
    "impressao",
    "pintura_acabamento",
    "embalagem",
    "pronto",
    "entregue",
)
CANCELLED_STAGE = "cancelado"
ALL_STAGES: tuple[str, ...] = (*PRODUCTION_PIPELINE, CANCELLED_STAGE)
CONFIRMED_STAGES: frozenset[str] = frozenset(PRODUCTION_PIPELINE[1:])
ACTIVE_PRODUCTION_STAGES: frozenset[str] = frozenset(PRODUCTION_PIPELINE[1:-1])

STAGE_LABELS_PT: dict[str, str] = {
    "orcamento": "Orçamento",
    "confirmado": "Confirmado",
    "modelagem": "Modelagem",
    "impressao": "Impressão",
    "pintura_acabamento": "Pintura/acabamento",
    "embalagem": "Embalagem",
    "pronto": "Pronto",
    "entregue": "Entregue",
    "cancelado": "Cancelado",
}

_PIPELINE_INDEX: dict[str, int] = {stage: idx for idx, stage in enumerate(PRODUCTION_PIPELINE)}


@dataclass(frozen=True)
class StageTransition:
    """Representa uma transição validada entre etapas de um pedido."""

    from_stage: str
    to_stage: str
    kind: str  # 'confirm' | 'advance' | 'skip' | 'reopen' | 'cancel'
    reason: str


def _validate_stage(stage: str, label: str) -> str:
    if stage not in ALL_STAGES:
        raise ValidationError(f"{label} inválida: {stage!r}.")
    return stage


def _require_reason(reason: str, description: str) -> str:
    cleaned = reason.strip() if isinstance(reason, str) else ""
    if not cleaned:
        raise ValidationError(f"Justificativa obrigatória para {description}.")
    return cleaned


def validate_stage_transition(
    from_stage: str,
    to_stage: str,
    reason: str = "",
) -> StageTransition:
    """Valida se a mudança de etapa respeita as regras operacionais da V1."""
    origin = _validate_stage(from_stage, "Etapa de origem")
    target = _validate_stage(to_stage, "Etapa de destino")
    cleaned_reason = reason.strip() if isinstance(reason, str) else ""

    if origin == target:
        raise ValidationError("A etapa de destino deve ser diferente da etapa atual.")

    if origin == CANCELLED_STAGE:
        raise ValidationError("Pedidos cancelados não podem mudar de etapa.")

    if origin == "orcamento":
        if target == "confirmado":
            return StageTransition(origin, target, kind="confirm", reason=cleaned_reason)
        if target == CANCELLED_STAGE:
            return StageTransition(origin, target, kind="cancel", reason=cleaned_reason)
        raise ValidationError("Um orçamento só pode ser confirmado ou cancelado.")

    if origin == "entregue":
        if target == CANCELLED_STAGE:
            raise ValidationError("Pedidos entregues não podem ser cancelados na V1.")
        if target == "orcamento":
            raise ValidationError("Pedidos entregues não podem retornar para orçamento.")
        reopen_reason = _require_reason(cleaned_reason, "reabrir um pedido entregue")
        return StageTransition(origin, target, kind="reopen", reason=reopen_reason)

    # Origem está entre confirmado e pronto
    if target == "orcamento":
        raise ValidationError("Pedidos confirmados não podem retornar para orçamento.")
    if target == CANCELLED_STAGE:
        return StageTransition(origin, target, kind="cancel", reason=cleaned_reason)

    origin_idx = _PIPELINE_INDEX[origin]
    target_idx = _PIPELINE_INDEX[target]

    if target_idx == origin_idx + 1:
        return StageTransition(origin, target, kind="advance", reason=cleaned_reason)
    if target_idx > origin_idx + 1:
        skip_reason = _require_reason(cleaned_reason, "pular etapas de produção")
        return StageTransition(origin, target, kind="skip", reason=skip_reason)

    reopen_reason = _require_reason(cleaned_reason, "retornar/reabrir uma etapa")
    return StageTransition(origin, target, kind="reopen", reason=reopen_reason)


def is_order_overdue(
    current_stage: str,
    due_on: str | None,
    reference_date: date,
) -> bool:
    """Indica atraso para pedido confirmado não entregue/cancelado com prazo vencido."""
    stage = _validate_stage(current_stage, "Etapa")
    if stage not in ACTIVE_PRODUCTION_STAGES or due_on is None:
        return False
    due_date = parse_iso_date(due_on, "prazo")
    return due_date < reference_date


def can_record_receipt(current_stage: str) -> bool:
    """Recebimentos exigem pedido em estágio confirmado ou posterior (não cancelado)."""
    stage = _validate_stage(current_stage, "Etapa")
    return stage in CONFIRMED_STAGES


def can_record_refund(current_stage: str) -> bool:
    """Estornos são permitidos em pedidos confirmados ou cancelados (com valor retido)."""
    stage = _validate_stage(current_stage, "Etapa")
    return stage in CONFIRMED_STAGES or stage == CANCELLED_STAGE
