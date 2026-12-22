"""Testes de benchmark RNF05 (5.000 pedidos/itens), logging sem PII e AppTest das 8 páginas."""

from __future__ import annotations

import platform
import time
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from application.services.customers import create_customer
from application.services.orders import OrderItemInput, create_order, list_orders
from domain.pricing import CostInputs
from infrastructure.config import resolve_app_paths
from infrastructure.db import connection_scope, migrate, transaction
from infrastructure.logging_config import close_logging_handlers, configure_logging
from reporting.metrics import build_dashboard
from tests.fixtures.synthetic_data import seed_synthetic_database

REPO_ROOT = Path(__file__).resolve().parents[2]
ALL_PAGES = (
    "Visão geral",
    "Clientes",
    "Pedidos",
    "Produção",
    "Materiais",
    "Financeiro",
    "Relatórios",
    "Configurações/backup",
)


def test_logging_excludes_pii_fields(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    log_path = configure_logging(tmp_path / "logs")
    try:
        cust = create_customer(
            db_path,
            name="MariaSecretaPII",
            phone="11988887777",
            notes="ObservacaoPrivadaXYZ",
        )
        create_order(
            db_path,
            customer_id=cust.id,
            ordered_on="2026-12-21",
            notes="NotaConfidencialPedido",
            items=[OrderItemInput("ItemSigiloso", 1, 5_000, CostInputs())],
        )
    finally:
        close_logging_handlers()

    content = log_path.read_text(encoding="utf-8")
    assert "event=customer_created" in content
    assert "event=order_created" in content
    for secret in ("MariaSecretaPII", "11988887777", "ObservacaoPrivadaXYZ", "NotaConfidencial"):
        assert secret not in content


def test_benchmark_5000_orders_meets_rnf05(tmp_path: Path) -> None:
    db_path = tmp_path / "bench.db"
    migrate(db_path)
    now_iso = "2026-12-21T12:00:00+00:00"
    n_orders = 5_000

    with connection_scope(db_path) as conn, transaction(conn, immediate=True):
        customers = [(f"Cliente {i}", None, "", 1, now_iso) for i in range(100)]
        conn.executemany(
            "INSERT INTO customers (name, phone, notes, active, created_at) "
            "VALUES (?, ?, ?, ?, ?);",
            customers,
        )
        stages = ("confirmado", "impressao", "pronto", "entregue", "orcamento")
        orders_rows = []
        for i in range(n_orders):
            stage = stages[i % len(stages)]
            month = (i % 12) + 1
            day = (i % 28) + 1
            date_iso = f"2026-{month:02d}-{day:02d}"
            confirmed_on = None if stage == "orcamento" else date_iso
            orders_rows.append(
                ((i % 100) + 1, stage, date_iso, confirmed_on, date_iso, "", now_iso, now_iso)
            )
        conn.executemany(
            """
            INSERT INTO orders (
                customer_id, current_stage, ordered_on, confirmed_on,
                due_on, notes, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            orders_rows,
        )
        items_rows = [
            (i + 1, f"Peça {i}", 1, 10_000, '{"schema_version": 1}', 4_348, 1_000, 1_000)
            for i in range(n_orders)
        ]
        conn.executemany(
            """
            INSERT INTO order_items (
                order_id, description, quantity, line_total_cents,
                quote_snapshot_json, cost_base_cents, variable_rate_bps, estimated_fee_cents
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            items_rows,
        )
        payments_rows = [
            (i + 1, "receipt", 5_000, "Pix", "2026-06-15", "", now_iso)
            for i in range(n_orders)
            if stages[i % len(stages)] != "orcamento"
        ]
        conn.executemany(
            """
            INSERT INTO payments (
                order_id, kind, amount_cents, method, occurred_on, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            payments_rows,
        )
        expenses_rows = [
            (None, "Compra de material", f"Compra {i}", 2_000, "2026-06-15", "", now_iso)
            for i in range(500)
        ]
        conn.executemany(
            """
            INSERT INTO expenses (
                order_id, category, description, amount_cents, paid_on, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            expenses_rows,
        )
        materials_rows = [
            (f"Filamento {i}", "Filamento", "g", 100_000, 10_000, 1, now_iso) for i in range(20)
        ]
        conn.executemany(
            """
            INSERT INTO materials (
                name, category, unit, min_qty_milli,
                reference_unit_cost_cents, active, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            materials_rows,
        )
        movements_rows = [
            ((i % 20) + 1, None, "entrada", 500_000, 10_000, "Compra lote", now_iso)
            for i in range(100)
        ]
        conn.executemany(
            """
            INSERT INTO stock_movements (
                material_id, order_item_id, kind, signed_qty_milli,
                unit_cost_cents, reason, occurred_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            movements_rows,
        )

    t0 = time.perf_counter()
    metrics = build_dashboard(db_path, reference_date=date(2026, 12, 21))
    dash_elapsed = time.perf_counter() - t0

    t1 = time.perf_counter()
    rows = list_orders(db_path)
    list_elapsed = time.perf_counter() - t1

    print(
        f"\n[RNF05 Benchmark] {platform.platform()} | "
        f"build_dashboard={dash_elapsed * 1000:.1f} ms | "
        f"list_orders={list_elapsed * 1000:.1f} ms"
    )

    assert metrics.confirmed_orders_count == 4_000
    assert metrics.contracted_cents == 4_000 * 10_000
    assert metrics.estimated_contribution_cents == 4_000 * 4_652
    assert len(rows) == n_orders
    assert dash_elapsed < 2.0, f"build_dashboard excedeu 2s: {dash_elapsed:.3f}s"
    assert list_elapsed < 2.0, f"list_orders excedeu 2s: {list_elapsed:.3f}s"


def test_apptest_all_8_pages_and_basic_interactions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "paula_ui_demo"
    paths = resolve_app_paths(base_dir=data_dir)
    seed_synthetic_database(paths.db_path)
    monkeypatch.setenv("PAULA3D_DATA_DIR", str(data_dir))

    try:
        at = AppTest.from_file(str(REPO_ROOT / "app.py")).run(timeout=20)
        assert not at.exception

        for page_name in ALL_PAGES:
            at.radio(key="nav_page").set_value(page_name).run(timeout=20)
            assert not at.exception, f"Exceção na página {page_name}: {at.exception}"

        # Interação real: criar novo cliente pela UI
        at.radio(key="nav_page").set_value("Clientes").run(timeout=20)
        at.text_input(key="new_cust_name").input("Cliente UI Teste")
        create_cust_btn = next(b for b in at.button if b.label == "Cadastrar cliente")
        create_cust_btn.click().run(timeout=20)
        assert not at.exception
        assert any("Cliente UI Teste" in s.value for s in at.success)

        # Interação real: criar backup manual pela página Configurações/backup
        at.radio(key="nav_page").set_value("Configurações/backup").run(timeout=20)
        backup_btn = next(
            b for b in at.button if "Criar backup consistente" in b.label
        )
        backup_btn.click().run(timeout=20)
        assert not at.exception
        assert len(list(paths.backups_dir.glob("manual_backup_*.db"))) == 1
    finally:
        close_logging_handlers()
