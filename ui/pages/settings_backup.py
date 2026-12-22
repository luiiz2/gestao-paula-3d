"""Página Configurações e backup: parâmetros, listas, integridade e restauração."""

from __future__ import annotations

import tempfile
from decimal import Decimal
from pathlib import Path

import streamlit as st

from application.services.admin import (
    PricingDefaults,
    get_expense_categories,
    get_payment_methods,
    get_pricing_defaults,
    run_backup,
    run_restore,
    save_expense_categories,
    save_payment_methods,
    save_pricing_defaults,
)
from domain.validation import parse_brl_to_cents, parse_decimal
from infrastructure.backup import verify_database
from infrastructure.config import AppPaths
from infrastructure.db import connection_scope, get_applied_migrations
from ui.formatters import set_flash_success, show_error


def _cents_to_str(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


def _bps_to_pct_str(bps: int) -> str:
    return f"{bps / 100:.2f}".replace(".", ",")


def _parse_pct_to_bps(raw: str, label: str) -> int:
    dec = parse_decimal(raw, label)
    return int((dec * Decimal("100")).to_integral_value())


def render(paths: AppPaths) -> None:
    st.title("Configurações e backup")
    st.caption(
        "Parâmetros editáveis de precificação, métodos de pagamento, integridade "
        "e cópias consistentes do SQLite."
    )

    tab_params, tab_backup = st.tabs(["Parâmetros e listas", "Backup e restauração"])

    with tab_params:
        st.subheader("Parâmetros padrão de precificação")
        st.info(
            "Os valores iniciais são zero e **não** representam medições reais da impressora "
            "ou tarifas da empresa. Preencha com dados reais antes do uso operacional."
        )
        current = get_pricing_defaults(paths.db_path)
        with st.form("form_pricing_defaults"):
            p1, p2, p3 = st.columns(3)
            watts = p1.text_input(
                "Potência média (W)",
                value=str(current.printer_power_watts).replace(".", ","),
            )
            kwh = p2.text_input(
                "Tarifa de energia (R$/kWh)",
                value=_cents_to_str(current.energy_tariff_per_kwh_cents),
            )
            labor = p3.text_input(
                "Taxa de mão de obra (R$/h)",
                value=_cents_to_str(current.labor_rate_per_hour_cents),
            )
            p4, p5, p6 = st.columns(3)
            wear = p4.text_input(
                "Desgaste da máquina (R$/h)",
                value=_cents_to_str(current.machine_wear_rate_per_hour_cents),
            )
            target_m = p5.text_input(
                "Margem alvo padrão (%)",
                value=_bps_to_pct_str(current.default_target_margin_bps),
            )
            var_r = p6.text_input(
                "Taxa variável padrão (%)",
                value=_bps_to_pct_str(current.default_variable_rate_bps),
            )
            save_params = st.form_submit_button("Salvar parâmetros", type="primary")
        if save_params:
            try:
                save_pricing_defaults(
                    paths.db_path,
                    PricingDefaults(
                        printer_power_watts=parse_decimal(watts, "potência média"),
                        energy_tariff_per_kwh_cents=parse_brl_to_cents(kwh, field_name="tarifa"),
                        labor_rate_per_hour_cents=parse_brl_to_cents(labor, field_name="mão obra"),
                        machine_wear_rate_per_hour_cents=parse_brl_to_cents(
                            wear, field_name="desgaste"
                        ),
                        default_target_margin_bps=_parse_pct_to_bps(target_m, "margem alvo"),
                        default_variable_rate_bps=_parse_pct_to_bps(var_r, "taxa variável"),
                    ),
                )
                st.success("Parâmetros padrão salvos (não altera orçamentos já criados).")
            except Exception as exc:
                show_error(exc)

        st.divider()
        col_m, col_c = st.columns(2)
        with col_m:
            st.subheader("Métodos de pagamento")
            methods_now = get_payment_methods(paths.db_path)
            with st.form("form_pay_methods"):
                methods_txt = st.text_area(
                    "Um método por linha",
                    value="\n".join(methods_now),
                    height=140,
                )
                save_m = st.form_submit_button("Salvar métodos")
            if save_m:
                try:
                    save_payment_methods(paths.db_path, methods_txt.splitlines())
                    st.success("Lista de métodos atualizada.")
                except Exception as exc:
                    show_error(exc)

        with col_c:
            st.subheader("Categorias de despesa")
            cats_now = get_expense_categories(paths.db_path)
            with st.form("form_exp_cats"):
                cats_txt = st.text_area(
                    "Uma categoria por linha",
                    value="\n".join(cats_now),
                    height=140,
                )
                save_c = st.form_submit_button("Salvar categorias")
            if save_c:
                try:
                    save_expense_categories(paths.db_path, cats_txt.splitlines())
                    st.success("Lista de categorias atualizada.")
                except Exception as exc:
                    show_error(exc)

    with tab_backup:
        st.subheader("Diretórios operacionais")
        st.code(
            "\n".join(
                [
                    f"Base:    {paths.base_dir}",
                    f"Banco:   {paths.db_path}",
                    f"Backups: {paths.backups_dir}",
                    f"Exports: {paths.exports_dir}",
                    f"Logs:    {paths.base_dir / 'logs'}",
                ]
            ),
            language="text",
        )
        st.caption(
            "Defina PAULA3D_DATA_DIR para apontar outro diretório local fora de pastas "
            "sincronizadas em nuvem (ex.: OneDrive). Mantenha uma cópia externa protegida "
            "apenas dos arquivos de backup finalizados."
        )

        st.subheader("Integridade do banco ativo")
        report = verify_database(paths.db_path)
        with connection_scope(paths.db_path) as conn:
            applied = get_applied_migrations(conn)
        if report.ok:
            st.success("PRAGMA integrity_check = ok e 0 violações em PRAGMA foreign_key_check.")
        else:
            st.error(
                f"Atenção: integrity={report.integrity_messages}, "
                f"violações de FK={report.foreign_key_violations}."
            )
        st.write("Migrações registradas:", ", ".join(applied) if applied else "nenhuma")

        st.divider()
        st.subheader("Criar cópia de segurança consistente")
        if st.button("Criar backup consistente agora", type="primary"):
            try:
                result = run_backup(paths.db_path, paths.backups_dir)
                st.success(f"Backup criado e verificado: {result.backup_path.name}")
            except Exception as exc:
                show_error(exc)

        backups = sorted(paths.backups_dir.glob("*.db"), reverse=True)
        if not backups:
            st.info("Nenhum backup disponível ainda.")
            return

        st.subheader("Backups disponíveis e teste de restauração")
        backup_map = {
            f"{b.name} ({b.stat().st_size / 1024:.1f} KiB)": b for b in backups
        }
        chosen_label = st.selectbox("Selecione um backup", list(backup_map.keys()), key="bkp_sel")
        chosen_backup: Path = backup_map[chosen_label]

        if st.button("Testar restauração em cópia isolada"):
            try:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    isolated_target = Path(tmp_dir) / "restore_test.db"
                    res = run_restore(chosen_backup, isolated_target)
                    with connection_scope(isolated_target) as conn:
                        n_orders = conn.execute("SELECT COUNT(*) FROM orders;").fetchone()[0]
                        n_customers = conn.execute("SELECT COUNT(*) FROM customers;").fetchone()[0]
                    st.success(
                        f"Restauração isolada validada! Integridade OK={res.integrity.ok} "
                        f"({n_customers} cliente(s), {n_orders} pedido(s))."
                    )
            except Exception as exc:
                show_error(exc)

        with st.expander("Restaurar backup no banco ativo (ação crítica)"):
            st.warning(
                "Substitui o banco ativo pelo backup selecionado. Uma cópia de segurança "
                "prévia do banco atual será criada automaticamente na pasta de backups."
            )
            confirm_restore = st.checkbox(
                "Confirmo que desejo substituir o banco ativo pelo backup selecionado.",
                key="chk_confirm_restore",
            )
            if st.button("Restaurar no banco ativo", disabled=not confirm_restore):
                try:
                    run_restore(
                        chosen_backup,
                        paths.db_path,
                        safety_backup_dir=paths.backups_dir,
                    )
                    st.session_state.pop("paula3d_db_initialized_for", None)
                    set_flash_success("Banco restaurado e verificado com sucesso!")
                    st.rerun()
                except Exception as exc:
                    show_error(exc)
