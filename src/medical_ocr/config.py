"""Configurazione locale: memorizza il percorso dell'unico archivio Excel."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .constants import APP_ID
from .path_utils import config_dir, now_iso


class ConfigError(RuntimeError):
    pass


@dataclass
class AppConfig:
    archive_path: str
    app_id: str = APP_ID
    created_at: str = field(default_factory=now_iso)
    last_opened_at: str = ""

    @property
    def archive_file(self) -> Path:
        return Path(self.archive_path)


def config_file() -> Path:
    return config_dir() / "config.json"


def load_config() -> AppConfig | None:
    """Legge la configurazione; None se è il primo avvio.

    Un file presente ma illeggibile/incompleto solleva ConfigError: non va
    mai interpretato come "primo avvio" per non rischiare di creare un nuovo
    archivio dimenticando quello esistente.
    """

    path = config_file()
    if not path.exists():
        return None
    try:
        # utf-8-sig tollera un eventuale BOM introdotto da editor Windows.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("contenuto non valido")
        raw_archive = data.get("archive_path")
        if not isinstance(raw_archive, str) or not raw_archive.strip():
            raise ValueError("archive_path mancante o non valido")
        archive_path = raw_archive
        return AppConfig(
            archive_path=archive_path,
            app_id=str(data.get("app_id", APP_ID)),
            created_at=str(data.get("created_at", "")),
            last_opened_at=str(data.get("last_opened_at", "")),
        )
    except Exception as exc:  # noqa: BLE001 - messaggio unico per l'utente
        raise ConfigError(
            f"Impossibile leggere la configurazione locale ({path}): {exc}"
        ) from exc


def save_config(config: AppConfig) -> Path:
    """Scrittura atomica della configurazione locale."""

    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = config_file()
    payload = json.dumps(asdict(config), ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=directory)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return target


def mark_archive_opened(config: AppConfig) -> AppConfig:
    config.last_opened_at = now_iso()
    save_config(config)
    return config
