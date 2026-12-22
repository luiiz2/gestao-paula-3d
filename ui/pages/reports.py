"""Página Relatórios: pré-visualização reconciliada e exportação Excel (.xlsx)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from domain.validation import format_cents_brl
from infrastructure.config import AppPaths
from infrastructure.db import connection_scope
from reporting.bi_etl import ExportMode, export_bi_star_schema
from reporting.excel import export_xlsx
from reporting.metrics import build_dashboard
from reporting.queries import (
    fetch_expenses_df,
    fetch_orders_df,
    fetch_payments_df,
    fetch_stock_balances_df,
)
from ui.formatters import format_margin_pct, format_qty_milli, format_stage, show_error


def render(paths: AppPaths) -> None:
    st.title("Relatórios e exportação Excel")
    st.caption(
        "Fonte de verdade: SQLite local. O arquivo `.xlsx` é saída analítica para conferência "
        "e preparação da V2 (Power BI), contendo dicionário de dados."
    )

    all_periods = st.checkbox("Exportar todos os períodos", value=True, key="rep_all_periods")
    today = date.today()
    col_a, col_b = st.columns(2)
    start_d = col_a.date_input(
        "Data inicial",
        value=today.replace(day=1),
        format="DD/MM/YYYY",
        disabled=all_periods,
        key="rep_start",
    )
    end_d = col_b.date_input(
        "Data final",
        value=today,
        format="DD/MM/YYYY",
        disabled=all_periods,
        key="rep_end",
    )
    start_iso = None if all_periods else start_d.isoformat()
    end_iso = None if all_periods else end_d.isoformat()

    try:
        metrics = build_dashboard(
            paths.db_path,
            start_date=start_iso,
            end_date=end_iso,
            reference_date=today,
        )
    except Exception as exc:
        show_error(exc)
        return

    st.caption(
        "Quando um período é definido: **Pedidos/Itens** filtram pela data de confirmação "
        "(`confirmed_on`); **Pagamentos** por `occurred_on`; **Despesas** por `paid_on`; "
        "**Estoque** exibe sempre a situação atual."
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Valor contratado", format_cents_brl(metrics.contracted_cents))
    m2.metric("Contribuição est.", format_cents_brl(metrics.estimated_contribution_cents))
    m3.metric("Margem est.", format_margin_pct(metrics.estimated_margin_pct))
    m4.metric("Fluxo de caixa", format_cents_brl(metrics.cash_flow_cents))

    if st.button("Gerar arquivo Excel (.xlsx)", type="primary"):
        try:
            slug = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            out_path = paths.exports_dir / f"paula3d_relatorio_{slug}.xlsx"
            generated = export_xlsx(
                paths.db_path,
                out_path,
                start_date=start_iso,
                end_date=end_iso,
                reference_date=today,
            )
            st.session_state["last_exported_xlsx"] = str(generated)
            st.success(f"Relatório gerado: {generated.name}")
        except Exception as exc:
            show_error(exc)

    last_path_str = st.session_state.get("last_exported_xlsx")
    if last_path_str:
        last_path = Path(last_path_str)
        if last_path.is_file():
            st.download_button(
                label=f"Baixar {last_path.name}",
                data=last_path.read_bytes(),
                file_name=last_path.name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

    st.divider()
    st.subheader("Dataset analítico V2 (Modelo Estrela — Power BI)")
    st.caption(
        "Extrai dimensões e fatos validados (CSVs UTF-8, XLSX e JSON de reconciliação). "
        "O modo **Portfólio** remove `DimCliente` e audita ausência de nomes/telefones."
    )
    mode_label = st.radio(
        "Modo de exportação V2",
        ["Portfólio (anonimizado)", "Privado (com DimCliente)"],
        horizontal=True,
        key="rep_bi_mode",
    )
    bi_mode: ExportMode = "portfolio" if mode_label.startswith("Portfólio") else "private"
    if st.button("Gerar dataset Modelo Estrela (CSV + XLSX)", key="rep_bi_export_btn"):
        try:
            slug = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            out_dir = paths.exports_dir / f"bi_v2_{bi_mode}_{slug}"
            result = export_bi_star_schema(paths.db_path, out_dir, mode=bi_mode)
            st.session_state["last_bi_export_xlsx"] = (
                str(result.xlsx_path) if result.xlsx_path is not None else ""
            )
            st.session_state["last_bi_export_summary"] = {
                "dir": str(result.output_dir),
                "ok": result.report.ok,
                "mode": result.report.mode,
                "checks": ", ".join(result.report.checks_passed),
                "conv_ever": result.report.quote_conversion_rate_pct or "—",
                "conv_eff": result.report.effective_conversion_rate_pct or "—",
                "counts": result.report.row_counts,
            }
            st.success(f"Dataset Modelo Estrela V2 gerado e validado em: {result.output_dir.name}")
        except Exception as exc:
            show_error(exc)

    bi_summary = st.session_state.get("last_bi_export_summary")
    if isinstance(bi_summary, dict):
        st.caption(
            f"Última validação: OK={bi_summary['ok']} · Modo={bi_summary['mode']} · "
            f"Conversão (já confirmados)={bi_summary['conv_ever']}% · "
            f"Efetiva={bi_summary['conv_eff']}%"
        )
        st.caption(f"Verificações: {bi_summary['checks']}")
    bi_xlsx_str = st.session_state.get("last_bi_export_xlsx", "")
    if bi_xlsx_str:
        bi_xlsx_path = Path(bi_xlsx_str)
        if bi_xlsx_path.is_file():
            st.download_button(
                label=f"Baixar {bi_xlsx_path.name}",
                data=bi_xlsx_path.read_bytes(),
                file_name=bi_xlsx_path.name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="rep_bi_dl_btn",
            )

    st.divider()
    with connection_scope(paths.db_path) as conn:
        filter_active = start_iso is not None or end_iso is not None
        orders_df = fetch_orders_df(
            conn,
            start_date=start_iso,
            end_date=end_iso,
            only_confirmed_period=filter_active,
        )
        payments_df = fetch_payments_df(conn, start_date=start_iso, end_date=end_iso)
        expenses_df = fetch_expenses_df(conn, start_date=start_iso, end_date=end_iso)
        stock_df = fetch_stock_balances_df(conn)

    t_ord, t_pay, t_exp, t_stk = st.tabs(["Pedidos", "Pagamentos", "Despesas", "Estoque atual"])
    with t_ord:
        if orders_df.empty:
            st.info("Sem pedidos para o filtro.")
        else:
            st.dataframe(
                pd.DataFrame(
                    {
                        "Pedido": orders_df["order_id"].map(lambda i: f"#{i}"),
                        "Cliente": orders_df["customer_name"],
                        "Etapa": orders_df["current_stage"].map(format_stage),
                        "Confirmação": orders_df["confirmed_on"].fillna("—"),
                        "Total": orders_df["order_total_cents"].map(format_cents_brl),
                        "Contribuição est.": orders_df["estimated_contribution_cents"].map(
                            format_cents_brl
                        ),
                    }
                ),
                hide_index=True,
            )
    with t_pay:
        if payments_df.empty:
            st.info("Sem pagamentos/estornos para o filtro.")
        else:
            st.dataframe(
                pd.DataFrame(
                    {
                        "Data": payments_df["occurred_on"],
                        "Pedido": payments_df["order_id"].map(lambda i: f"#{i}"),
                        "Tipo": payments_df["kind"].map(
                            lambda k: "Recebimento" if k == "receipt" else "Estorno"
                        ),
                        "Valor assinado": payments_df["signed_amount_cents"].map(format_cents_brl),
                        "Método": payments_df["method"],
                    }
                ),
                hide_index=True,
            )
    with t_exp:
        if expenses_df.empty:
            st.info("Sem despesas para o filtro.")
        else:
            st.dataframe(
                pd.DataFrame(
                    {
                        "Data": expenses_df["paid_on"],
                        "Categoria": expenses_df["category"],
                        "Descrição": expenses_df["description"],
                        "Valor": expenses_df["amount_cents"].map(format_cents_brl),
                    }
                ),
                hide_index=True,
            )
    with t_stk:
        if stock_df.empty:
            st.info("Nenhum material cadastrado.")
        else:
            st.dataframe(
                pd.DataFrame(
                    {
                        "Material": stock_df["name"],
                        "Categoria": stock_df["category"],
                        "Saldo": [
                            format_qty_milli(int(b), str(u))
                            for b, u in zip(
                                stock_df["balance_milli"],
                                stock_df["unit"],
                                strict=True,
                            )
                        ],
                        "Abaixo mín.": stock_df["below_minimum"].map(
                            lambda v: "Sim" if int(v) == 1 else "Não"
                        ),
                    }
                ),
                hide_index=True,
            )
