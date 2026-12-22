"""Página Pedidos e Orçamentos: composição ao vivo fora de st.form e ciclo completo."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import pandas as pd
import streamlit as st

from application.services.admin import get_payment_methods, get_pricing_defaults
from application.services.customers import list_customers
from application.services.materials import (
    get_suggested_unit_cost_cents,
    list_materials_with_balances,
    list_movements,
)
from application.services.orders import (
    OrderItemInput,
    cancel_order,
    confirm_order,
    create_order,
    get_order_detail,
    list_orders,
    update_order_notes_and_due,
    update_quote_order,
)
from domain.pricing import CostInputs, evaluate_quote, suggest_price
from domain.production import ALL_STAGES
from domain.validation import (
    format_cents_brl,
    parse_brl_to_cents,
    parse_decimal,
    parse_iso_date,
)
from infrastructure.config import AppPaths
from ui.formatters import (
    format_margin_pct,
    format_opt_date_br,
    format_qty_milli,
    format_stage,
    set_flash_success,
    show_error,
)


def _init_draft_state() -> None:
    st.session_state.setdefault("order_draft_items", [])
    st.session_state.setdefault("order_draft_editing_id", None)
    st.session_state.setdefault("order_draft_version", 0)
    st.session_state.setdefault("order_draft_notes", "")
    st.session_state.setdefault("order_item_counter", 0)


def _reset_draft() -> None:
    st.session_state["order_draft_items"] = []
    st.session_state["order_draft_editing_id"] = None
    st.session_state["order_draft_notes"] = ""
    st.session_state["order_draft_version"] += 1


def _cents_to_str(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


def _bps_to_pct_str(bps: int) -> str:
    return f"{bps / 100:.2f}".replace(".", ",")


def _parse_pct_to_bps(raw: str, field_name: str) -> int:
    dec = parse_decimal(raw, field_name)
    return int((dec * Decimal("100")).to_integral_value())


def _item_from_snapshot(description: str, quantity: int, line_total_cents: int, snap_raw: str):
    snap = json.loads(snap_raw)
    inputs_d = snap.get("inputs", {})
    quote_d = snap.get("quote", {})
    cost_inputs = CostInputs(
        filament_grams=Decimal(str(inputs_d.get("filament_grams", "0"))),
        filament_price_per_kg_cents=int(inputs_d.get("filament_price_per_kg_cents", 0)),
        other_materials_cents=int(inputs_d.get("other_materials_cents", 0)),
        printer_power_watts=Decimal(str(inputs_d.get("printer_power_watts", "0"))),
        print_hours=Decimal(str(inputs_d.get("print_hours", "0"))),
        energy_tariff_per_kwh_cents=int(inputs_d.get("energy_tariff_per_kwh_cents", 0)),
        modeling_hours=Decimal(str(inputs_d.get("modeling_hours", "0"))),
        painting_finishing_hours=Decimal(str(inputs_d.get("painting_finishing_hours", "0"))),
        packaging_hours=Decimal(str(inputs_d.get("packaging_hours", "0"))),
        labor_rate_per_hour_cents=int(inputs_d.get("labor_rate_per_hour_cents", 0)),
        machine_wear_rate_per_hour_cents=int(inputs_d.get("machine_wear_rate_per_hour_cents", 0)),
        expected_loss_cents=int(inputs_d.get("expected_loss_cents", 0)),
        packaging_cents=int(inputs_d.get("packaging_cents", 0)),
        fixed_sale_cost_cents=int(inputs_d.get("fixed_sale_cost_cents", 0)),
    )
    return OrderItemInput(
        description=description,
        quantity=quantity,
        line_total_cents=line_total_cents,
        cost_inputs=cost_inputs,
        variable_rate_bps=int(quote_d.get("variable_rate_bps", 0)),
    )


def _render_quote_builder(paths: AppPaths) -> None:
    """Compositor de orçamento multi-item fora de st.form para recálculo ao vivo."""
    _init_draft_state()
    defaults = get_pricing_defaults(paths.db_path)
    editing_id: int | None = st.session_state["order_draft_editing_id"]
    draft_items: list[OrderItemInput] = st.session_state["order_draft_items"]
    ver = st.session_state["order_draft_version"]

    if editing_id is not None:
        st.info(
            f"Editando **orçamento #{editing_id}** (ainda não confirmado). "
            "As alterações só serão gravadas ao clicar em salvar nova versão."
        )
        if st.button("Cancelar edição e iniciar novo orçamento"):
            _reset_draft()
            st.rerun()

    customers = list_customers(paths.db_path, include_archived=False)
    if not customers and editing_id is None:
        st.warning("Cadastre pelo menos um cliente ativo na página Clientes antes de criar pedido.")
        return

    st.subheader("1. Dados do pedido")
    col_c, col_o, col_d = st.columns([2, 1, 1])
    selected_customer_id: int | None = None
    if editing_id is not None:
        detail_edit = get_order_detail(paths.db_path, editing_id)
        col_c.text_input("Cliente", value=detail_edit.customer.name, disabled=True)
        selected_customer_id = detail_edit.customer.id
        default_ordered = parse_iso_date(detail_edit.order.ordered_on)
        default_due = parse_iso_date(detail_edit.order.due_on) if detail_edit.order.due_on else None
    else:
        cust_map = {f"#{c.id} — {c.name}": c.id for c in customers}
        chosen = col_c.selectbox("Cliente *", list(cust_map.keys()), key=f"ord_cust_{ver}")
        selected_customer_id = cust_map[chosen]
        default_ordered = date.today()
        default_due = None

    ordered_on = col_o.date_input(
        "Data do orçamento",
        value=default_ordered,
        format="DD/MM/YYYY",
        key=f"ord_date_{ver}",
    )
    has_due = col_d.checkbox("Definir prazo", value=default_due is not None, key=f"ord_hdue_{ver}")
    due_on = (
        col_d.date_input(
            "Prazo de entrega",
            value=default_due or date.today(),
            format="DD/MM/YYYY",
            key=f"ord_due_{ver}",
        )
        if has_due
        else None
    )
    order_notes = st.text_area(
        "Observações do pedido",
        value=st.session_state["order_draft_notes"],
        height=68,
        key=f"ord_notes_{ver}",
    )

    st.divider()
    st.subheader("2. Calculadora e adição de item (recálculo ao vivo)")
    st.caption(
        "Atenção: todos os custos abaixo representam o **lote inteiro da linha** "
        "(não serão multiplicados pela quantidade). O preço unitário é exibido como referência."
    )

    item_key = f"it_{st.session_state['order_item_counter']}"
    filaments = [
        m for m in list_materials_with_balances(paths.db_path) if m.unit == "g" and m.active
    ]
    if filaments:
        col_f1, col_f2 = st.columns([3, 1])
        fil_options = {f"{m.name} (#{m.id})": m.id for m in filaments}
        fil_label = col_f1.selectbox(
            "Sugerir custo R$/kg a partir de filamento cadastrado (opcional)",
            list(fil_options.keys()),
            key=f"{item_key}_fil_sel",
        )
        if col_f2.button("Usar R$/kg de referência", key=f"{item_key}_fil_btn"):
            suggested = get_suggested_unit_cost_cents(paths.db_path, fil_options[fil_label])
            if suggested is not None:
                st.session_state[f"{item_key}_fil_price"] = _cents_to_str(suggested)
                st.rerun()
            else:
                st.warning("Este filamento ainda não possui custo de referência registrado.")

    c_desc, c_qty = st.columns([3, 1])
    desc = c_desc.text_input("Descrição do item *", key=f"{item_key}_desc")
    qty = int(c_qty.number_input("Quantidade no lote *", min_value=1, value=1, step=1,
                                 key=f"{item_key}_qty"))

    r1c1, r1c2, r1c3, r1c4 = st.columns(4)
    fil_g = r1c1.text_input("Filamento (g)", value="0", key=f"{item_key}_fil_g")
    fil_price = r1c2.text_input("Preço filamento (R$/kg)", value="0,00",
                                key=f"{item_key}_fil_price")
    other_mat = r1c3.text_input("Outros insumos (R$)", value="0,00", key=f"{item_key}_other_mat")
    print_h = r1c4.text_input("Tempo impressão (h)", value="0", key=f"{item_key}_print_h")

    r2c1, r2c2, r2c3, r2c4 = st.columns(4)
    watts = r2c1.text_input(
        "Potência média (W)",
        value=str(defaults.printer_power_watts).replace(".", ","),
        key=f"{item_key}_watts",
    )
    energy_kwh = r2c2.text_input(
        "Tarifa energia (R$/kWh)",
        value=_cents_to_str(defaults.energy_tariff_per_kwh_cents),
        key=f"{item_key}_kwh",
    )
    wear_rate = r2c3.text_input(
        "Desgaste máquina (R$/h)",
        value=_cents_to_str(defaults.machine_wear_rate_per_hour_cents),
        key=f"{item_key}_wear",
    )
    labor_rate = r2c4.text_input(
        "Taxa mão de obra (R$/h)",
        value=_cents_to_str(defaults.labor_rate_per_hour_cents),
        key=f"{item_key}_labor_rate",
    )

    r3c1, r3c2, r3c3, r3c4 = st.columns(4)
    mod_h = r3c1.text_input("Modelagem (h)", value="0", key=f"{item_key}_mod_h")
    paint_h = r3c2.text_input("Pintura/acabamento (h)", value="0", key=f"{item_key}_paint_h")
    pack_h = r3c3.text_input("Embalagem (h)", value="0", key=f"{item_key}_pack_h")
    loss_brl = r3c4.text_input("Perdas previstas (R$)", value="0,00", key=f"{item_key}_loss")

    r4c1, r4c2, r4c3, r4c4 = st.columns(4)
    pack_brl = r4c1.text_input("Embalagem (R$)", value="0,00", key=f"{item_key}_pack_brl")
    fixed_brl = r4c2.text_input("Custo fixo venda (R$)", value="0,00", key=f"{item_key}_fixed")
    target_margin_pct = r4c3.text_input(
        "Margem alvo (%)",
        value=_bps_to_pct_str(defaults.default_target_margin_bps),
        key=f"{item_key}_target_m",
    )
    var_rate_pct = r4c4.text_input(
        "Taxa variável (%)",
        value=_bps_to_pct_str(defaults.default_variable_rate_bps),
        key=f"{item_key}_var_rate",
    )

    price_lot_str = st.text_input(
        "Preço final acordado do LOTE inteiro (R$) *",
        value="0,00",
        key=f"{item_key}_price_lot",
        help="Para um kit de 3 peças por R$ 50,00, informe 50,00 aqui.",
    )

    live_item_input: OrderItemInput | None = None
    try:
        cost_inputs = CostInputs(
            filament_grams=parse_decimal(fil_g, "gramas de filamento"),
            filament_price_per_kg_cents=parse_brl_to_cents(fil_price, field_name="preço por kg"),
            other_materials_cents=parse_brl_to_cents(other_mat, field_name="outros insumos"),
            printer_power_watts=parse_decimal(watts, "potência média"),
            print_hours=parse_decimal(print_h, "horas de impressão"),
            energy_tariff_per_kwh_cents=parse_brl_to_cents(energy_kwh, field_name="tarifa energia"),
            modeling_hours=parse_decimal(mod_h, "horas de modelagem"),
            painting_finishing_hours=parse_decimal(paint_h, "horas de pintura/acabamento"),
            packaging_hours=parse_decimal(pack_h, "horas de embalagem"),
            labor_rate_per_hour_cents=parse_brl_to_cents(labor_rate, field_name="taxa mão de obra"),
            machine_wear_rate_per_hour_cents=parse_brl_to_cents(wear_rate, field_name="desgaste"),
            expected_loss_cents=parse_brl_to_cents(loss_brl, field_name="perdas previstas"),
            packaging_cents=parse_brl_to_cents(pack_brl, field_name="embalagem"),
            fixed_sale_cost_cents=parse_brl_to_cents(fixed_brl, field_name="custo fixo venda"),
        )
        var_bps = _parse_pct_to_bps(var_rate_pct, "taxa variável")
        margin_bps = _parse_pct_to_bps(target_margin_pct, "margem alvo")
        line_total_cents = parse_brl_to_cents(price_lot_str, field_name="preço acordado do lote")

        evaluation = evaluate_quote(
            cost_inputs,
            quantity=qty,
            line_total_cents=line_total_cents,
            variable_rate_bps=var_bps,
        )
        suggested_cents = suggest_price(
            evaluation.breakdown.cost_base_cents,
            margin_bps,
            var_bps,
        )
        unit_derived = evaluation.derived_unit_price_brl.quantize(Decimal("0.01"))

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Custo base (lote)", format_cents_brl(evaluation.breakdown.cost_base_cents))
        m2.metric("Preço sugerido", format_cents_brl(suggested_cents))
        m3.metric("Unitário derivado", f"R$ {unit_derived:.2f}".replace(".", ","))
        m4.metric("Contribuição est.", format_cents_brl(evaluation.estimated_contribution_cents))
        m5.metric("Margem est.", format_margin_pct(evaluation.estimated_margin_pct))

        st.caption(
            f"Discriminação: material {format_cents_brl(evaluation.breakdown.material_total_cents)}"
            f" · energia {format_cents_brl(evaluation.breakdown.energy_cents)}"
            f" · mão de obra {format_cents_brl(evaluation.breakdown.labor_cents)}"
            f" · máquina {format_cents_brl(evaluation.breakdown.machine_cents)}"
            f" · taxa var. est. {format_cents_brl(evaluation.estimated_fee_cents)}"
        )

        if desc.strip():
            live_item_input = OrderItemInput(
                description=desc.strip(),
                quantity=qty,
                line_total_cents=line_total_cents,
                cost_inputs=cost_inputs,
                variable_rate_bps=var_bps,
            )
    except Exception as exc:
        show_error(exc)

    if st.button("Adicionar item ao orçamento", disabled=live_item_input is None):
        assert live_item_input is not None
        draft_items.append(live_item_input)
        st.session_state["order_draft_items"] = draft_items
        st.session_state["order_item_counter"] += 1
        st.rerun()

    st.divider()
    st.subheader(f"3. Itens no rascunho ({len(draft_items)})")
    if not draft_items:
        st.info("Adicione pelo menos um item para salvar o orçamento.")
        return

    draft_rows = []
    draft_total = 0
    draft_cost = 0
    draft_fee = 0
    for idx, item in enumerate(draft_items):
        ev = evaluate_quote(
            item.cost_inputs,
            quantity=item.quantity,
            line_total_cents=item.line_total_cents,
            variable_rate_bps=item.variable_rate_bps,
        )
        draft_total += ev.line_total_cents
        draft_cost += ev.breakdown.cost_base_cents
        draft_fee += ev.estimated_fee_cents
        unit_str = f"R$ {ev.derived_unit_price_brl.quantize(Decimal('0.01')):.2f}".replace(".", ",")
        draft_rows.append(
            {
                "#": idx + 1,
                "Descrição": item.description,
                "Qtd": item.quantity,
                "Preço do lote": format_cents_brl(ev.line_total_cents),
                "Unitário (derivado)": unit_str,
                "Custo base": format_cents_brl(ev.breakdown.cost_base_cents),
                "Taxa est.": format_cents_brl(ev.estimated_fee_cents),
                "Contribuição est.": format_cents_brl(ev.estimated_contribution_cents),
                "Margem est.": format_margin_pct(ev.estimated_margin_pct),
            }
        )
    st.dataframe(pd.DataFrame(draft_rows), hide_index=True)

    col_rm1, col_rm2 = st.columns([2, 1])
    rm_idx = col_rm1.selectbox(
        "Remover item do rascunho",
        list(range(len(draft_items))),
        format_func=lambda i: f"#{i + 1} — {draft_items[i].description}",
        key=f"ord_rm_sel_{ver}",
    )
    if col_rm2.button("Remover item"):
        draft_items.pop(rm_idx)
        st.session_state["order_draft_items"] = draft_items
        st.rerun()

    t1, t2, t3 = st.columns(3)
    t1.metric("Total do pedido", format_cents_brl(draft_total))
    t2.metric("Custo base total", format_cents_brl(draft_cost))
    t3.metric("Contribuição estimada", format_cents_brl(draft_total - draft_cost - draft_fee))

    save_label = (
        f"Salvar nova versão do orçamento #{editing_id}"
        if editing_id is not None
        else "Salvar orçamento"
    )
    if st.button(save_label, type="primary", key=f"ord_save_btn_{ver}"):
        try:
            due_iso = due_on.isoformat() if due_on is not None else None
            if editing_id is not None:
                saved = update_quote_order(
                    paths.db_path,
                    editing_id,
                    ordered_on=ordered_on.isoformat(),
                    due_on=due_iso,
                    notes=order_notes,
                    items=draft_items,
                )
                msg = f"Orçamento #{saved.order.id} atualizado."
            else:
                assert selected_customer_id is not None
                saved = create_order(
                    paths.db_path,
                    customer_id=selected_customer_id,
                    ordered_on=ordered_on.isoformat(),
                    due_on=due_iso,
                    notes=order_notes,
                    items=draft_items,
                )
                msg = f"Orçamento #{saved.order.id} salvo com sucesso."
            _reset_draft()
            st.success(msg)
        except Exception as exc:
            show_error(exc)


def _render_orders_list_and_detail(paths: AppPaths) -> None:
    col_s, col_st = st.columns([2, 2])
    search = col_s.text_input("Buscar por ID, cliente ou observação", key="orders_search")
    stage_filter = col_st.multiselect(
        "Filtrar etapas",
        list(ALL_STAGES),
        format_func=format_stage,
        key="orders_stage_filter",
    )

    orders = list_orders(paths.db_path, stages=stage_filter or None, search=search)
    if not orders:
        st.info("Nenhum pedido encontrado.")
        return

    df_orders = pd.DataFrame(
        [
            {
                "Pedido": f"#{o.id}",
                "Cliente": o.customer_name,
                "Etapa": format_stage(o.current_stage),
                "Orçamento": format_opt_date_br(o.ordered_on),
                "Confirmação": format_opt_date_br(o.confirmed_on),
                "Prazo": format_opt_date_br(o.due_on),
                "Itens": o.item_count,
                "Total": format_cents_brl(o.order_total_cents),
                "Recebido líq.": format_cents_brl(o.net_received_cents),
            }
            for o in orders
        ]
    )
    st.dataframe(df_orders, hide_index=True)

    st.divider()
    options = {
        f"#{o.id} — {o.customer_name} ({format_stage(o.current_stage)})": o.id for o in orders
    }
    chosen_label = st.selectbox("Detalhes do pedido", list(options.keys()), key="ord_detail_sel")
    order_id = options[chosen_label]
    detail = get_order_detail(paths.db_path, order_id)

    d1, d2, d3, d4, d5 = st.columns(5)
    d1.metric("Etapa", format_stage(detail.order.current_stage))
    d2.metric("Total acordado", format_cents_brl(detail.order_total_cents))
    d3.metric("Recebido líquido", format_cents_brl(detail.net_received_cents))
    if detail.order.current_stage == "cancelado":
        d4.metric("Retido p/ conciliação", format_cents_brl(detail.retained_reconciliation_cents))
    else:
        d4.metric("Saldo a receber", format_cents_brl(detail.receivable_cents))
    d5.metric("Margem estimada", format_margin_pct(detail.estimated_margin_pct))

    st.caption(
        f"Cliente: **{detail.customer.name}**"
        f" · Orçamento: {format_opt_date_br(detail.order.ordered_on)}"
        f" · Confirmação: {format_opt_date_br(detail.order.confirmed_on)}"
        f" · Prazo: {format_opt_date_br(detail.order.due_on)}"
    )

    st.subheader("Itens e fotografia de orçamento")
    items_rows = []
    for it in detail.items:
        contrib = it.line_total_cents - it.cost_base_cents - it.estimated_fee_cents
        unit_dec = (Decimal(it.line_total_cents) / Decimal("100")) / Decimal(it.quantity)
        unit_fmt = f"R$ {unit_dec.quantize(Decimal('0.01')):.2f}".replace(".", ",")
        items_rows.append(
            {
                "ID": it.id,
                "Descrição": it.description,
                "Qtd": it.quantity,
                "Preço do lote": format_cents_brl(it.line_total_cents),
                "Unitário (deriv.)": unit_fmt,
                "Custo base": format_cents_brl(it.cost_base_cents),
                "Taxa var. (%)": f"{it.variable_rate_bps / 100:.2f}%".replace(".", ","),
                "Taxa est.": format_cents_brl(it.estimated_fee_cents),
                "Contribuição est.": format_cents_brl(contrib),
            }
        )
    st.dataframe(pd.DataFrame(items_rows), hide_index=True)

    with st.expander("Ver fotografia JSON imutável dos itens"):
        for it in detail.items:
            st.markdown(f"**Item #{it.id} — {it.description}**")
            st.json(json.loads(it.quote_snapshot_json))

    # Ações específicas por etapa
    if detail.order.current_stage == "orcamento":
        if st.button("Carregar no editor de orçamento", key=f"load_edit_{order_id}"):
            st.session_state["order_draft_items"] = [
                _item_from_snapshot(it.description, it.quantity, it.line_total_cents,
                                    it.quote_snapshot_json)
                for it in detail.items
            ]
            st.session_state["order_draft_editing_id"] = order_id
            st.session_state["order_draft_notes"] = detail.order.notes
            st.session_state["order_draft_version"] += 1
            st.info("Orçamento carregado! Abra a aba 'Novo / editar orçamento' para revisar.")

        st.subheader("Confirmar pedido")
        methods = get_payment_methods(paths.db_path)
        with st.form(f"confirm_order_{order_id}"):
            cf_date = st.date_input(
                "Data de confirmação",
                value=date.today(),
                format="DD/MM/YYYY",
            )
            cf_signal = st.text_input("Sinal recebido (R$, opcional)", value="0,00")
            cf_method = st.selectbox("Método do sinal", methods)
            cf_reason = st.text_input("Observação da confirmação", value="Orçamento aprovado")
            confirm_clicked = st.form_submit_button("Confirmar pedido", type="primary")
        if confirm_clicked:
            try:
                signal_cents = parse_brl_to_cents(cf_signal, field_name="sinal")
                confirm_order(
                    paths.db_path,
                    order_id,
                    confirmed_on=cf_date.isoformat(),
                    reason=cf_reason,
                    initial_payment_cents=signal_cents if signal_cents > 0 else None,
                    initial_payment_method=cf_method if signal_cents > 0 else None,
                )
                set_flash_success("Pedido confirmado! Preço e fotografia de custos congelados.")
                st.rerun()
            except Exception as exc:
                show_error(exc)

    with st.expander("Atualizar prazo e observações (não altera preço/itens)"):
        with st.form(f"meta_order_{order_id}"):
            has_meta_due = st.checkbox(
                "Definir prazo",
                value=detail.order.due_on is not None,
            )
            meta_due = st.date_input(
                "Prazo",
                value=parse_iso_date(detail.order.due_on) if detail.order.due_on else date.today(),
                format="DD/MM/YYYY",
            )
            meta_notes = st.text_area("Observações", value=detail.order.notes, height=80)
            save_meta = st.form_submit_button("Salvar prazo e observações")
        if save_meta:
            try:
                update_order_notes_and_due(
                    paths.db_path,
                    order_id,
                    due_on=meta_due.isoformat() if has_meta_due else None,
                    notes=meta_notes,
                )
                set_flash_success("Prazo e observações atualizados.")
                st.rerun()
            except Exception as exc:
                show_error(exc)

    if detail.order.current_stage not in ("entregue", "cancelado"):
        with st.expander("Cancelar pedido"):
            st.warning(
                "Cancelar não apaga lançamentos, não devolve estoque automaticamente e "
                "não gera estorno fictício."
            )
            cancel_reason = st.text_input("Motivo do cancelamento", key=f"cancel_rsn_{order_id}")
            confirm_cancel = st.checkbox(
                "Confirmo o cancelamento deste pedido.",
                key=f"cancel_chk_{order_id}",
            )
            if st.button("Cancelar pedido agora", disabled=not confirm_cancel,
                         key=f"cancel_btn_{order_id}"):
                try:
                    cancel_order(paths.db_path, order_id, reason=cancel_reason)
                    set_flash_success("Pedido cancelado.")
                    st.rerun()
                except Exception as exc:
                    show_error(exc)

    st.subheader("Histórico de etapas")
    ev_rows = [
        {
            "Quando (UTC)": ev.changed_at[:19].replace("T", " "),
            "De": format_stage(ev.from_stage) if ev.from_stage else "—",
            "Para": format_stage(ev.to_stage),
            "Observação/justificativa": ev.reason,
        }
        for ev in detail.stage_events
    ]
    st.dataframe(pd.DataFrame(ev_rows), hide_index=True)

    # Consumos vinculados aos itens deste pedido
    linked_moves = []
    for it in detail.items:
        linked_moves.extend(list_movements(paths.db_path, order_item_id=it.id))
    if linked_moves:
        st.subheader("Consumos/perdas de estoque vinculados")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Material": m.material_name,
                        "Tipo": m.kind,
                        "Quantidade": format_qty_milli(m.signed_qty_milli, m.unit),
                        "Motivo": m.reason,
                        "Data (UTC)": m.occurred_at[:10],
                    }
                    for m in linked_moves
                ]
            ),
            hide_index=True,
        )


def render(paths: AppPaths) -> None:
    st.title("Pedidos e orçamentos")
    st.caption("Preços e custos no grão do lote · fotografia congelada após confirmação")

    tab_list, tab_builder = st.tabs(["Pedidos cadastrados e detalhes", "Novo / editar orçamento"])
    with tab_list:
        _render_orders_list_and_detail(paths)
    with tab_builder:
        _render_quote_builder(paths)
