"""CLI para exportação do dataset analítico V2 (Modelo Estrela para Power BI)."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from reporting.bi_etl import export_bi_star_schema  # noqa: E402
from tests.fixtures.synthetic_data import seed_synthetic_database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Exporta o Modelo Estrela V2 (CSV + XLSX + validação) a partir do SQLite."
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--db-path",
        help="Caminho explícito do arquivo SQLite de origem.",
    )
    source_group.add_argument(
        "--from-synthetic",
        action="store_true",
        help="Gera banco temporário sintético e exporta sem tocar dados reais.",
    )
    parser.add_argument(
        "--mode",
        choices=("portfolio", "private"),
        default="portfolio",
        help="portfolio = anonimizado sem DimCliente; private = inclui DimCliente.",
    )
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Diretório de saída para CSVs, XLSX e validation_report.json.",
    )
    args = parser.parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()

    if args.from_synthetic:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_db = Path(tmp_dir) / "synthetic.db"
            seed_synthetic_database(tmp_db)
            result = export_bi_star_schema(tmp_db, output_dir, mode=args.mode)
    else:
        db_path = Path(args.db_path).expanduser().resolve()
        if not db_path.is_file():
            print(f"Erro: banco não encontrado em {db_path}", file=sys.stderr)
            return 1
        result = export_bi_star_schema(db_path, output_dir, mode=args.mode)

    print(f"Exportação V2 concluída ({result.report.mode}) em: {result.output_dir}")
    print(f"Validação OK: {result.report.ok} | Checks: {', '.join(result.report.checks_passed)}")
    print(
        f"Conversão (já confirmados): {result.report.quote_conversion_rate_pct}% | "
        f"Efetiva (não cancelados): {result.report.effective_conversion_rate_pct}%"
    )
    print(f"Tabelas geradas: {result.report.row_counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
