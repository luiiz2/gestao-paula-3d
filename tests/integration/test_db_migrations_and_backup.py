"""Testes de integração de migrações, constraints SQLite, backup/restauração e app."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from infrastructure.backup import create_backup, restore_backup, verify_database
from infrastructure.db import (
    MIGRATIONS_DIR,
    connection_scope,
    get_applied_migrations,
    migrate,
    transaction,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_TABLES = {
    "schema_migrations",
    "customers",
    "orders",
    "order_items",
    "stage_events",
    "materials",
    "stock_movements",
    "payments",
    "expenses",
    "settings",
}
EXPECTED_INDEXES = {
    "idx_orders_customer_id",
    "idx_orders_stage_due_on",
    "idx_orders_confirmed_on",
    "idx_order_items_order_id",
    "idx_stage_events_order_changed",
    "idx_stock_movements_material_occurred",
    "idx_payments_order_occurred",
    "idx_expenses_paid_on",
}


def test_migrate_creates_schema_and_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    first = migrate(db_path)
    second = migrate(db_path)

    assert first == ["001_initial"]
    assert second == []

    with connection_scope(db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        }
        indexes = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%';"
            ).fetchall()
        }
        assert EXPECTED_TABLES.issubset(tables)
        assert EXPECTED_INDEXES.issubset(indexes)
        assert get_applied_migrations(conn) == ["001_initial"]
        assert conn.execute("PRAGMA foreign_keys;").fetchone()[0] == 1


def test_foreign_keys_and_check_constraints(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    migrate(db_path)
    now_iso = "2026-12-21T23:00:00+00:00"

    with connection_scope(db_path) as conn:
        # FK inexistente falha
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO orders
                    (customer_id, current_stage, ordered_on, confirmed_on, created_at, updated_at)
                VALUES (?, 'orcamento', '2026-12-21', NULL, ?, ?);
                """,
                (999, now_iso, now_iso),
            )

        # Cria cliente válido
        cursor = conn.execute(
            "INSERT INTO customers (name, created_at) VALUES ('Cliente Teste', ?);",
            (now_iso,),
        )
        customer_id = cursor.lastrowid

        # Orçamento rejeita confirmed_on preenchido
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO orders
                    (customer_id, current_stage, ordered_on, confirmed_on, created_at, updated_at)
                VALUES (?, 'orcamento', '2026-12-21', '2026-12-21', ?, ?);
                """,
                (customer_id, now_iso, now_iso),
            )

        # Confirmado rejeita confirmed_on NULL
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO orders
                    (customer_id, current_stage, ordered_on, confirmed_on, created_at, updated_at)
                VALUES (?, 'confirmado', '2026-12-21', NULL, ?, ?);
                """,
                (customer_id, now_iso, now_iso),
            )

        # Pedido válido impede deletar cliente (ON DELETE RESTRICT)
        conn.execute(
            """
            INSERT INTO orders
                (customer_id, current_stage, ordered_on, confirmed_on, created_at, updated_at)
            VALUES (?, 'confirmado', '2026-12-21', '2026-12-21', ?, ?);
            """,
            (customer_id, now_iso, now_iso),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("DELETE FROM customers WHERE id = ?;", (customer_id,))

        # Material em unidade 'un' rejeita min_qty_milli fracionado
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO materials (name, unit, min_qty_milli, created_at)
                VALUES ('Caixa', 'un', 500, ?);
                """,
                (now_iso,),
            )

        mat_cursor = conn.execute(
            """
            INSERT INTO materials (name, unit, min_qty_milli, created_at)
            VALUES ('PLA Branco', 'g', 100000, ?);
            """,
            (now_iso,),
        )
        material_id = mat_cursor.lastrowid

        # Movimento de consumo rejeita quantidade positiva
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO stock_movements (material_id, kind, signed_qty_milli, occurred_at)
                VALUES (?, 'consumo', 80000, ?);
                """,
                (material_id, now_iso),
            )


def test_migration_rollback_and_pre_migration_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "paula3d.db"
    backup_dir = tmp_path / "backups"
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    shutil.copy(MIGRATIONS_DIR / "001_initial.sql", migrations_dir / "001_initial.sql")

    assert migrate(db_path, migrations_dir=migrations_dir, backup_dir=backup_dir) == ["001_initial"]
    assert list(backup_dir.glob("*.db")) == []

    # Adiciona migração sintética que cria uma tabela e falha logo depois
    broken = migrations_dir / "002_broken.sql"
    broken.write_text(
        "CREATE TABLE should_rollback (id INTEGER PRIMARY KEY);\n"
        "INSERT INTO non_existent_table VALUES (1);\n",
        encoding="utf-8",
    )

    with pytest.raises(sqlite3.OperationalError):
        migrate(db_path, migrations_dir=migrations_dir, backup_dir=backup_dir)

    backups = list(backup_dir.glob("pre_migration_*.db"))
    assert len(backups) == 1
    assert verify_database(backups[0]).ok is True

    with connection_scope(db_path) as conn:
        assert get_applied_migrations(conn) == ["001_initial"]
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'should_rollback';"
        ).fetchone()
        assert table_exists is None


def test_backup_and_restore_preserve_data_and_integrity(tmp_path: Path) -> None:
    src_db = tmp_path / "src" / "paula3d.db"
    backup_file = tmp_path / "backups" / "copy.db"
    restored_db = tmp_path / "restored" / "paula3d.db"
    safety_dir = tmp_path / "safety"
    now_iso = "2026-12-21T23:10:00+00:00"

    migrate(src_db)
    with connection_scope(src_db) as conn, transaction(conn, immediate=True):
        cur = conn.execute(
            "INSERT INTO customers (name, phone, created_at) VALUES (?, ?, ?);",
            ("Maria Sintética", "11999990000", now_iso),
        )
        customer_id = cur.lastrowid
        ord_cur = conn.execute(
            """
            INSERT INTO orders
                (customer_id, current_stage, ordered_on, confirmed_on, created_at, updated_at)
            VALUES (?, 'confirmado', '2026-12-21', '2026-12-21', ?, ?);
            """,
            (customer_id, now_iso, now_iso),
        )
        order_id = ord_cur.lastrowid
        conn.execute(
            """
            INSERT INTO order_items
                (order_id, description, quantity, line_total_cents, quote_snapshot_json,
                 cost_base_cents, variable_rate_bps, estimated_fee_cents)
            VALUES (?, 'Kit 3 miniaturas', 3, 5000, '{"schema_version": 1}', 1500, 0, 0);
            """,
            (order_id,),
        )

    backup_result = create_backup(src_db, backup_file)
    assert backup_result.integrity.ok is True

    # Cria destino com dado antigo para validar cópia de segurança pré-restauração
    migrate(restored_db)
    restore_result = restore_backup(backup_file, restored_db, safety_backup_dir=safety_dir)
    assert restore_result.integrity.ok is True
    assert len(list(safety_dir.glob("pre_restore_*.db"))) == 1

    with connection_scope(restored_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM customers;").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM orders;").fetchone()[0] == 1
        item = conn.execute("SELECT line_total_cents FROM order_items;").fetchone()
        assert item["line_total_cents"] == 5000


def test_app_smoke_renders_without_exceptions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PAULA3D_DATA_DIR", str(tmp_path / "paula_data"))
    app_file = REPO_ROOT / "app.py"
    at = AppTest.from_file(str(app_file)).run(timeout=20)
    assert not at.exception
    assert (tmp_path / "paula_data" / "data" / "paula3d.db").is_file()
