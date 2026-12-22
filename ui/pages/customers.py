"""Página Clientes: cadastro, busca, edição, arquivamento lógico e histórico."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from application.services.customers import (
    archive_customer,
    create_customer,
    list_customers,
    reactivate_customer,
    update_customer,
)
from application.services.orders import list_orders
from domain.validation import format_cents_brl
from infrastructure.config import AppPaths
from ui.formatters import format_opt_date_br, format_stage, set_flash_success, show_error


def render(paths: AppPaths) -> None:
    st.title("Clientes")
    st.caption("Arquivamento lógico preserva todo o histórico de pedidos.")

    tab_list, tab_new = st.tabs(["Clientes cadastrados", "Novo cliente"])

    with tab_new:
        with st.form("form_new_customer", clear_on_submit=True):
            name = st.text_input("Nome *", max_chars=120, key="new_cust_name")
            phone = st.text_input("Telefone (opcional)", max_chars=40)
            notes = st.text_area("Observações (opcional)", height=80)
            submitted = st.form_submit_button("Cadastrar cliente", type="primary")
        if submitted:
            try:
                record = create_customer(paths.db_path, name=name, phone=phone, notes=notes)
                st.success(f"Cliente #{record.id} ({record.name}) cadastrado com sucesso.")
            except Exception as exc:
                show_error(exc)

    with tab_list:
        col_search, col_arch = st.columns([3, 1])
        search = col_search.text_input("Buscar por nome, telefone ou observação", key="cust_search")
        include_archived = col_arch.checkbox("Mostrar arquivados", value=False, key="cust_arch")

        customers = list_customers(
            paths.db_path,
            query=search,
            include_archived=include_archived,
        )
        if not customers:
            st.info("Nenhum cliente encontrado para os filtros informados.")
            return

        df_customers = pd.DataFrame(
            [
                {
                    "ID": c.id,
                    "Nome": c.name,
                    "Telefone": c.phone or "—",
                    "Status": "Ativo" if c.active else "Arquivado",
                    "Observações": c.notes,
                }
                for c in customers
            ]
        )
        st.dataframe(df_customers, hide_index=True)

        st.divider()
        st.subheader("Editar ou arquivar cliente")
        options = {
            f"#{c.id} — {c.name} ({'Ativo' if c.active else 'Arquivado'})": c
            for c in customers
        }
        selected_label = st.selectbox("Selecione o cliente", list(options.keys()), key="cust_sel")
        selected = options[selected_label]

        with st.form(f"form_edit_customer_{selected.id}"):
            edit_name = st.text_input("Nome *", value=selected.name)
            edit_phone = st.text_input("Telefone", value=selected.phone or "")
            edit_notes = st.text_area("Observações", value=selected.notes, height=80)
            save_clicked = st.form_submit_button("Salvar alterações")
        if save_clicked:
            try:
                updated = update_customer(
                    paths.db_path,
                    selected.id,
                    name=edit_name,
                    phone=edit_phone,
                    notes=edit_notes,
                )
                set_flash_success(f"Dados de {updated.name} atualizados.")
                st.rerun()
            except Exception as exc:
                show_error(exc)

        col_act1, col_act2 = st.columns([2, 1])
        if selected.active:
            confirm_archive = col_act1.checkbox(
                "Confirmo o arquivamento deste cliente (não apagará pedidos existentes).",
                key=f"confirm_arch_cust_{selected.id}",
            )
            if col_act2.button("Arquivar cliente", disabled=not confirm_archive):
                try:
                    archive_customer(paths.db_path, selected.id)
                    set_flash_success("Cliente arquivado.")
                    st.rerun()
                except Exception as exc:
                    show_error(exc)
        else:
            if col_act2.button("Reativar cliente"):
                try:
                    reactivate_customer(paths.db_path, selected.id)
                    set_flash_success("Cliente reativado.")
                    st.rerun()
                except Exception as exc:
                    show_error(exc)

        st.subheader("Histórico de pedidos do cliente")
        orders = list_orders(paths.db_path, customer_id=selected.id)
        if orders:
            df_orders = pd.DataFrame(
                [
                    {
                        "Pedido": f"#{o.id}",
                        "Etapa": format_stage(o.current_stage),
                        "Orçamento": format_opt_date_br(o.ordered_on),
                        "Confirmação": format_opt_date_br(o.confirmed_on),
                        "Prazo": format_opt_date_br(o.due_on),
                        "Total": format_cents_brl(o.order_total_cents),
                        "Recebido líq.": format_cents_brl(o.net_received_cents),
                    }
                    for o in orders
                ]
            )
            st.dataframe(df_orders, hide_index=True)
        else:
            st.info("Este cliente ainda não possui pedidos.")
