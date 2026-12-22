"""Exportação Excel (.xlsx) via Pandas + OpenPyXL com dicionário de dados."""

from __future__ import annotations

import os
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from domain.production import STAGE_LABELS_PT
from infrastructure.db import connection_scope
from reporting.metrics import DashboardMetrics, build_dashboard, validate_period
from reporting.queries import (
    fetch_expenses_df,
    fetch_order_items_df,
    fetch_orders_df,
    fetch_payments_df,
    fetch_stock_balances_df,
    fetch_stock_movements_df,
)

_HEADER_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="1F2937")
_BRL_FORMAT = '"R$" #,##0.00'
_PCT_FORMAT = "0.00%"
_QTY_FORMAT = "#,##0.000"


def _cents_to_reais(cents: int) -> float:
    return float((Decimal(int(cents)) / Decimal("100")).quantize(Decimal("0.01")))


def _milli_to_unit(milli: int) -> float:
    return float(Decimal(int(milli)) / Decimal("1000"))


def _bps_to_fraction(bps: int) -> float:
    return float(Decimal(int(bps)) / Decimal("10000"))


def _margin_fraction(contrib_cents: int, total_cents: int) -> float | None:
    if total_cents <= 0:
        return None
    pct = (Decimal(contrib_cents) * Decimal("100")) / Decimal(total_cents)
    pct_q = pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(pct_q / Decimal("100"))


def _build_resumo_df(metrics: DashboardMetrics) -> pd.DataFrame:
    period_label = (
        f"{metrics.start_date or 'início'} até {metrics.end_date or 'hoje'}"
        if (metrics.start_date or metrics.end_date)
        else "Todos os períodos"
    )
    margin_value = (
        float(metrics.estimated_margin_pct / Decimal("100"))
        if metrics.estimated_margin_pct is not None
        else None
    )
    rows = [
        ("Período do filtro", period_label, "Filtro aplicado às séries temporais"),
        ("Data de referência (atrasos)", metrics.reference_date, "Situação atual"),
        (
            "Pedidos confirmados no período",
            metrics.confirmed_orders_count,
            "Data-base: confirmed_on (exclui orçamento/cancelado)",
        ),
        (
            "Valor contratado (BRL)",
            _cents_to_reais(metrics.contracted_cents),
            "Data-base: confirmed_on (exclui orçamento/cancelado)",
        ),
        (
            "Custo base estimado (BRL) [ESTIMADO]",
            _cents_to_reais(metrics.estimated_cost_base_cents),
            "Data-base: confirmed_on — fotografia do orçamento",
        ),
        (
            "Taxas variáveis estimadas (BRL) [ESTIMADO]",
            _cents_to_reais(metrics.estimated_fees_cents),
            "Data-base: confirmed_on — fotografia do orçamento",
        ),
        (
            "Contribuição estimada (BRL) [ESTIMADO]",
            _cents_to_reais(metrics.estimated_contribution_cents),
            "Não equivale a lucro contábil nem fluxo de caixa",
        ),
        (
            "Margem estimada [ESTIMADO]",
            margin_value,
            "Contribuição estimada ÷ valor contratado",
        ),
        (
            "Recebimentos brutos (BRL)",
            _cents_to_reais(metrics.receipts_cents),
            "Data-base: occurred_on (payments kind=receipt)",
        ),
        (
            "Estornos (BRL)",
            _cents_to_reais(metrics.refunds_cents),
            "Data-base: occurred_on (payments kind=refund)",
        ),
        (
            "Recebimentos líquidos (BRL)",
            _cents_to_reais(metrics.net_receipts_cents),
            "Recebimentos brutos − estornos",
        ),
        (
            "Despesas pagas (BRL)",
            _cents_to_reais(metrics.expenses_cents),
            "Data-base: paid_on (consumo de estoque não gera despesa)",
        ),
        (
            "Fluxo de caixa do período (BRL)",
            _cents_to_reais(metrics.cash_flow_cents),
            "Recebimentos líquidos − despesas pagas",
        ),
        (
            "Orçamentos abertos (atual)",
            metrics.open_quotes_count,
            "Situação atual (fora de contratado e a receber)",
        ),
        (
            "Pedidos ativos em produção (atual)",
            metrics.active_orders_count,
            "Situação atual (confirmado até pronto)",
        ),
        (
            "Pedidos atrasados (atual)",
            metrics.overdue_orders_count,
            "Situação atual (prazo < data de referência, incl. pronto)",
        ),
        (
            "Saldo a receber total (BRL) (atual)",
            _cents_to_reais(metrics.total_receivable_cents),
            "Situação atual (pedidos confirmados não cancelados)",
        ),
        (
            "Cancelados com valor retido (qtd, atual)",
            metrics.cancelled_retained_count,
            "Pendência de conciliação separada do saldo a receber",
        ),
        (
            "Valor retido em cancelados (BRL) (atual)",
            _cents_to_reais(metrics.cancelled_retained_cents),
            "Sujeito a estorno explícito",
        ),
        (
            "Insumos abaixo do mínimo (atual)",
            metrics.low_stock_materials_count,
            "Situação atual (ativos com saldo <= mínimo)",
        ),
    ]
    return pd.DataFrame(rows, columns=["indicador", "valor", "observacao_data_base"])


def _build_dicionario_df() -> pd.DataFrame:
    rows = [
        (
            "Resumo",
            "indicador / valor",
            "Indicadores consolidados da V1",
            "Texto/BRL/%",
            "Ver col. C",
        ),
        (
            "Pedidos",
            "valor_acordado_brl",
            "Soma de line_total_cents dos itens do pedido",
            "Moeda (BRL)",
            "confirmed_on (quando filtrado)",
        ),
        (
            "Pedidos",
            "contribuicao_estimada_brl",
            "valor_acordado − custo_base − taxas_estimadas (NÃO é lucro contábil)",
            "Moeda (BRL)",
            "confirmed_on",
        ),
        (
            "Pedidos",
            "margem_estimada_pct",
            "contribuicao_estimada ÷ valor_acordado (vazio se valor=0)",
            "Percentual",
            "confirmed_on",
        ),
        (
            "Pedidos",
            "saldo_a_receber_brl",
            "Apenas pedidos confirmados não cancelados",
            "Moeda (BRL)",
            "Situação atual",
        ),
        (
            "Pedidos",
            "valor_retido_cancelado_brl",
            "Recebido líquido em pedido cancelado (conciliação separada)",
            "Moeda (BRL)",
            "Situação atual",
        ),
        (
            "Itens",
            "preco_lote_brl",
            "Valor acordado para o lote inteiro da linha (evita erro de centavo)",
            "Moeda (BRL)",
            "confirmed_on (quando filtrado)",
        ),
        (
            "Itens",
            "custo_base_brl / taxa_estimada_brl",
            "Fotografia congelada na confirmação do pedido (grão do lote)",
            "Moeda (BRL)",
            "confirmed_on",
        ),
        (
            "Pagamentos",
            "valor_assinado_brl",
            "Positivo para recebimento (receipt), negativo para estorno (refund)",
            "Moeda (BRL)",
            "occurred_on",
        ),
        (
            "Despesas",
            "valor_brl",
            "Despesa efetivamente paga; consumo de estoque não gera despesa",
            "Moeda (BRL)",
            "paid_on",
        ),
        (
            "Estoque",
            "saldo / minimo",
            "Saldo derivado da soma das movimentações na unidade do insumo (g, ml, un)",
            "Decimal (3 casas)",
            "Situação atual",
        ),
        (
            "Estoque",
            "custo_referencia_brl",
            "Centavos/kg (g), /L (ml) ou /un; sugestão editável no orçamento",
            "Moeda (BRL)",
            "Situação atual",
        ),
        (
            "MovimentacoesEstoque",
            "quantidade_assinada",
            "Entrada > 0; consumo/perda < 0; ajuste pode ser positivo ou negativo",
            "Decimal (3 casas)",
            "occurred_at (data UTC)",
        ),
    ]
    return pd.DataFrame(rows, columns=["aba", "coluna", "descricao", "unidade_tipo", "data_base"])


def _style_sheet(
    ws: Worksheet,
    *,
    brl_cols: set[int] | None = None,
    pct_cols: set[int] | None = None,
    qty_cols: set[int] | None = None,
    enable_filter: bool = True,
) -> None:
    ws.freeze_panes = "A2"
    if enable_filter and ws.max_row >= 1 and ws.max_column >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"

    for cell in ws[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(vertical="center")

    brl_cols = brl_cols or set()
    pct_cols = pct_cols or set()
    qty_cols = qty_cols or set()

    for row_idx in range(2, ws.max_row + 1):
        for col_idx in brl_cols:
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.number_format = _BRL_FORMAT
        for col_idx in pct_cols:
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.number_format = _PCT_FORMAT
        for col_idx in qty_cols:
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(cell.value, (int, float)):
                cell.number_format = _QTY_FORMAT

    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for row_idx in range(1, min(ws.max_row, 200) + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is not None:
                max_len = max(max_len, len(str(value)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 48)


def export_xlsx(
    db_path: Path,
    output_path: Path,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    reference_date: date | None = None,
) -> Path:
    """Exporta planilha XLSX reconciliada com abas operacionais e dicionário de dados."""
    clean_start, clean_end = validate_period(start_date, end_date)
    filter_active = clean_start is not None or clean_end is not None

    metrics = build_dashboard(
        db_path,
        start_date=clean_start,
        end_date=clean_end,
        reference_date=reference_date,
    )

    with connection_scope(db_path) as conn:
        orders_raw = fetch_orders_df(
            conn,
            start_date=clean_start,
            end_date=clean_end,
            only_confirmed_period=filter_active,
        )
        items_raw = fetch_order_items_df(
            conn,
            start_date=clean_start,
            end_date=clean_end,
            only_confirmed_period=filter_active,
        )
        payments_raw = fetch_payments_df(conn, start_date=clean_start, end_date=clean_end)
        expenses_raw = fetch_expenses_df(conn, start_date=clean_start, end_date=clean_end)
        stock_raw = fetch_stock_balances_df(conn)
        movements_raw = fetch_stock_movements_df(conn, start_date=clean_start, end_date=clean_end)

    resumo_df = _build_resumo_df(metrics)

    pedidos_df = pd.DataFrame(
        {
            "pedido_id": orders_raw["order_id"],
            "cliente": orders_raw["customer_name"],
            "etapa": orders_raw["current_stage"].map(lambda s: STAGE_LABELS_PT.get(s, s)),
            "data_orcamento": orders_raw["ordered_on"],
            "data_confirmacao": orders_raw["confirmed_on"],
            "prazo": orders_raw["due_on"],
            "qtd_itens": orders_raw["item_count"],
            "valor_acordado_brl": orders_raw["order_total_cents"].map(_cents_to_reais),
            "custo_base_estimado_brl": orders_raw["cost_base_total_cents"].map(_cents_to_reais),
            "taxas_estimadas_brl": orders_raw["estimated_fee_total_cents"].map(_cents_to_reais),
            "contribuicao_estimada_brl": orders_raw["estimated_contribution_cents"].map(
                _cents_to_reais
            ),
            "margem_estimada_pct": [
                _margin_fraction(int(c), int(t))
                for c, t in zip(
                    orders_raw["estimated_contribution_cents"],
                    orders_raw["order_total_cents"],
                    strict=True,
                )
            ],
            "recebido_liquido_brl": orders_raw["net_received_cents"].map(_cents_to_reais),
            "saldo_a_receber_brl": orders_raw["receivable_cents"].map(_cents_to_reais),
            "valor_retido_cancelado_brl": orders_raw["retained_reconciliation_cents"].map(
                _cents_to_reais
            ),
            "observacoes": orders_raw["notes"],
        }
    )

    itens_df = pd.DataFrame(
        {
            "item_id": items_raw["item_id"],
            "pedido_id": items_raw["order_id"],
            "cliente": items_raw["customer_name"],
            "etapa": items_raw["current_stage"].map(lambda s: STAGE_LABELS_PT.get(s, s)),
            "data_confirmacao": items_raw["confirmed_on"],
            "descricao": items_raw["description"],
            "quantidade": items_raw["quantity"],
            "preco_lote_brl": items_raw["line_total_cents"].map(_cents_to_reais),
            "custo_base_brl": items_raw["cost_base_cents"].map(_cents_to_reais),
            "taxa_variavel_pct": items_raw["variable_rate_bps"].map(_bps_to_fraction),
            "taxa_estimada_brl": items_raw["estimated_fee_cents"].map(_cents_to_reais),
            "contribuicao_estimada_brl": items_raw["estimated_contribution_cents"].map(
                _cents_to_reais
            ),
            "margem_estimada_pct": [
                _margin_fraction(int(c), int(t))
                for c, t in zip(
                    items_raw["estimated_contribution_cents"],
                    items_raw["line_total_cents"],
                    strict=True,
                )
            ],
        }
    )

    pagamentos_df = pd.DataFrame(
        {
            "pagamento_id": payments_raw["payment_id"],
            "pedido_id": payments_raw["order_id"],
            "cliente": payments_raw["customer_name"],
            "etapa_pedido": payments_raw["order_stage"].map(lambda s: STAGE_LABELS_PT.get(s, s)),
            "tipo": payments_raw["kind"].map(
                lambda k: "Recebimento" if k == "receipt" else "Estorno"
            ),
            "valor_brl": payments_raw["amount_cents"].map(_cents_to_reais),
            "valor_assinado_brl": payments_raw["signed_amount_cents"].map(_cents_to_reais),
            "metodo": payments_raw["method"],
            "data_movimento": payments_raw["occurred_on"],
            "observacoes": payments_raw["notes"],
        }
    )

    despesas_df = pd.DataFrame(
        {
            "despesa_id": expenses_raw["expense_id"],
            "pedido_id": expenses_raw["order_id"],
            "categoria": expenses_raw["category"],
            "descricao": expenses_raw["description"],
            "valor_brl": expenses_raw["amount_cents"].map(_cents_to_reais),
            "data_pagamento": expenses_raw["paid_on"],
            "observacoes": expenses_raw["notes"],
        }
    )

    estoque_df = pd.DataFrame(
        {
            "material_id": stock_raw["material_id"],
            "nome": stock_raw["name"],
            "categoria": stock_raw["category"],
            "unidade": stock_raw["unit"],
            "saldo": stock_raw["balance_milli"].map(_milli_to_unit),
            "minimo": stock_raw["min_qty_milli"].map(_milli_to_unit),
            "custo_referencia_brl": stock_raw["reference_unit_cost_cents"].map(
                lambda v: _cents_to_reais(int(v)) if pd.notna(v) else None
            ),
            "ativo": stock_raw["active"].map(lambda a: "Sim" if int(a) == 1 else "Não"),
            "abaixo_minimo": stock_raw["below_minimum"].map(
                lambda b: "Sim" if int(b) == 1 else "Não"
            ),
        }
    )

    movimentacoes_df = pd.DataFrame(
        {
            "movimento_id": movements_raw["movement_id"],
            "material_id": movements_raw["material_id"],
            "material": movements_raw["material_name"],
            "unidade": movements_raw["unit"],
            "item_pedido_id": movements_raw["order_item_id"],
            "tipo": movements_raw["kind"],
            "quantidade_assinada": movements_raw["signed_qty_milli"].map(_milli_to_unit),
            "custo_unitario_brl": movements_raw["unit_cost_cents"].map(
                lambda v: _cents_to_reais(int(v)) if pd.notna(v) else None
            ),
            "motivo": movements_raw["reason"],
            "ocorrido_em_utc": movements_raw["occurred_at"],
        }
    )

    dicionario_df = _build_dicionario_df()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp.xlsx")
    if tmp_path.exists():
        tmp_path.unlink()

    try:
        with pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
            resumo_df.to_excel(writer, sheet_name="Resumo", index=False)
            pedidos_df.to_excel(writer, sheet_name="Pedidos", index=False)
            itens_df.to_excel(writer, sheet_name="Itens", index=False)
            pagamentos_df.to_excel(writer, sheet_name="Pagamentos", index=False)
            despesas_df.to_excel(writer, sheet_name="Despesas", index=False)
            estoque_df.to_excel(writer, sheet_name="Estoque", index=False)
            movimentacoes_df.to_excel(writer, sheet_name="MovimentacoesEstoque", index=False)
            dicionario_df.to_excel(writer, sheet_name="DicionarioDados", index=False)

            wb = writer.book
            ws_resumo = wb["Resumo"]
            _style_sheet(ws_resumo, enable_filter=False)
            for row_idx in (5, 6, 7, 8, 10, 11, 12, 13, 14, 18, 20):
                cell = ws_resumo.cell(row=row_idx, column=2)
                if isinstance(cell.value, (int, float)):
                    cell.number_format = _BRL_FORMAT
            pct_cell = ws_resumo.cell(row=9, column=2)
            if isinstance(pct_cell.value, (int, float)):
                pct_cell.number_format = _PCT_FORMAT

            _style_sheet(wb["Pedidos"], brl_cols={8, 9, 10, 11, 13, 14, 15}, pct_cols={12})
            _style_sheet(wb["Itens"], brl_cols={8, 9, 11, 12}, pct_cols={10, 13})
            _style_sheet(wb["Pagamentos"], brl_cols={6, 7})
            _style_sheet(wb["Despesas"], brl_cols={5})
            _style_sheet(wb["Estoque"], qty_cols={5, 6}, brl_cols={7})
            _style_sheet(wb["MovimentacoesEstoque"], qty_cols={7}, brl_cols={8})
            _style_sheet(wb["DicionarioDados"])

        os.replace(tmp_path, output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return output_path
