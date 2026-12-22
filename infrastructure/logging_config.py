"""Logging operacional seguro sem dados pessoais (RNF06)."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

LOGGER_NAME = "paula3d"
LOG_FILENAME = "paula3d.log"
_MAX_BYTES = 1_000_000
_BACKUP_COUNT = 3

_FORBIDDEN_KEYS = frozenset(
    {
        "name",
        "nome",
        "customer_name",
        "phone",
        "telefone",
        "notes",
        "observacoes",
        "reason",
        "justificativa",
        "description",
        "descricao",
    }
)


def configure_logging(logs_dir: Path) -> Path:
    """Configura handler rotativo em logs_dir/paula3d.log sem duplicar handlers."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = (logs_dir / LOG_FILENAME).resolve()

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            existing = Path(handler.baseFilename).resolve()
            if existing == log_path:
                return log_path
            logger.removeHandler(handler)
            handler.close()

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    return log_path


def close_logging_handlers() -> None:
    """Fecha e remove handlers ativos do logger da aplicação."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def log_operation(event: str, *, level: int = logging.INFO, **safe_fields: Any) -> None:
    """Registra apenas códigos, IDs, estágios, contagens e tipos de erro (sem PII)."""
    logger = logging.getLogger(LOGGER_NAME)
    if not logger.handlers:
        return

    filtered_parts: list[str] = []
    for key in sorted(safe_fields):
        if key.lower() in _FORBIDDEN_KEYS:
            continue
        value = safe_fields[key]
        if isinstance(value, (int, float, bool)) or value is None:
            filtered_parts.append(f"{key}={value}")
        else:
            safe_str = str(value).replace("\n", " ").replace("\r", " ")[:64]
            filtered_parts.append(f"{key}={safe_str}")

    message = f"event={event}"
    if filtered_parts:
        message = f"{message} " + " ".join(filtered_parts)
    logger.log(level, message)
