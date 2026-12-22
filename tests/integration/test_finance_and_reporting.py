"""Testes de integração do financeiro, reconciliação de painel e exportação XLSX."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from application.services.admin import (
    PricingDefaults,
    get_payment_methods,
    get_pricing_defaults,
    save_payment_methods,
    save_pricing_defaults,
)
from application.services.customers import create_customer
from application.services.finance import (
    get_order_financial_summary,
    record_payment,
    record_refund,
)
from application.services.orders import (
    OrderItemInput,
    cancel_order,
    confirm_order,
    create_order,
)
from domain.pricing import CostInputs
from domain.validation import ValidationError
from infrastructure.db import migrate
from reporting.excel import export_xlsx
from reporting.metrics import build_dashboard
from tests.fixtures.synthetic_data import SYNTHETIC_REFERENCE_DATE_ISO, seed_synthetic_database


def test_payment_partial_refund_and_stage_blocking_rules(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    customer = create_customer(db_path, name="Cliente Financeiro")

    order = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-01",
        items=[OrderItemInput("Peça", 1, 10_000, CostInputs())],
    )

    # Orçamento bloqueia recebimento e estorno
    with pytest.raises(ValidationError, match="Orçamento"):
        record_payment(
            db_path,
            order_id=order.order.id,
            amount_cents=4_000,
            method="Pix",
            occurred_on="2026-12-01",
        )
    with pytest.raises(ValidationError, match="Orçamentos"):
        record_refund(
            db_path,
            order_id=order.order.id,
            amount_cents=1_000,
            method="Pix",
            occurred_on="2026-12-01",
        )

    # Confirma e aplica cenário da RFC-001: +40, +60 => saldo 0; -10 => saldo 10
    confirm_order(db_path, order.order.id, confirmed_on="2026-12-02")
    record_payment(
        db_path, order_id=order.order.id, amount_cents=4_000, method="Pix", occurred_on="2026-12-02"
    )
    record_payment(
        db_path, order_id=order.order.id, amount_cents=6_000, method="Pix", occurred_on="2026-12-03"
    )
    assert get_order_financial_summary(db_path, order.order.id).receivable_cents == 0

    # Exceder preço acordado é bloqueado
    with pytest.raises(ValidationError, match="excede"):
        record_payment(
            db_path,
            order_id=order.order.id,
            amount_cents=100,
            method="Pix",
            occurred_on="2026-12-04",
        )

    record_refund(
        db_path, order_id=order.order.id, amount_cents=1_000, method="Pix", occurred_on="2026-12-05"
    )
    assert get_order_financial_summary(db_path, order.order.id).receivable_cents == 1_000

    # Estorno acima do recebido líquido é bloqueado
    with pytest.raises(ValidationError, match="superior"):
        record_refund(
            db_path,
            order_id=order.order.id,
            amount_cents=9_100,
            method="Pix",
            occurred_on="2026-12-06",
        )

    # Cancelado bloqueia novos recebimentos, mas permite estornos até zerar saldo retido
    cancel_order(db_path, order.order.id, reason="Cliente cancelou")
    with pytest.raises(ValidationError, match="cancelado"):
        record_payment(
            db_path,
            order_id=order.order.id,
            amount_cents=500,
            method="Pix",
            occurred_on="2026-12-07",
        )
    summary = get_order_financial_summary(db_path, order.order.id)
    assert summary.receivable_cents == 0
    assert summary.retained_reconciliation_cents == 9_000

    record_refund(
        db_path, order_id=order.order.id, amount_cents=9_000, method="Pix", occurred_on="2026-12-08"
    )
    assert get_order_financial_summary(db_path, order.order.id).retained_reconciliation_cents == 0


def test_dashboard_reconciliation_and_xlsx_export_on_synthetic_data(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    seed_synthetic_database(db_path)
    ref_date = date.fromisoformat(SYNTHETIC_REFERENCE_DATE_ISO)

    # Período restrito somente à confirmação do pedido de referência (2026-12-02)
    ref_metrics = build_dashboard(
        db_path,
        start_date="2026-12-02",
        end_date="2026-12-02",
        reference_date=ref_date,
    )
    assert ref_metrics.confirmed_orders_count == 1
    assert ref_metrics.contracted_cents == 10_000
    assert ref_metrics.estimated_cost_base_cents == 4_348
    assert ref_metrics.estimated_fees_cents == 1_000
    assert ref_metrics.estimated_contribution_cents == 4_652
    assert ref_metrics.estimated_margin_pct == Decimal("46.52")
    # Caixa de 2026-12-02: sinal 4000, despesa tinta 3600 -> fluxo 400
    assert ref_metrics.net_receipts_cents == 4_000
    assert ref_metrics.expenses_cents == 3_600
    assert ref_metrics.cash_flow_cents == 400

    # Visão total: pedidos confirmados não cancelados = ref(10000) + lote(5000) + pronto(8000)
    total_metrics = build_dashboard(db_path, reference_date=ref_date)
    assert total_metrics.confirmed_orders_count == 3
    assert total_metrics.contracted_cents == 23_000
    assert total_metrics.open_quotes_count == 1
    assert total_metrics.active_orders_count == 2  # lote + pronto
    assert total_metrics.overdue_orders_count == 2  # ambos com prazo anterior a 2026-12-21
    # A receber: lote(3000) + pronto(8000) = 11000; retido cancelado = 2000
    assert total_metrics.total_receivable_cents == 11_000
    assert total_metrics.cancelled_retained_count == 1
    assert total_metrics.cancelled_retained_cents == 2_000
    assert total_metrics.low_stock_materials_count == 1  # PLA Preto (250g <= 300g)
    # Recebimentos: 4000 + 6000 + 2000 + 3000 = 15000; estornos: 1000 => líquido 14000
    # Despesas: 10000 + 3600 + 7000 + 2500 = 23100 => caixa -9100
    assert total_metrics.receipts_cents == 15_000
    assert total_metrics.refunds_cents == 1_000
    assert total_metrics.net_receipts_cents == 14_000
    assert total_metrics.expenses_cents == 23_100
    assert total_metrics.cash_flow_cents == -9_100

    # Exportação XLSX e conferência estrutural/numérica
    xlsx_path = tmp_path / "exports" / "relatorio_v1.xlsx"
    export_xlsx(db_path, xlsx_path, reference_date=ref_date)
    assert xlsx_path.is_file()

    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    expected_sheets = {
        "Resumo",
        "Pedidos",
        "Itens",
        "Pagamentos",
        "Despesas",
        "Estoque",
        "MovimentacoesEstoque",
        "DicionarioDados",
    }
    assert expected_sheets.issubset(set(wb.sheetnames))

    ws_pag = wb["Pagamentos"]
    signed_sum = sum(
        ws_pag.cell(row=r, column=7).value or 0 for r in range(2, ws_pag.max_row + 1)
    )
    assert round(signed_sum, 2) == 140.00

    ws_desp = wb["Despesas"]
    exp_sum = sum(
        ws_desp.cell(row=r, column=5).value or 0 for r in range(2, ws_desp.max_row + 1)
    )
    assert round(exp_sum, 2) == 231.00

    ws_est = wb["Estoque"]
    stock_by_name = {
        ws_est.cell(row=r, column=2).value: (
            ws_est.cell(row=r, column=5).value,
            ws_est.cell(row=r, column=9).value,
        )
        for r in range(2, ws_est.max_row + 1)
    }
    assert stock_by_name["PLA Branco (Demo)"] == (905, "Não")
    assert stock_by_name["PLA Preto (Demo)"] == (250, "Sim")
    assert stock_by_name["Tinta Acrílica Fosca (Demo)"] == (200, "Não")
    assert stock_by_name["Caixa Kraft P (Demo)"] == (19, "Não")

    ws_dict = wb["DicionarioDados"]
    assert ws_dict.max_row > 5
    wb.close()

    # Exportação filtrada por período separa confirmed_on de datas de caixa
    filtered_xlsx = tmp_path / "exports" / "filtrado.xlsx"
    export_xlsx(
        db_path,
        filtered_xlsx,
        start_date="2026-12-02",
        end_date="2026-12-02",
        reference_date=ref_date,
    )
    wb_f = openpyxl.load_workbook(filtered_xlsx, data_only=True)
    assert wb_f["Pedidos"].max_row == 2  # cabeçalho + 1 pedido confirmado em 2026-12-02
    assert wb_f["Resumo"]["B8"].value == 46.52  # contribuição estimada do caso 10%
    assert round(wb_f["Resumo"]["B9"].value, 4) == 0.4652
    wb_f.close()


def test_admin_settings_round_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)

    defaults = get_pricing_defaults(db_path)
    assert defaults.labor_rate_per_hour_cents == 0

    saved = save_pricing_defaults(
        db_path,
        PricingDefaults(
            printer_power_watts=Decimal("135"),
            energy_tariff_per_kwh_cents=95,
            labor_rate_per_hour_cents=3_500,
            machine_wear_rate_per_hour_cents=200,
            default_variable_rate_bps=1_200,
            default_target_margin_bps=4_500,
        ),
    )
    assert get_pricing_defaults(db_path) == saved

    save_payment_methods(db_path, ["Pix", "Pix", "  Dinheiro ", ""])
    assert get_payment_methods(db_path) == ["Pix", "Dinheiro"]

    with pytest.raises(ValidationError):
        save_pricing_defaults(
            db_path,
            PricingDefaults(default_variable_rate_bps=6_000, default_target_margin_bps=4_000),
        )
