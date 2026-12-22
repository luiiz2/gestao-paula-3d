"""Gera um banco de demonstração isolado com dados sintéticos (nunca toca o banco real)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from infrastructure.config import ensure_directories, resolve_app_paths  # noqa: E402
from tests.fixtures.synthetic_data import seed_synthetic_database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Popula um diretório isolado com dados sintéticos do Paula 3D Gestão."
    )
    parser.add_argument(
        "--data-dir",
        required=True,
        help="Diretório de destino isolado (ex.: demo_data). Obrigatório para segurança.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Remove o banco anterior dentro de --data-dir antes de popular.",
    )
    args = parser.parse_args()

    target_base = Path(args.data_dir).expanduser().resolve()
    paths = resolve_app_paths(base_dir=target_base)
    ensure_directories(paths)

    if paths.db_path.exists():
        if not args.reset:
            print(
                f"Erro: o banco já existe em {paths.db_path}. "
                "Use --reset se quiser recriar a base sintética.",
                file=sys.stderr,
            )
            return 1
        for suffix in ("", "-wal", "-shm"):
            candidate = paths.db_path.with_name(f"{paths.db_path.name}{suffix}")
            if candidate.exists():
                candidate.unlink()

    summary = seed_synthetic_database(paths.db_path)
    print(f"Base sintética criada em: {paths.db_path}")
    print(
        f"Clientes: {len(summary.customer_ids)} · "
        f"Pedidos: {len(summary.order_ids)} · "
        f"Materiais: {len(summary.material_ids)}"
    )
    print(f'Para executar em modo demo:\n  $env:PAULA3D_DATA_DIR = "{target_base}"')
    print(r"  .\.venv\Scripts\streamlit.exe run app.py --server.address 127.0.0.1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
