"""Serviço de aplicação para cadastro, busca e arquivamento de clientes."""

from __future__ import annotations

from pathlib import Path

from domain.validation import ValidationError, utc_now_iso
from infrastructure.db import connection_scope, transaction
from infrastructure.logging_config import log_operation
from infrastructure.repositories.customers import (
    CustomerRecord,
    get_customer_by_id,
    insert_customer,
    list_customers_rows,
    set_customer_active,
    update_customer_row,
)


def _normalize_customer_fields(
    *,
    name: str,
    phone: str | None,
    notes: str,
) -> tuple[str, str | None, str]:
    cleaned_name = name.strip() if isinstance(name, str) else ""
    if not cleaned_name:
        raise ValidationError("O nome do cliente é obrigatório.")
    cleaned_phone = phone.strip() if isinstance(phone, str) else ""
    normalized_phone = cleaned_phone or None
    cleaned_notes = notes.strip() if isinstance(notes, str) else ""
    return cleaned_name, normalized_phone, cleaned_notes


def create_customer(
    db_path: Path,
    *,
    name: str,
    phone: str | None = None,
    notes: str = "",
) -> CustomerRecord:
    cleaned_name, normalized_phone, cleaned_notes = _normalize_customer_fields(
        name=name,
        phone=phone,
        notes=notes,
    )
    now_iso = utc_now_iso()
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        customer_id = insert_customer(
            conn,
            name=cleaned_name,
            phone=normalized_phone,
            notes=cleaned_notes,
            created_at=now_iso,
        )
        record = get_customer_by_id(conn, customer_id)
    assert record is not None
    log_operation("customer_created", customer_id=record.id)
    return record


def update_customer(
    db_path: Path,
    customer_id: int,
    *,
    name: str,
    phone: str | None = None,
    notes: str = "",
) -> CustomerRecord:
    cleaned_name, normalized_phone, cleaned_notes = _normalize_customer_fields(
        name=name,
        phone=phone,
        notes=notes,
    )
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        updated = update_customer_row(
            conn,
            customer_id,
            name=cleaned_name,
            phone=normalized_phone,
            notes=cleaned_notes,
        )
        if not updated:
            raise ValidationError(f"Cliente #{customer_id} não encontrado.")
        record = get_customer_by_id(conn, customer_id)
    assert record is not None
    log_operation("customer_updated", customer_id=record.id)
    return record


def archive_customer(db_path: Path, customer_id: int) -> CustomerRecord:
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        updated = set_customer_active(conn, customer_id, active=False)
        if not updated:
            raise ValidationError(f"Cliente #{customer_id} não encontrado.")
        record = get_customer_by_id(conn, customer_id)
    assert record is not None
    log_operation("customer_archived", customer_id=record.id)
    return record


def reactivate_customer(db_path: Path, customer_id: int) -> CustomerRecord:
    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        updated = set_customer_active(conn, customer_id, active=True)
        if not updated:
            raise ValidationError(f"Cliente #{customer_id} não encontrado.")
        record = get_customer_by_id(conn, customer_id)
    assert record is not None
    log_operation("customer_reactivated", customer_id=record.id)
    return record


def get_customer(db_path: Path, customer_id: int) -> CustomerRecord | None:
    with connection_scope(db_path) as conn:
        return get_customer_by_id(conn, customer_id)


def list_customers(
    db_path: Path,
    *,
    query: str = "",
    include_archived: bool = False,
) -> list[CustomerRecord]:
    with connection_scope(db_path) as conn:
        return list_customers_rows(conn, query=query, include_archived=include_archived)
