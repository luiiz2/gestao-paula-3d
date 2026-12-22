"""Página Financeiro: pagamentos parciais, estornos, despesas e conciliação."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from application.services.admin import get_expense_categories, get_payment_methods
from application.services.finance import (
    add_expense,
    get_order_financial_summary,
    list_expenses,
    list_payments,
    record_payment,
    record_refund,
)
from application.services.orders import list_orders
from domain.production import can_record_receipt, can_record_refund
from domain.validation import format_cents_brl, parse_brl_to_cents
from infrastructure.config import AppPaths
from ui.formatters import format_opt_date_br, format_stage, set_flash_success, show_error


def render(paths: AppPaths) -> None:
    st.title("Financeiro")
    st.caption(
        "Regime de caixa: recebimentos líquidos − despesas pagas pela data do movimento. "
        "Recebimentos exigem pedido confirmado; cancelados bloqueiam entrada e permitem estorno."
    )

    tab_pay, tab_exp, tab_conc = st.tabs(
        ["Pagamentos e estornos", "Despesas", "Conciliação de cancelados"]
    )
    methods = get_payment_methods(paths.db_path)
    categories = get_expense_categories(paths.db_path)
    all_orders = list_orders(paths.db_path)

    with tab_pay:
        if not all_orders:
            st.info("Nenhum pedido cadastrado ainda.")
        else:
            ord_map = {
                f"#{o.id} — {o.customer_name} ({format_stage(o.current_stage)})": o.id
                for o in all_orders
            }
            chosen = st.selectbox("Selecione o pedido", list(ord_map.keys()), key="fin_ord_sel")
            order_id = ord_map[chosen]
            summary = get_order_financial_summary(paths.db_path, order_id)

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Etapa", format_stage(summary.current_stage))
            c2.metric("Valor acordado", format_cents_brl(summary.order_total_cents))
            c3.metric("Recebido líquido", format_cents_brl(summary.net_received_cents))
            if summary.current_stage == "cancelado":
                c4.metric(
                    "Retido p/ conciliação",
                    format_cents_brl(summary.retained_reconciliation_cents),
                )
            else:
                c4.metric("Saldo a receber", format_cents_brl(summary.receivable_cents))

            col_rec, col_ref = st.columns(2)
            with col_rec:
                st.subheader("Registrar recebimento")
                can_rec = can_record_receipt(summary.current_stage) and summary.receivable_cents > 0
                if not can_record_receipt(summary.current_stage):
                    st.info("Etapa atual bloqueia novos recebimentos.")
                elif summary.receivable_cents == 0:
                    st.info("Pedido já está quitado.")
                with st.form(f"form_receipt_{order_id}"):
                    rec_val = st.text_input("Valor (R$) *", value="0,00")
                    rec_method = st.selectbox("Método", methods)
                    rec_date = st.date_input("Data", value=date.today(), format="DD/MM/YYYY")
                    rec_notes = st.text_input("Observação (opcional)")
                    rec_btn = st.form_submit_button(
                        "Registrar recebimento",
                        type="primary",
                        disabled=not can_rec,
                    )
                if rec_btn:
                    try:
                        cents = parse_brl_to_cents(rec_val, field_name="valor do recebimento")
                        record_payment(
                            paths.db_path,
                            order_id=order_id,
                            amount_cents=cents,
                            method=rec_method,
                            occurred_on=rec_date.isoformat(),
                            notes=rec_notes,
                        )
                        set_flash_success("Recebimento registrado.")
                        st.rerun()
                    except Exception as exc:
                        show_error(exc)

            with col_ref:
                st.subheader("Registrar estorno")
                can_ref = (
                    can_record_refund(summary.current_stage) and summary.net_received_cents > 0
                )
                if not can_ref:
                    st.info("Não há saldo líquido recebido elegível para estorno.")
                with st.form(f"form_refund_{order_id}"):
                    ref_val = st.text_input("Valor do estorno (R$) *", value="0,00")
                    ref_method = st.selectbox("Método", methods)
                    ref_date = st.date_input("Data", value=date.today(), format="DD/MM/YYYY")
                    ref_notes = st.text_input("Motivo / observação (opcional)")
                    ref_btn = st.form_submit_button(
                        "Registrar estorno",
                        disabled=not can_ref,
                    )
                if ref_btn:
                    try:
                        cents = parse_brl_to_cents(ref_val, field_name="valor do estorno")
                        record_refund(
                            paths.db_path,
                            order_id=order_id,
                            amount_cents=cents,
                            method=ref_method,
                            occurred_on=ref_date.isoformat(),
                            notes=ref_notes,
                        )
                        set_flash_success("Estorno registrado.")
                        st.rerun()
                    except Exception as exc:
                        show_error(exc)

            st.subheader(f"Movimentações do pedido #{order_id}")
            order_payments = list_payments(paths.db_path, order_id=order_id)
            if order_payments:
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "ID": p.id,
                                "Data": format_opt_date_br(p.occurred_on),
                                "Tipo": "Recebimento" if p.kind == "receipt" else "Estorno",
                                "Valor": format_cents_brl(
                                    p.amount_cents if p.kind == "receipt" else -p.amount_cents
                                ),
                                "Método": p.method,
                                "Observações": p.notes,
                            }
                            for p in order_payments
                        ]
                    ),
                    hide_index=True,
                )
            else:
                st.info("Nenhum pagamento ou estorno registrado para este pedido.")

    with tab_exp:
        st.subheader("Nova despesa paga")
        order_opts: dict[str, int | None] = {"(Despesa geral, sem pedido)": None}
        for o in all_orders:
            order_opts[f"#{o.id} — {o.customer_name}"] = o.id

        with st.form("form_new_expense", clear_on_submit=True):
            ce1, ce2, ce3 = st.columns([2, 1, 1])
            exp_desc = ce1.text_input("Descrição *")
            exp_cat = ce2.selectbox("Categoria *", categories)
            exp_val = ce3.text_input("Valor (R$) *", value="0,00")
            ce4, ce5 = st.columns([1, 2])
            exp_date = ce4.date_input(
                "Data de pagamento *",
                value=date.today(),
                format="DD/MM/YYYY",
            )
            exp_order_label = ce5.selectbox("Vincular a pedido (opcional)", list(order_opts.keys()))
            exp_notes = st.text_input("Observações (opcional)")
            exp_btn = st.form_submit_button("Registrar despesa", type="primary")
        if exp_btn:
            try:
                cents = parse_brl_to_cents(exp_val, field_name="valor da despesa")
                add_expense(
                    paths.db_path,
                    category=exp_cat,
                    description=exp_desc,
                    amount_cents=cents,
                    paid_on=exp_date.isoformat(),
                    order_id=order_opts[exp_order_label],
                    notes=exp_notes,
                )
                set_flash_success("Despesa registrada.")
                st.rerun()
            except Exception as exc:
                show_error(exc)

        st.divider()
        st.subheader("Despesas registradas")
        expenses = list_expenses(paths.db_path)
        if not expenses:
            st.info("Nenhuma despesa registrada.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "ID": e.id,
                            "Data": format_opt_date_br(e.paid_on),
                            "Categoria": e.category,
                            "Descrição": e.description,
                            "Valor": format_cents_brl(e.amount_cents),
                            "Pedido": f"#{e.order_id}" if e.order_id else "—",
                            "Observações": e.notes,
                        }
                        for e in expenses
                    ]
                ),
                hide_index=True,
            )

    with tab_conc:
        st.subheader("Pedidos cancelados com valor retido")
        st.caption(
            "Estes valores não entram no saldo a receber. Use a aba 'Pagamentos e estornos' "
            "para registrar estornos explícitos até zerar cada pendência."
        )
        retained = [
            o for o in list_orders(paths.db_path, stages=["cancelado"]) if o.net_received_cents > 0
        ]
        if not retained:
            st.success("Nenhum pedido cancelado possui saldo retido pendente.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Pedido": f"#{o.id}",
                            "Cliente": o.customer_name,
                            "Data confirmação": format_opt_date_br(o.confirmed_on),
                            "Total original": format_cents_brl(o.order_total_cents),
                            "Valor retido": format_cents_brl(o.net_received_cents),
                        }
                        for o in retained
                    ]
                ),
                hide_index=True,
            )
