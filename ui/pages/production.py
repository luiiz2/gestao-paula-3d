"""Página Produção: fila ordenada por prazo, transições auditadas e atrasos."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from application.services.orders import change_stage, get_order_detail, list_orders
from domain.production import ACTIVE_PRODUCTION_STAGES, ALL_STAGES, validate_stage_transition
from domain.validation import ValidationError
from infrastructure.config import AppPaths
from ui.formatters import format_opt_date_br, format_stage, set_flash_success, show_error


def render(paths: AppPaths) -> None:
    st.title("Produção")
    st.caption(
        "Fluxo: Confirmado → Modelagem → Impressão → Pintura/acabamento → "
        "Embalagem → Pronto → Entregue. Pular ou reabrir etapas exige justificativa."
    )

    col_f1, col_f2 = st.columns([3, 1])
    default_stages = [s for s in ALL_STAGES if s in ACTIVE_PRODUCTION_STAGES]
    stage_filter = col_f1.multiselect(
        "Etapas exibidas",
        list(ALL_STAGES),
        default=default_stages,
        format_func=format_stage,
        key="prod_stage_filter",
    )
    only_overdue = col_f2.checkbox("Somente atrasados", value=False, key="prod_only_overdue")

    today = date.today()
    today_iso = today.isoformat()
    orders = list_orders(
        paths.db_path,
        stages=stage_filter or None,
        order_by_due=True,
    )
    if only_overdue:
        orders = [
            o
            for o in orders
            if o.current_stage in ACTIVE_PRODUCTION_STAGES
            and o.due_on is not None
            and o.due_on < today_iso
        ]

    if not orders:
        st.info("Nenhum pedido encontrado para os filtros selecionados.")
        return

    df_queue = pd.DataFrame(
        [
            {
                "Pedido": f"#{o.id}",
                "Cliente": o.customer_name,
                "Etapa": format_stage(o.current_stage),
                "Prazo": format_opt_date_br(o.due_on),
                "Situação": (
                    "ATRASADO"
                    if (
                        o.current_stage in ACTIVE_PRODUCTION_STAGES
                        and o.due_on is not None
                        and o.due_on < today_iso
                    )
                    else "Em dia"
                ),
                "Itens": o.item_count,
                "Observações": o.notes,
            }
            for o in orders
        ]
    )
    st.dataframe(df_queue, hide_index=True)

    st.divider()
    st.subheader("Atualizar etapa")
    options = {
        f"#{o.id} — {o.customer_name} (atual: {format_stage(o.current_stage)})": o
        for o in orders
    }
    selected_label = st.selectbox("Selecione o pedido", list(options.keys()), key="prod_sel")
    selected = options[selected_label]

    target_choices = [s for s in ALL_STAGES if s != selected.current_stage]
    target_stage = st.selectbox(
        "Nova etapa",
        target_choices,
        format_func=format_stage,
        key=f"prod_target_{selected.id}",
    )

    # Aviso dinâmico sobre exigência de justificativa
    needs_reason = False
    try:
        validate_stage_transition(selected.current_stage, target_stage, reason="")
    except ValidationError as exc:
        if "Justificativa" in str(exc):
            needs_reason = True
            st.warning(str(exc))
        else:
            st.info(str(exc))

    reason = st.text_input(
        "Justificativa / observação" + (" *" if needs_reason else ""),
        key=f"prod_reason_{selected.id}",
    )
    conf_date = None
    if selected.current_stage == "orcamento" and target_stage == "confirmado":
        conf_date = st.date_input(
            "Data de confirmação",
            value=today,
            format="DD/MM/YYYY",
            key=f"prod_conf_{selected.id}",
        )

    if st.button("Registrar mudança de etapa", type="primary"):
        try:
            change_stage(
                paths.db_path,
                selected.id,
                to_stage=target_stage,
                reason=reason,
                confirmed_on=conf_date.isoformat() if conf_date else None,
            )
            set_flash_success(f"Pedido #{selected.id} movido para {format_stage(target_stage)}.")
            st.rerun()
        except Exception as exc:
            show_error(exc)

    detail = get_order_detail(paths.db_path, selected.id)
    st.subheader(f"Histórico de etapas — Pedido #{selected.id}")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Data/hora (UTC)": ev.changed_at[:19].replace("T", " "),
                    "De": format_stage(ev.from_stage) if ev.from_stage else "—",
                    "Para": format_stage(ev.to_stage),
                    "Observação/justificativa": ev.reason,
                }
                for ev in detail.stage_events
            ]
        ),
        hide_index=True,
    )
