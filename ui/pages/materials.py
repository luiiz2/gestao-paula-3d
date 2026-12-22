"""Página Materiais: cadastro, saldo, compra com despesa opcional e razão de estoque."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from application.services.admin import get_expense_categories
from application.services.materials import (
    archive_material,
    create_material,
    list_materials_with_balances,
    list_movements,
    reactivate_material,
    register_movement,
    register_purchase_entry,
    update_material,
)
from application.services.orders import list_order_items_for_consumption
from domain.validation import ALLOWED_UNITS, parse_brl_to_cents, to_milli
from infrastructure.config import AppPaths
from ui.formatters import (
    COST_UNIT_LABELS,
    MOVEMENT_KIND_LABELS,
    format_cost_ref,
    format_qty_milli,
    set_flash_success,
    show_error,
)


def _cents_to_input_str(cents: int | None) -> str:
    if cents is None:
        return ""
    return f"{cents / 100:.2f}".replace(".", ",")


def _milli_to_input_str(milli: int, unit: str) -> str:
    if unit == "un":
        return str(milli // 1000)
    return f"{milli / 1000:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def render(paths: AppPaths) -> None:
    st.title("Materiais e estoque")
    st.caption(
        "Saldo derivado da razão de movimentações · consumo nunca gera despesa de caixa "
        "automaticamente · unidades: g, ml e un (indivisível)"
    )

    tab_stock, tab_purchase, tab_move, tab_hist, tab_manage = st.tabs(
        [
            "Saldos atuais",
            "Entrada por compra",
            "Consumo, perda e ajuste",
            "Histórico",
            "Cadastro e edição",
        ]
    )

    materials_all = list_materials_with_balances(paths.db_path, include_archived=True)
    materials_active = [m for m in materials_all if m.active]

    with tab_stock:
        include_arch = st.checkbox("Mostrar arquivados", value=False, key="mat_show_arch")
        display_list = materials_all if include_arch else materials_active
        if not display_list:
            st.info("Nenhum material cadastrado ainda. Use a aba 'Cadastro e edição'.")
        else:
            rows = [
                {
                    "ID": m.id,
                    "Material": m.name,
                    "Categoria": m.category,
                    "Unidade": m.unit,
                    "Saldo": format_qty_milli(m.balance_milli, m.unit),
                    "Mínimo": format_qty_milli(m.min_qty_milli, m.unit),
                    "Custo ref.": format_cost_ref(m.reference_unit_cost_cents, m.unit),
                    "Status": (
                        "Arquivado"
                        if not m.active
                        else ("ABAIXO DO MÍN." if m.below_minimum else "OK")
                    ),
                }
                for m in display_list
            ]
            st.dataframe(pd.DataFrame(rows), hide_index=True)

    with tab_purchase:
        if not materials_active:
            st.info("Cadastre um material ativo primeiro.")
        else:
            mat_map = {
                f"{m.name} ({m.unit} · saldo {format_qty_milli(m.balance_milli, m.unit)})": m
                for m in materials_active
            }
            chosen_label = st.selectbox("Material comprado", list(mat_map.keys()), key="pur_mat")
            mat = mat_map[chosen_label]
            cost_label = COST_UNIT_LABELS[mat.unit]
            categories = get_expense_categories(paths.db_path)

            qty_str = st.text_input(
                f"Quantidade comprada ({mat.unit}) *",
                value="1" if mat.unit == "un" else "1000",
                key="pur_qty",
            )
            unit_cost_str = st.text_input(
                f"Custo unitário de referência ({cost_label}, opcional)",
                value=_cents_to_input_str(mat.reference_unit_cost_cents),
                key="pur_unit_cost",
            )
            update_ref = st.checkbox(
                f"Atualizar custo de referência ({cost_label}) no cadastro do material",
                value=False,
                key="pur_upd_ref",
            )
            pur_reason = st.text_input(
                "Observação / fornecedor (opcional)",
                value="Entrada por compra",
                key="pur_reason",
            )
            record_exp = st.checkbox(
                "Lançar também como despesa de caixa (na mesma transação)",
                value=True,
                key="pur_rec_exp",
            )
            exp_amount_str = "0,00"
            exp_paid_on = date.today()
            exp_cat = categories[0]
            exp_desc = ""
            if record_exp:
                ce1, ce2 = st.columns(2)
                exp_amount_str = ce1.text_input(
                    "Valor pago da despesa (R$) *",
                    value="0,00",
                    key="pur_exp_val",
                )
                exp_paid_on = ce2.date_input(
                    "Data do pagamento",
                    value=date.today(),
                    format="DD/MM/YYYY",
                    key="pur_exp_date",
                )
                ce3, ce4 = st.columns(2)
                default_cat_idx = (
                    categories.index("Compra de material")
                    if "Compra de material" in categories
                    else 0
                )
                exp_cat = ce3.selectbox(
                    "Categoria da despesa",
                    categories,
                    index=default_cat_idx,
                    key="pur_exp_cat",
                )
                exp_desc = ce4.text_input(
                    "Descrição da despesa (opcional)",
                    value=f"Compra: {mat.name}",
                    key="pur_exp_desc",
                )

            if st.button("Registrar entrada de compra", type="primary", key="pur_submit"):
                try:
                    qty_milli = to_milli(qty_str, mat.unit, allow_zero=False, allow_negative=False)
                    unit_cost_cents = (
                        parse_brl_to_cents(unit_cost_str, field_name="custo de referência")
                        if unit_cost_str.strip()
                        else None
                    )
                    exp_cents = (
                        parse_brl_to_cents(exp_amount_str, field_name="valor da despesa")
                        if record_exp
                        else None
                    )
                    _, new_bal, exp_id = register_purchase_entry(
                        paths.db_path,
                        material_id=mat.id,
                        qty_milli=qty_milli,
                        unit_cost_cents=unit_cost_cents,
                        reason=pur_reason,
                        update_reference_cost=update_ref,
                        record_expense=record_exp,
                        expense_amount_cents=exp_cents,
                        expense_paid_on=exp_paid_on.isoformat() if record_exp else None,
                        expense_category=exp_cat,
                        expense_description=exp_desc,
                    )
                    extra = f" e despesa #{exp_id} registrada" if exp_id else ""
                    set_flash_success(
                        f"Entrada registrada! Novo saldo de {mat.name}: "
                        f"{format_qty_milli(new_bal, mat.unit)}{extra}."
                    )
                    st.rerun()
                except Exception as exc:
                    show_error(exc)

    with tab_move:
        if not materials_active:
            st.info("Cadastre um material ativo primeiro.")
        else:
            mat_map = {
                f"{m.name} ({m.unit} · saldo {format_qty_milli(m.balance_milli, m.unit)})": m
                for m in materials_active
            }
            mv_label = st.selectbox("Material", list(mat_map.keys()), key="mv_mat")
            mat = mat_map[mv_label]
            kind = st.selectbox(
                "Tipo de movimentação",
                ["consumo", "perda", "ajuste"],
                format_func=lambda k: MOVEMENT_KIND_LABELS[k],
                key="mv_kind",
            )
            qty_help = (
                f"Para ajuste, use valor positivo ou negativo em {mat.unit} (ex.: -10 ou 25)."
                if kind == "ajuste"
                else f"Informe quantidade positiva em {mat.unit} a ser baixada do estoque."
            )
            mv_qty_str = st.text_input(
                f"Quantidade ({mat.unit}) *",
                value="0",
                help=qty_help,
                key="mv_qty",
            )

            order_item_id: int | None = None
            if kind in ("consumo", "perda"):
                item_choices = list_order_items_for_consumption(paths.db_path)
                item_opts: dict[str, int | None] = {"(Sem vínculo a item de pedido)": None}
                for ch in item_choices:
                    label = (
                        f"Pedido #{ch.order_id} · Item #{ch.item_id} — "
                        f"{ch.description} ({ch.customer_name})"
                    )
                    item_opts[label] = ch.item_id
                chosen_item = st.selectbox(
                    "Vincular a item de pedido (opcional)",
                    list(item_opts.keys()),
                    key="mv_item",
                )
                order_item_id = item_opts[chosen_item]

            mv_reason = st.text_input(
                "Motivo / justificativa" + (" *" if kind == "ajuste" else " (opcional)"),
                key="mv_reason",
            )

            if st.button("Registrar movimentação", type="primary", key="mv_submit"):
                try:
                    raw_milli = to_milli(
                        mv_qty_str,
                        mat.unit,
                        allow_zero=False,
                        allow_negative=(kind == "ajuste"),
                    )
                    signed_milli = raw_milli if kind == "ajuste" else -abs(raw_milli)
                    _, new_bal = register_movement(
                        paths.db_path,
                        material_id=mat.id,
                        kind=kind,
                        signed_qty_milli=signed_milli,
                        order_item_id=order_item_id,
                        reason=mv_reason,
                    )
                    set_flash_success(
                        f"Movimentação registrada! Novo saldo: "
                        f"{format_qty_milli(new_bal, mat.unit)}."
                    )
                    st.rerun()
                except Exception as exc:
                    show_error(exc)

    with tab_hist:
        filter_opts: dict[str, int | None] = {"Todos os materiais": None}
        for m in materials_all:
            filter_opts[f"{m.name} (#{m.id})"] = m.id
        sel_hist = st.selectbox("Filtrar material", list(filter_opts.keys()), key="hist_mat")
        movements = list_movements(paths.db_path, material_id=filter_opts[sel_hist])
        if not movements:
            st.info("Nenhuma movimentação registrada.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "ID": mv.id,
                            "Data (UTC)": mv.occurred_at[:19].replace("T", " "),
                            "Material": mv.material_name,
                            "Tipo": MOVEMENT_KIND_LABELS.get(mv.kind, mv.kind),
                            "Quantidade": format_qty_milli(mv.signed_qty_milli, mv.unit),
                            "Item pedido": f"#{mv.order_item_id}" if mv.order_item_id else "—",
                            "Custo ref.": format_cost_ref(mv.unit_cost_cents, mv.unit),
                            "Motivo": mv.reason,
                        }
                        for mv in movements
                    ]
                ),
                hide_index=True,
            )

    with tab_manage:
        st.subheader("Novo material")
        with st.form("form_new_material", clear_on_submit=True):
            cm1, cm2, cm3 = st.columns([2, 1, 1])
            new_name = cm1.text_input("Nome do material *")
            new_cat = cm2.text_input("Categoria *", value="Filamento")
            new_unit = cm3.selectbox("Unidade *", list(ALLOWED_UNITS))
            cm4, cm5 = st.columns(2)
            new_min = cm4.text_input("Estoque mínimo (na unidade acima)", value="0")
            new_ref = cm5.text_input(
                "Custo de referência opcional (R$/kg, R$/L ou R$/un)",
                value="",
            )
            submitted_new = st.form_submit_button("Cadastrar material", type="primary")
        if submitted_new:
            try:
                min_milli = to_milli(new_min, new_unit, allow_zero=True, allow_negative=False)
                ref_cents = (
                    parse_brl_to_cents(new_ref, field_name="custo de referência")
                    if new_ref.strip()
                    else None
                )
                created = create_material(
                    paths.db_path,
                    name=new_name,
                    category=new_cat,
                    unit=new_unit,
                    min_qty_milli=min_milli,
                    reference_unit_cost_cents=ref_cents,
                )
                set_flash_success(f"Material '{created.name}' cadastrado.")
                st.rerun()
            except Exception as exc:
                show_error(exc)

        if materials_all:
            st.divider()
            st.subheader("Editar ou arquivar material")
            edit_map = {
                f"#{m.id} — {m.name} ({m.unit}, {'Ativo' if m.active else 'Arquivado'})": m
                for m in materials_all
            }
            chosen_edit = st.selectbox(
                "Selecione o material",
                list(edit_map.keys()),
                key="mat_edit_sel",
            )
            em = edit_map[chosen_edit]
            with st.form(f"form_edit_mat_{em.id}"):
                e_name = st.text_input("Nome *", value=em.name)
                e_cat = st.text_input("Categoria *", value=em.category)
                e_min = st.text_input(
                    f"Estoque mínimo ({em.unit})",
                    value=_milli_to_input_str(em.min_qty_milli, em.unit),
                )
                e_ref = st.text_input(
                    f"Custo de referência opcional ({COST_UNIT_LABELS[em.unit]})",
                    value=_cents_to_input_str(em.reference_unit_cost_cents),
                )
                save_edit = st.form_submit_button("Salvar alterações")
            if save_edit:
                try:
                    min_milli = to_milli(e_min, em.unit, allow_zero=True, allow_negative=False)
                    ref_cents = (
                        parse_brl_to_cents(e_ref, field_name="custo de referência")
                        if e_ref.strip()
                        else None
                    )
                    update_material(
                        paths.db_path,
                        em.id,
                        name=e_name,
                        category=e_cat,
                        min_qty_milli=min_milli,
                        reference_unit_cost_cents=ref_cents,
                    )
                    set_flash_success("Material atualizado.")
                    st.rerun()
                except Exception as exc:
                    show_error(exc)

            col_a1, col_a2 = st.columns([2, 1])
            if em.active:
                ok_arch = col_a1.checkbox(
                    "Confirmo o arquivamento deste material (histórico preservado).",
                    key=f"chk_arch_mat_{em.id}",
                )
                if col_a2.button("Arquivar material", disabled=not ok_arch):
                    try:
                        archive_material(paths.db_path, em.id)
                        set_flash_success("Material arquivado.")
                        st.rerun()
                    except Exception as exc:
                        show_error(exc)
            else:
                if col_a2.button("Reativar material"):
                    try:
                        reactivate_material(paths.db_path, em.id)
                        set_flash_success("Material reativado.")
                        st.rerun()
                    except Exception as exc:
                        show_error(exc)
