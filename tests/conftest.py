from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

import pytest

# Deve essere impostato PRIMA di creare QApplication (i test GUI importano PySide6).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    fonts = Path(r"C:\Windows\Fonts")
    if fonts.is_dir():
        os.environ.setdefault("QT_QPA_FONTDIR", str(fonts))


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = PROJECT_ROOT / "sample_data"
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# I test non devono mai leggere/scrivere la configurazione reale dell'utente.
_TEST_CONFIG_DIR = Path(tempfile.mkdtemp(prefix="medical_ocr_test_config_"))
os.environ["MEDICAL_OCR_CONFIG_DIR"] = str(_TEST_CONFIG_DIR)

from medical_ocr.excel_store import ArchiveStore  # noqa: E402
from medical_ocr.models import (  # noqa: E402
    DocumentExtraction,
    ExtractedPage,
    ExtractedResult,
)


@pytest.fixture(scope="session")
def samples(tmp_path_factory) -> tuple[Path, dict[str, Any]]:
    """Genera una volta per sessione i PDF sintetici e il relativo ground truth."""

    import sample_factory

    output = tmp_path_factory.mktemp("samples")
    manifest = sample_factory.generate_samples(output)
    return output, manifest


@pytest.fixture(scope="session")
def pipeline():
    from medical_ocr.extraction.pdf_extractor import MedicalOcrPipeline

    return MedicalOcrPipeline()


@pytest.fixture(scope="session")
def extractions(samples, pipeline) -> dict[str, DocumentExtraction]:
    """Estrae una sola volta i due documenti di test (OCR incluso)."""

    output, manifest = samples
    result: dict[str, DocumentExtraction] = {}
    for doc in manifest["documents"]:
        result[doc["key"]] = pipeline.extract(output / doc["filename"])
    return result


@pytest.fixture
def store(tmp_path) -> ArchiveStore:
    return ArchiveStore.create_archive(tmp_path / "archivio")


@pytest.fixture
def fake_pdf(tmp_path) -> Path:
    path = tmp_path / "referto.pdf"
    path.write_bytes(b"%PDF-1.4\n% contenuto fittizio per i test dell'archivio\n%%EOF\n")
    return path


@pytest.fixture
def make_extraction() -> Callable[..., DocumentExtraction]:
    def factory(
        results: list[ExtractedResult] | None = None,
        *,
        pages: list[ExtractedPage] | None = None,
        data_documento: str = "2026-03-15",
        numero_pagine: int = 1,
        motore: str = "Test engine",
        lingua: str = "ita+eng",
        dpi: int = 300,
    ) -> DocumentExtraction:
        if results is None:
            results = [
                ExtractedResult(
                    esame="Emoglobina",
                    valore="14,2",
                    unita="g/dL",
                    intervallo="13,0 - 17,0",
                    pagina=1,
                    confidenza=0.93,
                    riga_ocr="Emoglobina 14,2 g/dL 13,0 - 17,0",
                    origine="OCR",
                )
            ]
        if pages is None:
            pages = [
                ExtractedPage(
                    numero=i,
                    testo=f"Testo OCR sintetico pagina {i}\nData prelievo: 15/03/2026",
                    origine="OCR Tesseract",
                    confidenza=0.92,
                )
                for i in range(1, numero_pagine + 1)
            ]
        return DocumentExtraction(
            pagine=pages,
            risultati=results,
            data_documento=data_documento,
            numero_pagine=numero_pagine,
            motore=motore,
            lingua=lingua,
            dpi=dpi,
        )

    return factory


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TEST_CONFIG_DIR, ignore_errors=True)

