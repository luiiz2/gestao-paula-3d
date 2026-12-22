"""Entrada principal da interface Streamlit do Paula 3D Gestão (V1)."""

from __future__ import annotations

import streamlit as st

from infrastructure.config import AppPaths, ensure_directories, resolve_app_paths
from infrastructure.db import migrate
from infrastructure.logging_config import configure_logging
from ui.formatters import show_flash_success
from ui.pages import (
    customers,
    finance,
    materials,
    orders,
    overview,
    production,
    reports,
    settings_backup,
)

PAGE_RENDERERS = {
    "Visão geral": overview.render,
    "Clientes": customers.render,
    "Pedidos": orders.render,
    "Produção": production.render,
    "Materiais": materials.render,
    "Financeiro": finance.render,
    "Relatórios": reports.render,
    "Configurações/backup": settings_backup.render,
}

PAGE_SLUGS = {
    "visao-geral": "Visão geral",
    "clientes": "Clientes",
    "pedidos": "Pedidos",
    "producao": "Produção",
    "materiais": "Materiais",
    "financeiro": "Financeiro",
    "relatorios": "Relatórios",
    "configuracoes": "Configurações/backup",
}


def _bootstrap_app(paths: AppPaths) -> None:
    """Garante diretórios, logging sem PII e migrações idempotentes uma vez por caminho."""
    ensure_directories(paths)
    configure_logging(paths.base_dir / "logs")
    session_key = "paula3d_db_initialized_for"
    target_key = str(paths.db_path)

    if st.session_state.get(session_key) != target_key:
        migrate(paths.db_path, backup_dir=paths.backups_dir)
        st.session_state[session_key] = target_key


def main() -> None:
    st.set_page_config(page_title="Paula 3D Gestão", layout="wide")
    paths = resolve_app_paths()
    _bootstrap_app(paths)

    page_names = list(PAGE_RENDERERS.keys())
    slug = str(st.query_params.get("pagina", "")).strip().lower()
    target_page = PAGE_SLUGS.get(slug)
    default_index = page_names.index(target_page) if target_page in page_names else 0

    with st.sidebar:
        st.header("Paula 3D Gestão")
        selected = st.radio("Navegação", page_names, index=default_index, key="nav_page")
        st.divider()
        st.caption("V1 local · 127.0.0.1")

    show_flash_success()
    PAGE_RENDERERS[selected](paths)


if __name__ == "__main__":
    main()
