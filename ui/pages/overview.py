"""Página Visão geral: indicadores reconciliados por data-base e alertas operacionais."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from application.services.materials import list_materials_with_balances
from application.services.orders import list_orders, list_overdue
from domain.validation import format_cents_brl
from infrastructure.config import AppPaths
from reporting.metrics import build_dashboard
from ui.formatters import (
    format_margin_pct,
    format_opt_date_br,
    format_qty_milli,
    format_stage,
    show_error,
)


def render(paths: AppPaths) -> None:
    st.title("Visão geral")
    st.caption("Indicadores reconciliados com datas-base explícitas · uso local (127.0.0.1)")

    with st.expander("Filtro de período", expanded=False):
        all_periods = st.checkbox("Todos os períodos", value=True, key="overview_all_periods")
        today = date.today()
        default_start = today.replace(day=1)
        col_a, col_b = st.columns(2)
        start_input = col_a.date_input(
            "Data inicial",
            value=default_start,
            format="DD/MM/YYYY",
            disabled=all_periods,
            key="overview_start_date",
        )
        end_input = col_b.date_input(
            "Data final",
            value=today,
            format="DD/MM/YYYY",
            disabled=all_periods,
            key="overview_end_date",
        )

    start_iso = None if all_periods else start_input.isoformat()
    end_iso = None if all_periods else end_input.isoformat()

    try:
        metrics = build_dashboard(
            paths.db_path,
            start_date=start_iso,
            end_date=end_iso,
            reference_date=date.today(),
        )
    except Exception as exc:
        show_error(exc)
        return

    st.subheader("Pedidos confirmados no período")
    st.caption(
        "Data-base: **data de confirmação (`confirmed_on`)**. Exclui orçamentos em aberto e "
        "pedidos cancelados. Contribuição e margem são **estimativas** da fotografia do orçamento."
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Pedidos confirmados", str(metrics.confirmed_orders_count))
    c2.metric("Valor contratado", format_cents_brl(metrics.contracted_cents))
    c3.metric(
        "Contribuição estimada",
        format_cents_brl(metrics.estimated_contribution_cents),
    )
    c4.metric("Margem estimada", format_margin_pct(metrics.estimated_margin_pct))

    st.subheader("Fluxo de caixa no período")
    st.caption(
        "Data-base: **data da movimentação (`occurred_on` / `paid_on`)**. "
        "Consumo de estoque não gera nova despesa de caixa."
    )
    f1, f2, f3, f4 = st.columns(4)
    f1.metric("Recebimentos líquidos", format_cents_brl(metrics.net_receipts_cents))
    f2.metric("Estornos", format_cents_brl(metrics.refunds_cents))
    f3.metric("Despesas pagas", format_cents_brl(metrics.expenses_cents))
    f4.metric("Fluxo de caixa", format_cents_brl(metrics.cash_flow_cents))

    st.subheader("Situação atual (ponto no tempo)")
    s1, s2, s3, s4, s5 = st.columns(5)
    s1.metric("Orçamentos abertos", str(metrics.open_quotes_count))
    s2.metric("Pedidos ativos", str(metrics.active_orders_count))
    s3.metric("Atrasados", str(metrics.overdue_orders_count))
    s4.metric("Saldo a receber", format_cents_brl(metrics.total_receivable_cents))
    s5.metric("Insumos abaixo do mín.", str(metrics.low_stock_materials_count))

    if metrics.cancelled_retained_count > 0:
        st.warning(
            f"Há **{metrics.cancelled_retained_count}** pedido(s) cancelado(s) com valor retido "
            f"totalizando **{format_cents_brl(metrics.cancelled_retained_cents)}** pendente de "
            "conciliação/estorno (separado do saldo a receber)."
        )

    st.divider()
    col_left, col_right = st.columns(2)

    with col_left:
        st.subheader("Pedidos atrasados")
        overdue = list_overdue(paths.db_path, reference_date=date.today())
        if overdue:
            df_overdue = pd.DataFrame(
                [
                    {
                        "Pedido": f"#{o.id}",
                        "Cliente": o.customer_name,
                        "Etapa": format_stage(o.current_stage),
                        "Prazo": format_opt_date_br(o.due_on),
                        "Total": format_cents_brl(o.order_total_cents),
                    }
                    for o in overdue
                ]
            )
            st.dataframe(df_overdue, hide_index=True)
        else:
            st.info("Nenhum pedido atrasado na data de referência.")

    with col_right:
        st.subheader("Materiais no mínimo ou abaixo")
        low_stock = [m for m in list_materials_with_balances(paths.db_path) if m.below_minimum]
        if low_stock:
            df_stock = pd.DataFrame(
                [
                    {
                        "Material": m.name,
                        "Categoria": m.category,
                        "Saldo": format_qty_milli(m.balance_milli, m.unit),
                        "Mínimo": format_qty_milli(m.min_qty_milli, m.unit),
                    }
                    for m in low_stock
                ]
            )
            st.dataframe(df_stock, hide_index=True)
        else:
            st.info("Todos os insumos ativos estão acima do estoque mínimo.")

    if metrics.cancelled_retained_count > 0:
        st.subheader("Cancelados com valor retido")
        cancelled = [
            o
            for o in list_orders(paths.db_path, stages=["cancelado"])
            if o.net_received_cents > 0
        ]
        df_cancel = pd.DataFrame(
            [
                {
                    "Pedido": f"#{o.id}",
                    "Cliente": o.customer_name,
                    "Data confirmação": format_opt_date_br(o.confirmed_on),
                    "Retido": format_cents_brl(o.net_received_cents),
                }
                for o in cancelled
            ]
        )
        st.dataframe(df_cancel, hide_index=True)
