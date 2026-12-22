"""Testes de integração do ETL analítico V2 (Modelo Estrela, privacidade e reconciliação)."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

from reporting.bi_etl import (
    PORTFOLIO_TABLES,
    PRIVATE_TABLES,
    build_star_schema,
    export_bi_star_schema,
)
from reporting.metrics import build_dashboard
from tests.fixtures.synthetic_data import seed_synthetic_database

REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_PII_TOKENS = (
    "Ana Sintética",
    "Bruno Exemplo",
    "Carla Modelo",
    "Cliente Arquivado Demo",
    "11900000001",
    "11900000002",
    "11900000009",
)


def test_star_schema_portfolio_and_private_modes(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    seed_synthetic_database(db_path)
    dash = build_dashboard(db_path)

    # Modo portfolio (anonimizado)
    out_port = tmp_path / "bi_portfolio"
    res_port = export_bi_star_schema(db_path, out_port, mode="portfolio")
    assert res_port.report.ok is True
    assert set(res_port.csv_paths.keys()) == set(PORTFOLIO_TABLES)
    assert "DimCliente" not in res_port.csv_paths
    assert res_port.xlsx_path is not None and res_port.xlsx_path.is_file()
    assert res_port.report_path.is_file()

    # Reconciliação exata com painel V1 e taxa de conversão
    assert res_port.report.reconciled_contracted_cents == dash.contracted_cents
    assert res_port.report.reconciled_contribution_cents == dash.estimated_contribution_cents
    assert res_port.report.reconciled_net_receipts_cents == dash.net_receipts_cents
    assert res_port.report.reconciled_expenses_cents == dash.expenses_cents
    assert res_port.report.reconciled_cash_flow_cents == dash.cash_flow_cents
    assert res_port.report.total_orders == 5
    assert res_port.report.ever_confirmed_orders == 4
    assert res_port.report.effective_confirmed_orders == 3
    assert res_port.report.quote_conversion_rate_pct == "80.00"
    assert res_port.report.effective_conversion_rate_pct == "60.00"

    # Zero vazamento de PII e zero sufixo '.0' em colunas de chave inteira anulável nos CSVs
    int_key_cols = {
        "confirmed_date_key",
        "due_date_key",
        "order_id",
        "order_item_id",
        "reference_unit_cost_cents",
        "unit_cost_cents",
    }
    for name, csv_path in res_port.csv_paths.items():
        text = csv_path.read_text(encoding="utf-8")
        for secret in SYNTHETIC_PII_TOKENS:
            assert secret not in text, f"Vazamento de '{secret}' em {name}.csv"
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                for col in int_key_cols.intersection(row.keys()):
                    val = row[col]
                    if val != "":
                        assert not val.endswith(".0"), f"Sufixo .0 em {name}.{col}: {val!r}"

    # Verifica XLSX do Modelo Estrela
    wb = openpyxl.load_workbook(res_port.xlsx_path, data_only=True)
    assert set(PORTFOLIO_TABLES).issubset(set(wb.sheetnames))
    assert "ValidacaoReconciliacao" in wb.sheetnames
    wb.close()

    # Modo privado (inclui DimCliente)
    tables_priv, report_priv = build_star_schema(db_path, mode="private")
    assert report_priv.ok is True
    assert set(tables_priv.keys()) == set(PRIVATE_TABLES)
    assert len(tables_priv["DimCliente"]) == 4

    # Confere caso de referência 10% (R$ 46,52) e lote 3x R$ 50,00 (R$ 50,00 exato)
    fato_item = tables_priv["FatoPedidoItem"]
    ref_row = fato_item[fato_item["order_id"] == 1].iloc[0]
    assert int(ref_row["estimated_contribution_cents"]) == 4_652
    assert Decimal(str(ref_row["estimated_contribution_brl"])) == Decimal("46.52")
    lote_row = fato_item[fato_item["order_id"] == 2].iloc[0]
    assert int(lote_row["quantity"]) == 3
    assert int(lote_row["line_total_cents"]) == 5_000


def test_portfolio_privacy_audit_blocks_pii_leak_in_expense_description(tmp_path: Path) -> None:
    from application.services.finance import add_expense

    db_path = tmp_path / "leak.db"
    seed_synthetic_database(db_path)
    add_expense(
        db_path,
        category="Outros",
        description="Reembolso para Ana Sintética",
        amount_cents=500,
        paid_on="2026-12-18",
    )
    with pytest.raises(RuntimeError, match="PII"):
        build_star_schema(db_path, mode="portfolio")


def test_versioned_sample_bi_synthetic_dataset_is_valid() -> None:
    sample_dir = REPO_ROOT / "sample_data" / "bi_synthetic"
    assert sample_dir.is_dir(), "sample_data/bi_synthetic deve existir"
    report_path = sample_dir / "validation_report.json"
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is True
    assert report["mode"] == "portfolio"
    assert "DimCliente" not in report["row_counts"]

    for table_name in PORTFOLIO_TABLES:
        csv_file = sample_dir / f"{table_name}.csv"
        assert csv_file.is_file()
        text = csv_file.read_text(encoding="utf-8")
        for secret in SYNTHETIC_PII_TOKENS:
            assert secret not in text

    assert (sample_dir / "paula3d_modelo_estrela_portfolio.xlsx").is_file()
