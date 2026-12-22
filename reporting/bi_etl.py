"""ETL analítico V2: extração SQL/Pandas para Modelo Estrela com validação e reconciliação."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from domain.production import STAGE_LABELS_PT
from infrastructure.db import connection_scope
from reporting.metrics import build_dashboard
from reporting.queries import fetch_stock_balances_df

ExportMode = Literal["portfolio", "private"]

_MONTH_NAMES_PT: dict[int, str] = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}
_WEEKDAY_NAMES_PT: dict[int, str] = {
    0: "Segunda-feira",
    1: "Terça-feira",
    2: "Quarta-feira",
    3: "Quinta-feira",
    4: "Sexta-feira",
    5: "Sábado",
    6: "Domingo",
}

_HEADER_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="1F2937")
_BRL_FORMAT = '"R$" #,##0.00'
_QTY_FORMAT = "#,##0.000"

PORTFOLIO_TABLES: tuple[str, ...] = (
    "DimData",
    "DimMaterial",
    "DimProduto",
    "FatoPedidoItem",
    "FatoPagamento",
    "FatoDespesa",
    "FatoEstoque",
)
PRIVATE_TABLES: tuple[str, ...] = (
    "DimData",
    "DimMaterial",
    "DimProduto",
    "DimCliente",
    "FatoPedidoItem",
    "FatoPagamento",
    "FatoDespesa",
    "FatoEstoque",
)

EXPECTED_COLUMNS: dict[str, list[str]] = {
    "DimData": [
        "date_key",
        "date_iso",
        "year",
        "quarter",
        "month",
        "month_name_pt",
        "year_month",
        "day",
        "day_of_week",
        "day_name_pt",
        "is_weekend",
    ],
    "DimMaterial": [
        "material_key",
        "name",
        "category",
        "unit",
        "min_qty_milli",
        "min_qty_unit",
        "reference_unit_cost_cents",
        "reference_unit_cost_brl",
        "active",
    ],
    "DimProduto": [
        "product_key",
        "standardized_description",
        "item_occurrences",
    ],
    "DimCliente": [
        "customer_key",
        "customer_id",
        "name",
        "phone",
        "active",
        "created_at",
    ],
    "FatoPedidoItem": [
        "order_item_id",
        "order_id",
        "customer_key",
        "product_key",
        "ordered_date_key",
        "confirmed_date_key",
        "due_date_key",
        "current_stage",
        "stage_label_pt",
        "is_quote",
        "is_confirmed_effective",
        "was_confirmed",
        "is_cancelled",
        "is_delivered",
        "is_first_item_of_order",
        "quantity",
        "line_total_cents",
        "line_total_brl",
        "cost_base_cents",
        "cost_base_brl",
        "variable_rate_bps",
        "estimated_fee_cents",
        "estimated_fee_brl",
        "estimated_contribution_cents",
        "estimated_contribution_brl",
    ],
    "FatoPagamento": [
        "payment_id",
        "order_id",
        "customer_key",
        "occurred_date_key",
        "order_stage",
        "kind",
        "kind_label_pt",
        "method",
        "amount_cents",
        "signed_amount_cents",
        "signed_amount_brl",
    ],
    "FatoDespesa": [
        "expense_id",
        "order_id",
        "paid_date_key",
        "category",
        "description",
        "amount_cents",
        "amount_brl",
    ],
    "FatoEstoque": [
        "movement_id",
        "material_key",
        "order_item_id",
        "occurred_date_key",
        "kind",
        "signed_qty_milli",
        "signed_qty_unit",
        "unit_cost_cents",
        "unit_cost_brl",
    ],
}


@dataclass(frozen=True)
class BiValidationReport:
    """Resultado completo de validação, privacidade e reconciliação do ETL V2."""

    ok: bool
    mode: str
    row_counts: dict[str, int]
    checks_passed: list[str]
    errors: list[str]
    total_orders: int
    ever_confirmed_orders: int
    effective_confirmed_orders: int
    quote_conversion_rate_pct: str | None
    effective_conversion_rate_pct: str | None
    reconciled_contracted_cents: int
    reconciled_contribution_cents: int
    reconciled_net_receipts_cents: int
    reconciled_expenses_cents: int
    reconciled_cash_flow_cents: int


@dataclass(frozen=True)
class BiExportResult:
    """Artefatos gravados pelo exportador analítico V2."""

    output_dir: Path
    csv_paths: dict[str, Path]
    xlsx_path: Path | None
    report_path: Path
    report: BiValidationReport


def _cents_to_brl(cents: int | None) -> float | None:
    if cents is None:
        return None
    return float((Decimal(int(cents)) / Decimal("100")).quantize(Decimal("0.01")))


def _milli_to_unit(milli: int) -> float:
    return float(Decimal(int(milli)) / Decimal("1000"))


def _iso_to_date_key(iso_str: str | None) -> int | None:
    if not iso_str:
        return None
    return int(iso_str[:10].replace("-", ""))


def _customer_key(customer_id: int) -> str:
    return f"CLI-{int(customer_id):04d}"


def _std_description(raw: str) -> str:
    return " ".join(raw.strip().split())


def _pct_str(numerator: int, denominator: int) -> str | None:
    if denominator <= 0:
        return None
    val = (Decimal(numerator) * Decimal("100")) / Decimal(denominator)
    return str(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _build_dim_data(date_isos: list[str]) -> pd.DataFrame:
    parsed = sorted({date.fromisoformat(s[:10]) for s in date_isos if s})
    if not parsed:
        start = end = date.today()
    else:
        start, end = parsed[0], parsed[-1]

    rows: list[tuple[object, ...]] = []
    cur = start
    while cur <= end:
        dow = cur.weekday()
        rows.append(
            (
                int(cur.strftime("%Y%m%d")),
                cur.isoformat(),
                cur.year,
                ((cur.month - 1) // 3) + 1,
                cur.month,
                _MONTH_NAMES_PT[cur.month],
                cur.strftime("%Y-%m"),
                cur.day,
                dow + 1,
                _WEEKDAY_NAMES_PT[dow],
                1 if dow >= 5 else 0,
            )
        )
        cur += timedelta(days=1)

    return pd.DataFrame(rows, columns=EXPECTED_COLUMNS["DimData"])


def _sum_int_series(series: pd.Series) -> int:
    return sum(int(v) for v in series if pd.notna(v))


def _validate_star_schema(
    db_path: Path,
    tables: dict[str, pd.DataFrame],
    *,
    mode: ExportMode,
    customer_pii: list[tuple[str, str | None]],
) -> BiValidationReport:
    errors: list[str] = []
    checks: list[str] = []

    expected_names = set(PORTFOLIO_TABLES if mode == "portfolio" else PRIVATE_TABLES)
    if set(tables.keys()) != expected_names:
        errors.append(
            f"Conjunto de tabelas divergente: esperado={sorted(expected_names)}, "
            f"obtido={sorted(tables.keys())}"
        )
    else:
        checks.append("schema_table_set_ok")

    for name, df in tables.items():
        if list(df.columns) != EXPECTED_COLUMNS[name]:
            errors.append(f"Colunas divergentes em {name}: {list(df.columns)}")
    if not errors:
        checks.append("schema_columns_ok")

    # Privacidade no modo portfólio
    if mode == "portfolio":
        if "DimCliente" in tables:
            errors.append("DimCliente não pode ser exportada no modo portfolio.")
        leak_tokens: list[str] = []
        for c_name, c_phone in customer_pii:
            clean_name = c_name.strip()
            if len(clean_name) >= 3:
                leak_tokens.append(clean_name)
            if c_phone and len(c_phone.strip()) >= 6:
                leak_tokens.append(c_phone.strip())
        for name, df in tables.items():
            if df.empty:
                continue
            for col in df.columns:
                if df[col].dtype == object or str(df[col].dtype) in ("string", "str"):
                    for val in df[col].dropna():
                        text = str(val)
                        for token in leak_tokens:
                            if token in text:
                                errors.append(f"Possível vazamento de PII em {name}.{col}.")
                                break
        if not any("PII" in e or "DimCliente" in e for e in errors):
            checks.append("portfolio_privacy_ok")

    # Integridade referencial das FKs (Fato -> Dimensão)
    dim_dates = set(int(v) for v in tables["DimData"]["date_key"])
    dim_materials = set(int(v) for v in tables["DimMaterial"]["material_key"])
    dim_products = set(int(v) for v in tables["DimProduto"]["product_key"])

    fato_item = tables["FatoPedidoItem"]
    if not fato_item.empty:
        if not set(int(v) for v in fato_item["product_key"]).issubset(dim_products):
            errors.append("FK inválida: FatoPedidoItem.product_key fora de DimProduto.")
        for dcol in ("ordered_date_key", "confirmed_date_key", "due_date_key"):
            vals = {int(v) for v in fato_item[dcol].dropna()}
            if not vals.issubset(dim_dates):
                errors.append(f"FK inválida: FatoPedidoItem.{dcol} fora de DimData.")

    fato_pag = tables["FatoPagamento"]
    if not fato_pag.empty:
        if not set(int(v) for v in fato_pag["occurred_date_key"]).issubset(dim_dates):
            errors.append("FK inválida: FatoPagamento.occurred_date_key fora de DimData.")

    fato_desp = tables["FatoDespesa"]
    if not fato_desp.empty:
        if not set(int(v) for v in fato_desp["paid_date_key"]).issubset(dim_dates):
            errors.append("FK inválida: FatoDespesa.paid_date_key fora de DimData.")

    fato_est = tables["FatoEstoque"]
    if not fato_est.empty:
        if not set(int(v) for v in fato_est["material_key"]).issubset(dim_materials):
            errors.append("FK inválida: FatoEstoque.material_key fora de DimMaterial.")
        if not set(int(v) for v in fato_est["occurred_date_key"]).issubset(dim_dates):
            errors.append("FK inválida: FatoEstoque.occurred_date_key fora de DimData.")

    if mode == "private" and "DimCliente" in tables:
        dim_clients = set(str(v) for v in tables["DimCliente"]["customer_key"])
        for tname in ("FatoPedidoItem", "FatoPagamento"):
            if not tables[tname].empty:
                cvals = set(str(v) for v in tables[tname]["customer_key"])
                if not cvals.issubset(dim_clients):
                    errors.append(f"FK inválida: {tname}.customer_key fora de DimCliente.")

    if not any(e.startswith("FK inválida") for e in errors):
        checks.append("star_schema_fk_integrity_ok")

    # Reconciliação exata com build_dashboard e saldos de estoque
    dash = build_dashboard(db_path)
    eff_items = fato_item[fato_item["is_confirmed_effective"] == 1]

    bi_contracted = _sum_int_series(eff_items["line_total_cents"])
    bi_cost_base = _sum_int_series(eff_items["cost_base_cents"])
    bi_fees = _sum_int_series(eff_items["estimated_fee_cents"])
    bi_contrib = _sum_int_series(eff_items["estimated_contribution_cents"])
    bi_net_receipts = _sum_int_series(fato_pag["signed_amount_cents"])
    bi_expenses = _sum_int_series(fato_desp["amount_cents"])
    bi_cash_flow = bi_net_receipts - bi_expenses

    if bi_contracted != dash.contracted_cents:
        errors.append(
            f"Reconciliação valor contratado falhou: BI={bi_contracted} "
            f"vs app={dash.contracted_cents}"
        )
    if bi_cost_base != dash.estimated_cost_base_cents:
        errors.append(
            f"Reconciliação custo base falhou: BI={bi_cost_base} "
            f"vs app={dash.estimated_cost_base_cents}"
        )
    if bi_fees != dash.estimated_fees_cents:
        errors.append(
            f"Reconciliação taxas falhou: BI={bi_fees} vs app={dash.estimated_fees_cents}"
        )
    if bi_contrib != dash.estimated_contribution_cents:
        errors.append(
            f"Reconciliação contribuição falhou: BI={bi_contrib} "
            f"vs app={dash.estimated_contribution_cents}"
        )
    if bi_net_receipts != dash.net_receipts_cents:
        errors.append(
            f"Reconciliação recebimentos líq. falhou: BI={bi_net_receipts} "
            f"vs app={dash.net_receipts_cents}"
        )
    if bi_expenses != dash.expenses_cents:
        errors.append(
            f"Reconciliação despesas falhou: BI={bi_expenses} vs app={dash.expenses_cents}"
        )
    if bi_cash_flow != dash.cash_flow_cents:
        errors.append(
            f"Reconciliação caixa falhou: BI={bi_cash_flow} vs app={dash.cash_flow_cents}"
        )

    # Reconciliação de estoque por material
    with connection_scope(db_path) as conn:
        balances_df = fetch_stock_balances_df(conn)
    bi_balances: dict[int, int] = {}
    if not fato_est.empty:
        grouped = fato_est.groupby("material_key", sort=True)["signed_qty_milli"].sum()
        for mat_key, total in grouped.items():
            bi_balances[int(mat_key)] = int(total)
    for _, row in balances_df.iterrows():
        mat_id = int(row["material_id"])
        expected_bal = int(row["balance_milli"])
        got_bal = bi_balances.get(mat_id, 0)
        if got_bal != expected_bal:
            errors.append(
                f"Reconciliação estoque falhou (material {mat_id}): BI={got_bal} "
                f"vs app={expected_bal}"
            )

    if not any(e.startswith("Reconciliação") for e in errors):
        checks.append("reconciliation_with_app_ok")

    # Conversão de orçamentos (usando primeira linha por pedido)
    first_rows = fato_item[fato_item["is_first_item_of_order"] == 1]
    total_orders = len(first_rows)
    ever_confirmed = int((first_rows["was_confirmed"] == 1).sum()) if total_orders else 0
    eff_confirmed = int((first_rows["is_confirmed_effective"] == 1).sum()) if total_orders else 0

    return BiValidationReport(
        ok=len(errors) == 0,
        mode=mode,
        row_counts={name: len(df) for name, df in tables.items()},
        checks_passed=checks,
        errors=errors,
        total_orders=total_orders,
        ever_confirmed_orders=ever_confirmed,
        effective_confirmed_orders=eff_confirmed,
        quote_conversion_rate_pct=_pct_str(ever_confirmed, total_orders),
        effective_conversion_rate_pct=_pct_str(eff_confirmed, total_orders),
        reconciled_contracted_cents=bi_contracted,
        reconciled_contribution_cents=bi_contrib,
        reconciled_net_receipts_cents=bi_net_receipts,
        reconciled_expenses_cents=bi_expenses,
        reconciled_cash_flow_cents=bi_cash_flow,
    )


def build_star_schema(
    db_path: Path,
    *,
    mode: ExportMode = "portfolio",
) -> tuple[dict[str, pd.DataFrame], BiValidationReport]:
    """Extrai, transforma e valida as tabelas do Modelo Estrela V2 a partir do SQLite."""
    if mode not in ("portfolio", "private"):
        raise ValueError(f"Modo inválido: {mode!r}. Use 'portfolio' ou 'private'.")

    with connection_scope(db_path) as conn:
        customers_rows = conn.execute(
            "SELECT id, name, phone, active, created_at FROM customers ORDER BY id ASC;"
        ).fetchall()
        materials_rows = conn.execute(
            """
            SELECT id, name, category, unit, min_qty_milli, reference_unit_cost_cents, active
            FROM materials
            ORDER BY id ASC;
            """
        ).fetchall()
        item_rows = conn.execute(
            """
            SELECT
                oi.id AS order_item_id,
                oi.order_id,
                o.customer_id,
                o.ordered_on,
                o.confirmed_on,
                o.due_on,
                o.current_stage,
                oi.description,
                oi.quantity,
                oi.line_total_cents,
                oi.cost_base_cents,
                oi.variable_rate_bps,
                oi.estimated_fee_cents
            FROM order_items oi
            INNER JOIN orders o ON o.id = oi.order_id
            ORDER BY oi.order_id ASC, oi.id ASC;
            """
        ).fetchall()
        payment_rows = conn.execute(
            """
            SELECT
                p.id AS payment_id,
                p.order_id,
                o.customer_id,
                p.occurred_on,
                o.current_stage AS order_stage,
                p.kind,
                p.method,
                p.amount_cents
            FROM payments p
            INNER JOIN orders o ON o.id = p.order_id
            ORDER BY p.id ASC;
            """
        ).fetchall()
        expense_rows = conn.execute(
            """
            SELECT id AS expense_id, order_id, paid_on, category, description, amount_cents
            FROM expenses
            ORDER BY id ASC;
            """
        ).fetchall()
        stock_rows = conn.execute(
            """
            SELECT
                id AS movement_id,
                material_id,
                order_item_id,
                substr(occurred_at, 1, 10) AS occurred_date,
                kind,
                signed_qty_milli,
                unit_cost_cents
            FROM stock_movements
            ORDER BY id ASC;
            """
        ).fetchall()

    # Coleta todas as datas para construir DimData contínua
    all_dates: list[str] = []
    for r in item_rows:
        all_dates.append(str(r["ordered_on"]))
        if r["confirmed_on"] is not None:
            all_dates.append(str(r["confirmed_on"]))
        if r["due_on"] is not None:
            all_dates.append(str(r["due_on"]))
    for r in payment_rows:
        all_dates.append(str(r["occurred_on"]))
    for r in expense_rows:
        all_dates.append(str(r["paid_on"]))
    for r in stock_rows:
        all_dates.append(str(r["occurred_date"]))

    dim_data = _build_dim_data(all_dates)

    # DimMaterial
    mat_data = [
        (
            int(r["id"]),
            str(r["name"]),
            str(r["category"]),
            str(r["unit"]),
            int(r["min_qty_milli"]),
            _milli_to_unit(int(r["min_qty_milli"])),
            (
                int(r["reference_unit_cost_cents"])
                if r["reference_unit_cost_cents"] is not None
                else pd.NA
            ),
            (
                _cents_to_brl(int(r["reference_unit_cost_cents"]))
                if r["reference_unit_cost_cents"] is not None
                else None
            ),
            int(r["active"]),
        )
        for r in materials_rows
    ]
    dim_material = pd.DataFrame(mat_data, columns=EXPECTED_COLUMNS["DimMaterial"])
    dim_material["reference_unit_cost_cents"] = dim_material["reference_unit_cost_cents"].astype(
        "Int64"
    )

    # DimProduto
    prod_counts: dict[str, int] = {}
    prod_display: dict[str, str] = {}
    for r in item_rows:
        norm = _std_description(str(r["description"]))
        fold = norm.casefold()
        prod_counts[fold] = prod_counts.get(fold, 0) + 1
        prod_display.setdefault(fold, norm)
    sorted_folds = sorted(prod_display.keys())
    product_key_by_fold = {fold: idx for idx, fold in enumerate(sorted_folds, start=1)}
    dim_produto = pd.DataFrame(
        [
            (product_key_by_fold[fold], prod_display[fold], prod_counts[fold])
            for fold in sorted_folds
        ],
        columns=EXPECTED_COLUMNS["DimProduto"],
    )

    # FatoPedidoItem
    seen_orders: set[int] = set()
    fato_item_rows: list[tuple[object, ...]] = []
    for r in item_rows:
        oid = int(r["order_id"])
        is_first = 1 if oid not in seen_orders else 0
        seen_orders.add(oid)
        stage = str(r["current_stage"])
        line_total = int(r["line_total_cents"])
        cost_base = int(r["cost_base_cents"])
        est_fee = int(r["estimated_fee_cents"])
        contrib = line_total - cost_base - est_fee
        fold = _std_description(str(r["description"])).casefold()
        conf_key = _iso_to_date_key(str(r["confirmed_on"])) if r["confirmed_on"] else pd.NA
        due_key = _iso_to_date_key(str(r["due_on"])) if r["due_on"] else pd.NA
        fato_item_rows.append(
            (
                int(r["order_item_id"]),
                oid,
                _customer_key(int(r["customer_id"])),
                product_key_by_fold[fold],
                _iso_to_date_key(str(r["ordered_on"])),
                conf_key,
                due_key,
                stage,
                STAGE_LABELS_PT.get(stage, stage),
                1 if stage == "orcamento" else 0,
                1 if stage not in ("orcamento", "cancelado") else 0,
                1 if r["confirmed_on"] is not None else 0,
                1 if stage == "cancelado" else 0,
                1 if stage == "entregue" else 0,
                is_first,
                int(r["quantity"]),
                line_total,
                _cents_to_brl(line_total),
                cost_base,
                _cents_to_brl(cost_base),
                int(r["variable_rate_bps"]),
                est_fee,
                _cents_to_brl(est_fee),
                contrib,
                _cents_to_brl(contrib),
            )
        )
    fato_pedido_item = pd.DataFrame(fato_item_rows, columns=EXPECTED_COLUMNS["FatoPedidoItem"])
    fato_pedido_item["confirmed_date_key"] = fato_pedido_item["confirmed_date_key"].astype("Int64")
    fato_pedido_item["due_date_key"] = fato_pedido_item["due_date_key"].astype("Int64")

    # FatoPagamento
    fato_pag_rows = []
    for r in payment_rows:
        kind = str(r["kind"])
        amount = int(r["amount_cents"])
        signed = amount if kind == "receipt" else -amount
        fato_pag_rows.append(
            (
                int(r["payment_id"]),
                int(r["order_id"]),
                _customer_key(int(r["customer_id"])),
                _iso_to_date_key(str(r["occurred_on"])),
                str(r["order_stage"]),
                kind,
                "Recebimento" if kind == "receipt" else "Estorno",
                str(r["method"]),
                amount,
                signed,
                _cents_to_brl(signed),
            )
        )
    fato_pagamento = pd.DataFrame(fato_pag_rows, columns=EXPECTED_COLUMNS["FatoPagamento"])

    # FatoDespesa
    fato_desp_rows = [
        (
            int(r["expense_id"]),
            int(r["order_id"]) if r["order_id"] is not None else pd.NA,
            _iso_to_date_key(str(r["paid_on"])),
            str(r["category"]),
            str(r["description"]),
            int(r["amount_cents"]),
            _cents_to_brl(int(r["amount_cents"])),
        )
        for r in expense_rows
    ]
    fato_despesa = pd.DataFrame(fato_desp_rows, columns=EXPECTED_COLUMNS["FatoDespesa"])
    fato_despesa["order_id"] = fato_despesa["order_id"].astype("Int64")

    # FatoEstoque
    fato_est_rows = [
        (
            int(r["movement_id"]),
            int(r["material_id"]),
            int(r["order_item_id"]) if r["order_item_id"] is not None else pd.NA,
            _iso_to_date_key(str(r["occurred_date"])),
            str(r["kind"]),
            int(r["signed_qty_milli"]),
            _milli_to_unit(int(r["signed_qty_milli"])),
            int(r["unit_cost_cents"]) if r["unit_cost_cents"] is not None else pd.NA,
            _cents_to_brl(int(r["unit_cost_cents"])) if r["unit_cost_cents"] is not None else None,
        )
        for r in stock_rows
    ]
    fato_estoque = pd.DataFrame(fato_est_rows, columns=EXPECTED_COLUMNS["FatoEstoque"])
    fato_estoque["order_item_id"] = fato_estoque["order_item_id"].astype("Int64")
    fato_estoque["unit_cost_cents"] = fato_estoque["unit_cost_cents"].astype("Int64")

    tables: dict[str, pd.DataFrame] = {
        "DimData": dim_data,
        "DimMaterial": dim_material,
        "DimProduto": dim_produto,
    }
    if mode == "private":
        dim_cliente = pd.DataFrame(
            [
                (
                    _customer_key(int(r["id"])),
                    int(r["id"]),
                    str(r["name"]),
                    str(r["phone"]) if r["phone"] is not None else "",
                    int(r["active"]),
                    str(r["created_at"]),
                )
                for r in customers_rows
            ],
            columns=EXPECTED_COLUMNS["DimCliente"],
        )
        tables["DimCliente"] = dim_cliente

    tables["FatoPedidoItem"] = fato_pedido_item
    tables["FatoPagamento"] = fato_pagamento
    tables["FatoDespesa"] = fato_despesa
    tables["FatoEstoque"] = fato_estoque

    customer_pii = [
        (str(r["name"]), str(r["phone"]) if r["phone"] is not None else None)
        for r in customers_rows
    ]
    report = _validate_star_schema(db_path, tables, mode=mode, customer_pii=customer_pii)
    if not report.ok:
        raise RuntimeError(f"Falha na validação do Modelo Estrela V2: {report.errors}")

    return tables, report


def _prepare_df_for_excel(df: pd.DataFrame) -> pd.DataFrame:
    copy = df.copy()
    for col in copy.columns:
        if isinstance(copy[col].dtype, pd.Int64Dtype):
            copy[col] = [int(v) if pd.notna(v) else None for v in copy[col]]
    return copy


def _style_bi_sheet(ws: Worksheet, df: pd.DataFrame) -> None:
    ws.freeze_panes = "A2"
    if ws.max_row >= 1 and ws.max_column >= 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"

    for cell in ws[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(vertical="center")

    for col_idx, col_name in enumerate(df.columns, start=1):
        fmt = None
        if col_name.endswith("_brl"):
            fmt = _BRL_FORMAT
        elif col_name.endswith("_unit"):
            fmt = _QTY_FORMAT
        if fmt:
            for row_idx in range(2, ws.max_row + 1):
                cell = ws.cell(row=row_idx, column=col_idx)
                if isinstance(cell.value, (int, float)):
                    cell.number_format = fmt

        col_letter = get_column_letter(col_idx)
        max_len = len(str(col_name))
        for row_idx in range(2, min(ws.max_row, 200) + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is not None:
                max_len = max(max_len, len(str(value)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 48)


def _validation_report_df(report: BiValidationReport) -> pd.DataFrame:
    rows = [
        ("ok", str(report.ok)),
        ("mode", report.mode),
        ("checks_passed", ", ".join(report.checks_passed)),
        ("errors", "; ".join(report.errors) if report.errors else "nenhum"),
        ("total_orders", report.total_orders),
        ("ever_confirmed_orders", report.ever_confirmed_orders),
        ("effective_confirmed_orders", report.effective_confirmed_orders),
        ("quote_conversion_rate_pct", report.quote_conversion_rate_pct or "—"),
        ("effective_conversion_rate_pct", report.effective_conversion_rate_pct or "—"),
        ("reconciled_contracted_brl", _cents_to_brl(report.reconciled_contracted_cents)),
        ("reconciled_contribution_brl", _cents_to_brl(report.reconciled_contribution_cents)),
        ("reconciled_net_receipts_brl", _cents_to_brl(report.reconciled_net_receipts_cents)),
        ("reconciled_expenses_brl", _cents_to_brl(report.reconciled_expenses_cents)),
        ("reconciled_cash_flow_brl", _cents_to_brl(report.reconciled_cash_flow_cents)),
    ]
    for table_name, count in report.row_counts.items():
        rows.append((f"rows_{table_name}", count))
    return pd.DataFrame(rows, columns=["indicador", "valor"])


def export_bi_star_schema(
    db_path: Path,
    output_dir: Path,
    *,
    mode: ExportMode = "portfolio",
    export_csv: bool = True,
    export_xlsx: bool = True,
) -> BiExportResult:
    """Exporta o Modelo Estrela V2 validado em CSVs UTF-8, XLSX e JSON de validação."""
    tables, report = build_star_schema(db_path, mode=mode)
    output_dir.mkdir(parents=True, exist_ok=True)

    csv_paths: dict[str, Path] = {}
    if export_csv:
        for name, df in tables.items():
            csv_path = output_dir / f"{name}.csv"
            df.to_csv(csv_path, index=False, encoding="utf-8", na_rep="")
            csv_paths[name] = csv_path

    xlsx_path: Path | None = None
    if export_xlsx:
        xlsx_path = output_dir / f"paula3d_modelo_estrela_{mode}.xlsx"
        tmp_path = xlsx_path.with_name(f".{xlsx_path.name}.{os.getpid()}.tmp.xlsx")
        if tmp_path.exists():
            tmp_path.unlink()
        try:
            with pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
                for name, df in tables.items():
                    excel_df = _prepare_df_for_excel(df)
                    excel_df.to_excel(writer, sheet_name=name, index=False)
                    _style_bi_sheet(writer.book[name], excel_df)
                val_df = _validation_report_df(report)
                val_df.to_excel(writer, sheet_name="ValidacaoReconciliacao", index=False)
                _style_bi_sheet(writer.book["ValidacaoReconciliacao"], val_df)
            os.replace(tmp_path, xlsx_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    report_path = output_dir / "validation_report.json"
    report_path.write_text(
        json.dumps(asdict(report), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return BiExportResult(
        output_dir=output_dir,
        csv_paths=csv_paths,
        xlsx_path=xlsx_path,
        report_path=report_path,
        report=report,
    )
