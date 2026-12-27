"""Estrazione da PDF: testo incorporato quando disponibile, OCR Tesseract per le scansioni."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

try:  # PyMuPDF >= 1.24 preferisce il nome "pymupdf"
    import pymupdf as fitz
except ImportError:  # pragma: no cover - compatibilità con versioni precedenti
    import fitz

from ..constants import (
    DEFAULT_OCR_DPI,
    DEFAULT_OCR_LANG,
    ORIGINE_OCR,
    ORIGINE_PDF,
    ORIGINE_RISULTATO_OCR,
    ORIGINE_RISULTATO_PDF,
)
from ..date_utils import find_document_date
from ..models import DocumentExtraction, ExtractedPage, ExtractedResult, WordToken
from .image_tables import detect_table_grid, rows_from_grid
from .ocr_engine import OcrEngine
from .table_extractor import (
    TableRow,
    free_text_results,
    group_words_into_lines,
    lines_to_results,
    rows_to_results,
)

ProgressCallback = Callable[[int, int, str], None]


class PdfExtractionError(RuntimeError):
    pass


def _clean_page_text(text: str) -> str:
    text = (text or "").replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _fitz_version() -> str:
    try:
        return str(fitz.VersionBind)
    except Exception:  # noqa: BLE001
        try:
            return ".".join(str(v) for v in fitz.version)
        except Exception:  # noqa: BLE001
            return "sconosciuta"


class PdfExtractor:
    """Estrae testo, tabelle e risultati da un PDF, pagina per pagina."""

    def __init__(
        self,
        engine: OcrEngine,
        *,
        dpi: int = DEFAULT_OCR_DPI,
        languages: str = DEFAULT_OCR_LANG,
    ):
        self.engine = engine
        self.dpi = int(dpi)
        self.languages = languages

    # ------------------------------------------------------------------
    def extract(
        self,
        pdf_path: str | os.PathLike[str],
        progress_callback: ProgressCallback | None = None,
    ) -> DocumentExtraction:
        source = Path(pdf_path).expanduser().resolve()
        if not source.is_file():
            raise PdfExtractionError(f"PDF non trovato: {source}")
        try:
            doc = fitz.open(source)
        except Exception as exc:  # noqa: BLE001
            raise PdfExtractionError(f"Impossibile aprire il PDF: {exc}") from exc
        try:
            if doc.needs_pass or doc.is_encrypted:
                raise PdfExtractionError(
                    "Il PDF è protetto da password. Rimuovi la protezione e riprova."
                )
            if not doc.is_pdf:
                raise PdfExtractionError("Il file selezionato non è un PDF valido.")
            total = int(doc.page_count)
            if total <= 0:
                raise PdfExtractionError("Il PDF non contiene pagine.")

            pages: list[ExtractedPage] = []
            results: list[ExtractedResult] = []
            for index in range(total):
                page_no = index + 1
                page = doc.load_page(index)
                if progress_callback:
                    progress_callback(page_no, total, "Analisi pagina")
                raw_text = page.get_text("text") or ""
                alnum_count = sum(1 for ch in raw_text if ch.isalnum())
                if alnum_count >= 25:
                    page_record, page_results = self._extract_native_page(
                        page, page_no, raw_text
                    )
                else:
                    if progress_callback:
                        progress_callback(page_no, total, "OCR pagina")
                    gray = self._render_gray(page)
                    page_record, page_results = self._extract_ocr_page(
                        gray, page_no, progress_callback, total
                    )
                pages.append(page_record)
                results.extend(page_results)

            full_text = "\n\n".join(p.testo for p in pages if p.testo)
            document_date = find_document_date(full_text)
            for result in results:
                if not result.data:
                    result.data = document_date

            return DocumentExtraction(
                pagine=pages,
                risultati=results,
                data_documento=document_date,
                numero_pagine=total,
                motore=(
                    f"{self.engine.info.display_version} + PyMuPDF {_fitz_version()} "
                    f"+ OpenCV {cv2.__version__}"
                ),
                lingua=self.languages,
                dpi=self.dpi,
            )
        finally:
            doc.close()

    # ------------------------------------------------------------------
    def _render_gray(self, page: "fitz.Page") -> np.ndarray:
        zoom = self.dpi / 72.0
        pix = page.get_pixmap(
            matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY, alpha=False
        )
        array = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        return array.copy()

    def _extract_native_page(
        self, page: "fitz.Page", page_no: int, raw_text: str
    ) -> tuple[ExtractedPage, list[ExtractedResult]]:
        results: list[ExtractedResult] = []

        # 1) Tabelle native riconosciute da PyMuPDF.
        try:
            finder = page.find_tables()
            for table in finder.tables:
                data = table.extract() or []
                rows: list[TableRow] = []
                for raw_row in data:
                    cells = [
                        re.sub(r"\s+", " ", str(cell or "")).strip() for cell in raw_row
                    ]
                    if any(cells):
                        rows.append(
                            TableRow(cells=cells, confidenza=None, raw_text=" | ".join(cells))
                        )
                results.extend(
                    rows_to_results(
                        rows,
                        pagina=page_no,
                        data="",
                        origine=ORIGINE_RISULTATO_PDF,
                    )
                )
        except Exception:  # noqa: BLE001 - il fallback spaziale è sempre disponibile
            results = []

        # 2) Ricostruzione spaziale dalle parole del livello testo.
        if not results:
            words = self._native_words(page)
            lines = group_words_into_lines(words)
            results = lines_to_results(
                lines,
                pagina=page_no,
                data="",
                origine=ORIGINE_RISULTATO_PDF,
            )

        # 3) Referti testuali riga per riga.
        if not results:
            results = free_text_results(
                raw_text.splitlines(),
                pagina=page_no,
                data="",
                origine=ORIGINE_RISULTATO_PDF,
            )

        page_record = ExtractedPage(
            numero=page_no,
            testo=_clean_page_text(raw_text),
            origine=ORIGINE_PDF,
            confidenza=None,
        )
        return page_record, results

    @staticmethod
    def _native_words(page: "fitz.Page") -> list[WordToken]:
        tokens: list[WordToken] = []
        try:
            raw_words = page.get_text("words")
        except Exception:  # noqa: BLE001
            return tokens
        for item in raw_words:
            if len(item) < 5:
                continue
            text = str(item[4]).strip()
            if not text:
                continue
            tokens.append(
                WordToken(
                    text=text,
                    left=float(item[0]),
                    top=float(item[1]),
                    right=float(item[2]),
                    bottom=float(item[3]),
                    conf=None,
                )
            )
        return tokens

    def _extract_ocr_page(
        self,
        gray: np.ndarray,
        page_no: int,
        progress_callback: ProgressCallback | None,
        total: int,
    ) -> tuple[ExtractedPage, list[ExtractedResult]]:
        words = self.engine.run_tsv(gray, psm=3)
        if not words:
            # Fallback per pagine con layout particolare.
            words = self.engine.run_tsv(gray, psm=11)
        lines = group_words_into_lines(words)
        page_text = "\n".join(line.text for line in lines if line.text.strip())
        confidences = [w.conf for w in words if w.conf is not None and w.text.strip()]
        page_confidence = sum(confidences) / len(confidences) if confidences else None

        results: list[ExtractedResult] = []
        if words:
            if progress_callback:
                progress_callback(page_no, total, "Ricostruzione tabella")
            grid = detect_table_grid(gray)
            if grid is not None:
                rows = rows_from_grid(grid, words)
                results = rows_to_results(
                    rows,
                    pagina=page_no,
                    data="",
                    origine=ORIGINE_RISULTATO_OCR,
                )
            if not results:
                results = lines_to_results(
                    lines,
                    pagina=page_no,
                    data="",
                    origine=ORIGINE_RISULTATO_OCR,
                )
            if not results:
                results = free_text_results(
                    page_text.splitlines(),
                    pagina=page_no,
                    data="",
                    origine=ORIGINE_RISULTATO_OCR,
                )

        page_record = ExtractedPage(
            numero=page_no,
            testo=_clean_page_text(page_text),
            origine=ORIGINE_OCR,
            confidenza=page_confidence,
        )
        return page_record, results


class MedicalOcrPipeline:
    """Facciata usata da interfaccia e test per estrarre un PDF."""

    def __init__(
        self,
        engine: OcrEngine | None = None,
        *,
        dpi: int = DEFAULT_OCR_DPI,
        languages: str = DEFAULT_OCR_LANG,
    ):
        self.engine = engine or OcrEngine.discover(languages=languages)
        self.languages = languages
        self.dpi = int(dpi)

    def extract(
        self,
        pdf_path: str | os.PathLike[str],
        progress_callback: ProgressCallback | None = None,
    ) -> DocumentExtraction:
        return PdfExtractor(
            self.engine, dpi=self.dpi, languages=self.languages
        ).extract(pdf_path, progress_callback=progress_callback)
