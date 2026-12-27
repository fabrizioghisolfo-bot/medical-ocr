"""Utility di percorso, hash e protezione da cartelle sincronizzate in cloud."""

from __future__ import annotations

import hashlib
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from .constants import APP_ID, APP_NAME

_CLOUD_PARTS = {
    "onedrive": "OneDrive",
    "dropbox": "Dropbox",
    "google drive": "Google Drive",
    "googledrive": "Google Drive",
    "icloud": "iCloud Drive",
    "mobile documents": "iCloud Drive",
    "com~apple~clouddocs": "iCloud Drive",
    "box sync": "Box",
    "box": "Box",
    "pcloud": "pCloud",
    "mega": "MEGAsync",
    "nextcloud": "Nextcloud",
    "owncloud": "ownCloud",
    "sharepoint": "SharePoint",
    "creative cloud files": "Adobe Creative Cloud",
}


def now_iso() -> str:
    """Data/ora locale in formato ISO 8601 (usata per import e correzioni)."""

    return datetime.now().astimezone().isoformat(timespec="seconds")


def config_dir() -> Path:
    """Cartella locale di configurazione, specifica per sistema operativo.

    Contiene solo il percorso dell'archivio scelto: nessun dato sanitario.
    Può essere sovrascritta in test tramite MEDICAL_OCR_CONFIG_DIR.
    """

    override = os.environ.get("MEDICAL_OCR_CONFIG_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_ID.lower()


def default_archive_dir() -> Path:
    """Cartella locale proposta al primo avvio (non usa Documenti/OneDrive)."""

    return Path.home() / f"{APP_ID}_Archivio"


def cloud_provider_for_path(path: str | os.PathLike[str]) -> str | None:
    """Restituisce il nome del servizio cloud se il percorso è sincronizzato."""

    p = Path(path).expanduser()
    # Considera sia i segmenti del percorso nativo sia quelli ottenuti
    # dividendo su entrambi i separatori: un percorso Windows può essere
    # analizzato anche da macOS/Linux (utile per configurazioni e test).
    raw_parts = {
        part.lower()
        for part in re.split(r"[\\/]+", str(p))
        if part
    }
    try:
        resolved_parts = {part.lower() for part in p.resolve(strict=False).parts}
    except OSError:
        resolved_parts = {part.lower() for part in p.parts}
    parts = raw_parts | resolved_parts
    for part in parts:
        if part in _CLOUD_PARTS:
            return _CLOUD_PARTS[part]
    return None


def validate_local_path(path: str | os.PathLike[str]) -> None:
    """Solleva ValueError se il percorso ricade in una cartella cloud nota."""

    provider = cloud_provider_for_path(path)
    if provider:
        raise ValueError(
            f"La cartella scelta sembra essere sincronizzata con {provider}. "
            "Per la privacy dei dati sanitari scegli una cartella locale non sincronizzata."
        )


def sha256_file(path: str | os.PathLike[str], chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def human_size(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


def app_title() -> str:
    return APP_NAME


def configure_platform_app_identity() -> None:
    """Imposta l'identità dell'app per la barra delle applicazioni di Windows.

    Su macOS/Linux non serve: il bundle .app e il file .desktop gestiscono
    l'identità. È l'unico punto specifico Windows di questa utilità.
    """

    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - cosmetico, non deve bloccare l'avvio
        pass
