"""Resolução de diretórios operacionais e caminhos da aplicação."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_DIR_NAME = "Paula3DGestao"
DB_FILENAME = "paula3d.db"


@dataclass(frozen=True)
class AppPaths:
    """Conjunto de caminhos usados pela aplicação em um ambiente específico."""

    base_dir: Path
    data_dir: Path
    db_path: Path
    backups_dir: Path
    exports_dir: Path


def _default_base_dir() -> Path:
    env_data_dir = os.environ.get("PAULA3D_DATA_DIR", "").strip()
    if env_data_dir:
        return Path(env_data_dir).expanduser()

    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / APP_DIR_NAME

    return Path.home() / ".paula3d-gestao"


def resolve_app_paths(base_dir: Path | None = None) -> AppPaths:
    """Resolve caminhos operacionais fora de pastas sincronizadas por padrão."""
    resolved_base = (base_dir.expanduser() if base_dir is not None else _default_base_dir())
    data_dir = resolved_base / "data"
    backups_dir = resolved_base / "backups"
    exports_dir = resolved_base / "exports"

    db_path = data_dir / DB_FILENAME
    if base_dir is None:
        env_db_path = os.environ.get("PAULA3D_DB_PATH", "").strip()
        if env_db_path:
            db_path = Path(env_db_path).expanduser()
            data_dir = db_path.parent

    return AppPaths(
        base_dir=resolved_base,
        data_dir=data_dir,
        db_path=db_path,
        backups_dir=backups_dir,
        exports_dir=exports_dir,
    )


def ensure_directories(paths: AppPaths) -> None:
    """Garante a existência dos diretórios de dados, backups e exportações."""
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    paths.backups_dir.mkdir(parents=True, exist_ok=True)
    paths.exports_dir.mkdir(parents=True, exist_ok=True)
