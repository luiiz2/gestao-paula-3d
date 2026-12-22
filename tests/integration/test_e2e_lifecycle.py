"""Testes E2E: ciclo completo de encomenda, persistência entre sessões e exportação V2 via UI."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest
from streamlit.testing.v1 import AppTest

from application.services.customers import create_customer, list_customers
from application.services.finance import record_payment
from application.services.materials import (
    create_material,
    get_balance,
    register_movement,
    register_purchase_entry,
)
from application.services.orders import (
    OrderItemInput,
    change_stage,
    confirm_order,
    create_order,
    get_order_detail,
    update_quote_order,
)
from domain.pricing import CostInputs
from infrastructure.backup import create_backup, restore_backup, verify_database
from infrastructure.config import resolve_app_paths
from infrastructure.db import connection_scope, migrate
from infrastructure.logging_config import close_logging_handlers
from reporting.bi_etl import export_bi_star_schema
from reporting.excel import export_xlsx
from reporting.metrics import build_dashboard
from tests.fixtures.synthetic_data import seed_synthetic_database

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_full_order_lifecycle_e2e_backup_restore_and_exports(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "paula3d.db"
    migrate(db_path)

    # 1. Cliente
    customer = create_customer(db_path, name="Cliente E2E", phone="11911112222")

    # 2. Material + compra com despesa vinculada
    pla = create_material(
        db_path,
        name="PLA Cinza",
        category="Filamento",
        unit="g",
        min_qty_milli=200_000,
        reference_unit_cost_cents=10_000,
    )
    register_purchase_entry(
        db_path,
        material_id=pla.id,
        qty_milli=1_000_000,
        unit_cost_cents=10_000,
        record_expense=True,
        expense_amount_cents=10_000,
        expense_paid_on="2026-12-01",
    )

    # 3. Orçamento inicial + revisão explícita antes de confirmar
    ref_inputs = CostInputs(
        filament_grams=Decimal("80"),
        filament_price_per_kg_cents=10_000,
        other_materials_cents=500,
        printer_power_watts=Decimal("120"),
        print_hours=Decimal("4"),
        energy_tariff_per_kwh_cents=100,
        modeling_hours=Decimal("1"),
        labor_rate_per_hour_cents=3_000,
    )
    order = create_order(
        db_path,
        customer_id=customer.id,
        ordered_on="2026-12-02",
        due_on="2026-12-10",
        items=[OrderItemInput("Suporte Inicial", 1, 9_000, ref_inputs, variable_rate_bps=1_000)],
    )
    order = update_quote_order(
        db_path,
        order.order.id,
        ordered_on="2026-12-02",
        due_on="2026-12-10",
        notes="Revisado com cliente",
        items=[
            OrderItemInput("Luminária Ref 10%", 1, 10_000, ref_inputs, variable_rate_bps=1_000),
            OrderItemInput("Kit 3 peças", 3, 5_000, CostInputs(), variable_rate_bps=0),
        ],
    )

    # 4. Confirmação com sinal (R$ 40,00)
    confirm_order(
        db_path,
        order.order.id,
        confirmed_on="2026-12-03",
        initial_payment_cents=4_000,
        initial_payment_method="Pix",
    )

    # 5. Produção: pulo + reabertura + avanço até entregue
    change_stage(db_path, order.order.id, to_stage="impressao", reason="Arquivo enviado")
    register_movement(
        db_path,
        material_id=pla.id,
        kind="consumo",
        signed_qty_milli=-80_000,
        order_item_id=order.items[0].id,
        reason="Impressão principal",
    )
    register_movement(
        db_path,
        material_id=pla.id,
        kind="perda",
        signed_qty_milli=-10_000,
        order_item_id=order.items[0].id,
        reason="Suporte descartado",
    )
    change_stage(db_path, order.order.id, to_stage="embalagem", reason="Sem pintura")
    change_stage(db_path, order.order.id, to_stage="impressao", reason="Refazer base")
    change_stage(db_path, order.order.id, to_stage="pronto", reason="Finalizado")
    change_stage(db_path, order.order.id, to_stage="entregue")

    # 6. Pagamento final (R$ 110,00 -> total R$ 150,00, saldo 0)
    record_payment(
        db_path,
        order_id=order.order.id,
        amount_cents=11_000,
        method="Pix",
        occurred_on="2026-12-09",
    )

    detail = get_order_detail(db_path, order.order.id)
    assert detail.order.current_stage == "entregue"
    assert detail.order_total_cents == 15_000
    assert detail.net_received_cents == 15_000
    assert detail.receivable_cents == 0
    assert detail.estimated_contribution_cents == 4_652 + 5_000
    assert len(detail.stage_events) == 7
    assert get_balance(db_path, pla.id) == 910_000

    # 7. Painel reconciliado + XLSX V1 + Modelo Estrela V2
    dash = build_dashboard(db_path, reference_date=date(2026, 12, 22))
    assert dash.contracted_cents == 15_000
    assert dash.estimated_contribution_cents == 9_652
    assert dash.net_receipts_cents == 15_000
    assert dash.expenses_cents == 10_000
    assert dash.cash_flow_cents == 5_000

    xlsx_path = tmp_path / "exports" / "e2e_v1.xlsx"
    export_xlsx(db_path, xlsx_path, reference_date=date(2026, 12, 22))
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    assert wb["Resumo"]["B5"].value == 150.00
    wb.close()

    bi_res = export_bi_star_schema(db_path, tmp_path / "exports" / "bi_v2", mode="portfolio")
    assert bi_res.report.ok is True
    assert bi_res.report.reconciled_cash_flow_cents == 5_000

    # 8. Backup e restauração em arquivo isolado preservando tudo
    bkp_path = tmp_path / "backups" / "e2e.db"
    restored_path = tmp_path / "restored" / "paula3d.db"
    create_backup(db_path, bkp_path)
    restore_backup(bkp_path, restored_path)
    assert verify_database(restored_path).ok is True
    with connection_scope(restored_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM stage_events;").fetchone()[0] == 7
        assert conn.execute("SELECT COUNT(*) FROM stock_movements;").fetchone()[0] == 3
    assert get_balance(restored_path, pla.id) == 910_000


def test_persistence_across_two_apptest_sessions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "persist_demo"
    paths = resolve_app_paths(base_dir=data_dir)
    monkeypatch.setenv("PAULA3D_DATA_DIR", str(data_dir))

    try:
        # Sessão 1: abre app novo, cria cliente pela UI e encerra
        at1 = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=20)
        at1.radio(key="nav_page").set_value("Clientes").run(timeout=20)
        at1.text_input(key="new_cust_name").input("Cliente Persistente")
        next(b for b in at1.button if b.label == "Cadastrar cliente").click().run(timeout=20)
        assert not at1.exception
        assert any("Cliente Persistente" in s.value for s in at1.success)

        # Sessão 2: nova instância do AppTest reabre o mesmo diretório
        at2 = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=20)
        assert not at2.exception
        at2.radio(key="nav_page").set_value("Clientes").run(timeout=20)
        assert not at2.exception
        assert [c.name for c in list_customers(paths.db_path)] == ["Cliente Persistente"]
    finally:
        close_logging_handlers()


def test_reports_page_exports_v2_star_schema_via_ui(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "rep_v2_demo"
    paths = resolve_app_paths(base_dir=data_dir)
    seed_synthetic_database(paths.db_path)
    monkeypatch.setenv("PAULA3D_DATA_DIR", str(data_dir))

    try:
        at = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=20)
        at.radio(key="nav_page").set_value("Relatórios").run(timeout=20)
        assert not at.exception

        export_btn = next(
            b for b in at.button if "Modelo Estrela" in b.label
        )
        export_btn.click().run(timeout=20)
        assert not at.exception
        assert any("Modelo Estrela V2 gerado" in s.value for s in at.success)
        bi_dirs = list(paths.exports_dir.glob("bi_v2_portfolio_*"))
        assert len(bi_dirs) == 1
        assert (bi_dirs[0] / "paula3d_modelo_estrela_portfolio.xlsx").is_file()
        assert (bi_dirs[0] / "validation_report.json").is_file()
    finally:
        close_logging_handlers()
