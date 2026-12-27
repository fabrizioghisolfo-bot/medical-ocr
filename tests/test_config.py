from __future__ import annotations

import json
from pathlib import Path

import pytest

from medical_ocr.config import (
    AppConfig,
    ConfigError,
    config_file,
    load_config,
    mark_archive_opened,
    save_config,
)
from medical_ocr.excel_store import ArchiveStore
from medical_ocr.path_utils import (
    cloud_provider_for_path,
    default_archive_dir,
    validate_local_path,
)


def test_first_start_without_config_returns_none(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDICAL_OCR_CONFIG_DIR", str(tmp_path / "config"))
    assert load_config() is None
    assert not config_file().exists()


def test_config_roundtrip_and_last_opened_update(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDICAL_OCR_CONFIG_DIR", str(tmp_path / "config"))
    archive = tmp_path / "archivio" / "MedicalOCR_Archivio.xlsx"
    config = AppConfig(archive_path=str(archive))
    path = save_config(config)
    assert path == config_file()
    loaded = load_config()
    assert loaded is not None
    assert loaded.archive_path == str(archive)
    assert loaded.app_id == "MedicalOCR"
    assert Path(loaded.archive_path).name == "MedicalOCR_Archivio.xlsx"
    opened = mark_archive_opened(loaded)
    assert opened.last_opened_at
    assert load_config().last_opened_at == opened.last_opened_at
    raw = path.read_text(encoding="utf-8")
    assert "archive_path" in raw
    # La configurazione contiene solo metadati, non risultati sanitari.
    for forbidden in ("Emoglobina", "valore", "risultato", "paziente"):
        assert forbidden.lower() not in raw.lower()
    assert not list(path.parent.glob(".config-*.tmp"))


@pytest.mark.parametrize(
    "payload",
    ["{non-json", "[]", "{}", '{"archive_path": "   "}', '{"archive_path": 123}'],
)
def test_corrupted_or_incomplete_config_is_not_treated_as_first_start(
    monkeypatch, tmp_path, payload
):
    directory = tmp_path / "config"
    directory.mkdir()
    (directory / "config.json").write_text(payload, encoding="utf-8")
    monkeypatch.setenv("MEDICAL_OCR_CONFIG_DIR", str(directory))
    with pytest.raises(ConfigError):
        load_config()


@pytest.mark.parametrize(
    ("path", "provider"),
    [
        (r"C:\Users\mario\OneDrive\Documenti\MedicalOCR", "OneDrive"),
        ("/Users/mario/Library/Mobile Documents/com~apple~CloudDocs/MedicalOCR", "iCloud Drive"),
        ("/Users/mario/Dropbox/MedicalOCR", "Dropbox"),
        ("/Users/mario/Google Drive/MedicalOCR", "Google Drive"),
        ("/home/mario/Nextcloud/MedicalOCR", "Nextcloud"),
        ("/home/mario/MedicalOCR", None),
        (r"C:\Users\mario\Documents\MedicalOCR", None),
    ],
)
def test_cloud_path_detection(path, provider):
    assert cloud_provider_for_path(path) == provider


def test_cloud_path_is_refused_for_new_archive(tmp_path):
    cloud_folder = tmp_path / "OneDrive" / "MedicalOCR"
    with pytest.raises(ValueError, match="OneDrive"):
        validate_local_path(cloud_folder)
    with pytest.raises(ValueError):
        ArchiveStore.create_archive(cloud_folder)
    assert not cloud_folder.exists()


def test_default_archive_folder_is_local():
    folder = default_archive_dir()
    assert folder.name == "MedicalOCR_Archivio"
    assert cloud_provider_for_path(folder) is None

