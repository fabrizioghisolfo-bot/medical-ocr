"""Archivio permanente basato su un unico file Excel XLSX.

Il file Excel è il database definitivo. Ogni scrittura:
  1. acquisisce un lock tra istanze dell'app;
  2. crea e verifica un backup del file esistente;
  3. modifica una copia in memoria;
  4. salva su un file temporaneo nella stessa cartella e lo verifica;
  5. sostituisce il file solo dopo il controllo riuscito.

In caso di errore il file originale resta intatto. Non viene mai creato
automaticamente un nuovo archivio al posto di uno esistente.
"""

from __future__ import annotations

import os
import re
import shutil
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .constants import (
    ARCHIVE_FILENAME,
    BACKUP_DIR_NAME,
    CORRECTION_FIELDS,
    DEFAULT_OCR_DPI,
    DEFAULT_OCR_LANG,
    FIELD_LABELS,
    ORIGINE_MANUALE,
    PDF_DIR_NAME,
    REQUIRED_SHEETS,
    SCHEMA_VERSION,
    SHEET_CORREZIONI,
    SHEET_DOCUMENTI,
    SHEET_IMPOSTAZIONI,
    SHEET_RISULTATI,
    SHEET_TESTO_OCR,
    STATO_DA_CONTROLLARE,
    STATO_DA_VERIFICARE,
    VALID_STATI,
    VERIFICA_THRESHOLD,
)
from .constants import APP_NAME, APP_VERSION
from .date_utils import normalize_date_input
from .models import (
    AddOutcome,
    ArchiveSnapshot,
    BackupInfo,
    CorrectionRecord,
    DocumentExtraction,
    DocumentRecord,
    IntegrityReport,
    OcrTextRecord,
    ResultRecord,
)
from .path_utils import now_iso, sha256_file, validate_local_path

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
Column = tuple[str, str, int]

RESULT_COLUMNS: list[Column] = [
    ("id_risultato", "ID Risultato", 25),
    ("id_documento", "ID Documento", 25),
    ("esame", "Esame", 34),
    ("valore", "Valore", 16),
    ("unita", "Unità", 14),
    ("intervallo", "Intervallo di riferimento", 24),
    ("data", "Data", 12),
    ("documento", "Documento", 34),
    ("pagina", "Pagina", 8),
    ("stato_verifica", "Stato verifica", 17),
    ("confidenza_ocr", "Confidenza OCR", 13),
    ("origine", "Origine", 12),
    ("esame_ocr", "Esame OCR originale", 34),
    ("valore_ocr", "Valore OCR originale", 16),
    ("unita_ocr", "Unità OCR originale", 14),
    ("intervallo_ocr", "Intervallo OCR originale", 24),
    ("data_ocr", "Data OCR originale", 12),
    ("riga_ocr", "Riga OCR", 50),
    ("corretto_manualmente", "Corretto manualmente", 14),
    ("note", "Note", 30),
    ("data_importazione", "Data importazione", 21),
    ("data_ultima_modifica", "Ultima modifica", 21),
]

DOCUMENT_COLUMNS: list[Column] = [
    ("id_documento", "ID Documento", 25),
    ("nome_file", "Nome file", 36),
    ("hash_sha256", "Hash SHA-256", 68),
    ("data_importazione", "Data importazione", 21),
    ("data_documento", "Data documento", 14),
    ("numero_pagine", "Numero pagine", 10),
    ("dimensione_byte", "Dimensione byte", 16),
    ("percorso_pdf_archivio", "Percorso PDF in archivio", 34),
    ("percorso_pdf_originale", "Percorso PDF originale", 48),
    ("motore_ocr", "Motore OCR", 40),
    ("lingua_ocr", "Lingua OCR", 12),
    ("dpi_ocr", "DPI OCR", 10),
    ("note_manoscritte", "Note manoscritte", 50),
    ("data_ultima_modifica", "Ultima modifica", 21),
]

OCR_COLUMNS: list[Column] = [
    ("id_documento", "ID Documento", 25),
    ("pagina", "Pagina", 8),
    ("segmento", "Segmento", 10),
    ("origine", "Origine testo", 24),
    ("confidenza", "Confidenza media", 14),
    ("testo", "Testo OCR", 100),
]

CORRECTION_COLUMNS: list[Column] = [
    ("id_correzione", "ID Correzione", 25),
    ("data_ora", "Data ora", 21),
    ("id_documento", "ID Documento", 25),
    ("id_risultato", "ID Risultato", 25),
    ("campo", "Campo", 24),
    ("valore_precedente", "Valore precedente", 34),
    ("valore_nuovo", "Valore nuovo", 34),
    ("nota", "Nota", 36),
]

SETTINGS_COLUMNS: list[Column] = [
    ("chiave", "Chiave", 28),
    ("valore", "Valore", 70),
    ("descrizione", "Descrizione", 80),
]

RESULT_KEYS = [c[0] for c in RESULT_COLUMNS]
DOCUMENT_KEYS = [c[0] for c in DOCUMENT_COLUMNS]
OCR_KEYS = [c[0] for c in OCR_COLUMNS]
CORRECTION_KEYS = [c[0] for c in CORRECTION_COLUMNS]
SETTINGS_KEYS = [c[0] for c in SETTINGS_COLUMNS]

_SHEETS: dict[str, list[Column]] = {
    SHEET_RISULTATI: RESULT_COLUMNS,
    SHEET_DOCUMENTI: DOCUMENT_COLUMNS,
    SHEET_TESTO_OCR: OCR_COLUMNS,
    SHEET_CORREZIONI: CORRECTION_COLUMNS,
    SHEET_IMPOSTAZIONI: SETTINGS_COLUMNS,
}

AUTO_BACKUP_KEEP = 40
OCR_CHUNK_SIZE = 30000
_EXCEL_CELL_MAX = 32767
_ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_BACKUP_STAMP_RE = re.compile(r"^(\d{8}-\d{6}-\d{6})_(.+)$")

_DEFAULT_SETTINGS: dict[str, tuple[str, str]] = {
    "versione_struttura": (
        SCHEMA_VERSION,
        "Versione della struttura dell'archivio Excel",
    ),
    "versione_applicazione": (APP_VERSION, "Versione dell'applicazione che ha creato l'archivio"),
    "id_archivio": ("", "Identificativo univoco dell'archivio"),
    "data_creazione": ("", "Data e ora di creazione dell'archivio"),
    "applicazione": (APP_NAME, "Applicazione proprietaria dell'archivio"),
    "motore_ocr": ("Tesseract OCR 5 + PyMuPDF + OpenCV", "Motore OCR predefinito"),
    "lingua_ocr": (DEFAULT_OCR_LANG, "Lingue OCR predefinite"),
    "dpi_ocr": (str(DEFAULT_OCR_DPI), "Risoluzione OCR predefinita"),
    "ultima_importazione": ("", "Data e ora dell'ultima importazione riuscita"),
    "ultimo_documento": ("", "ID dell'ultimo documento importato"),
    "ultima_modifica": ("", "Data e ora dell'ultima modifica manuale"),
}


# ---------------------------------------------------------------------------
# Errori
# ---------------------------------------------------------------------------
class ArchiveError(RuntimeError):
    """Errore generale dell'archivio con messaggio mostrabile all'utente."""


class ArchiveBusyError(ArchiveError):
    pass


class ArchiveCorruptedError(ArchiveError):
    pass


class ArchiveSchemaError(ArchiveError):
    pass


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------
def _xml_safe(value: Any) -> str:
    """Rende una stringa compatibile con i limiti XML/Excel."""

    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = _ILLEGAL_XML_RE.sub("", text)
    if len(text) > _EXCEL_CELL_MAX:
        text = text[:_EXCEL_CELL_MAX]
    return text


def _cell_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return _xml_safe(value)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _raw_text(value: Any) -> str:
    """Testo senza strip: i segmenti OCR devono ricongiungersi senza perdere spazi."""

    if value is None:
        return ""
    return str(value)


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(str(value).strip().replace(",", ".")))
    except (TypeError, ValueError):
        return default


def _to_float(value: Any) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _iso_date_or_empty(value: str) -> str:
    try:
        return normalize_date_input(value)
    except ValueError:
        return ""


def _is_iso_date(value: str) -> bool:
    if not value:
        return True
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _new_id(prefix: str, existing: set[str]) -> str:
    for _ in range(100):
        candidate = f"{prefix}-{uuid.uuid4().hex[:12].upper()}"
        if candidate not in existing:
            existing.add(candidate)
            return candidate
    raise ArchiveError("Impossibile generare un identificativo univoco.")


def _clean_filename(name: str) -> str:
    cleaned = Path(str(name).replace("\\", "/")).name.strip()
    return cleaned or "documento.pdf"


def _header_values(ws: Worksheet) -> list[str]:
    first = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
    return ["" if value is None else str(value) for value in (first or [])]


def _header_index(ws: Worksheet) -> dict[str, int]:
    """Indice colonna (1-based) per nome di intestazione."""

    return {name: idx for idx, name in enumerate(_header_values(ws), start=1) if name}


def _iter_rows_as_dicts(ws: Worksheet, columns: list[Column]) -> Iterator[dict[str, Any]]:
    """Itera le righe dati mappando le intestazioni sui nomi interni."""

    header_to_key = {header: key for key, header, _ in columns}
    keys: list[str | None] = [header_to_key.get(h) for h in _header_values(ws)]
    for values in ws.iter_rows(min_row=2, values_only=True):
        if values is None or all(v is None for v in values):
            continue
        row: dict[str, Any] = {}
        for idx, key in enumerate(keys):
            if key is not None and idx < len(values):
                row[key] = values[idx]
        yield row


def _schema_problems(wb: Workbook) -> list[str]:
    problems: list[str] = []
    for sheet_name in REQUIRED_SHEETS:
        if sheet_name not in wb.sheetnames:
            problems.append(f"Foglio mancante: {sheet_name}")
    if problems:
        return problems
    for sheet_name, columns in _SHEETS.items():
        ws = wb[sheet_name]
        headers = _header_values(ws)
        expected = [header for _, header, _ in columns]
        if headers[: len(expected)] != expected:
            problems.append(
                f"Intestazioni non valide nel foglio {sheet_name}: attese {len(expected)} colonne "
                "dello schema Medical OCR."
            )
    return problems


def _settings_from_ws(ws: Worksheet) -> dict[str, str]:
    settings: dict[str, str] = {}
    for row in _iter_rows_as_dicts(ws, SETTINGS_COLUMNS):
        key = _text(row.get("chiave"))
        if key:
            settings[key] = _text(row.get("valore"))
    return settings


def _doc_from_row(row: dict[str, Any]) -> DocumentRecord:
    return DocumentRecord(
        id_documento=_text(row.get("id_documento")),
        nome_file=_text(row.get("nome_file")),
        hash_sha256=_text(row.get("hash_sha256")).lower(),
        data_importazione=_text(row.get("data_importazione")),
        data_documento=_text(row.get("data_documento")),
        numero_pagine=_to_int(row.get("numero_pagine")),
        dimensione_byte=_to_int(row.get("dimensione_byte")),
        percorso_pdf_archivio=_text(row.get("percorso_pdf_archivio")),
        percorso_pdf_originale=_text(row.get("percorso_pdf_originale")),
        motore_ocr=_text(row.get("motore_ocr")),
        lingua_ocr=_text(row.get("lingua_ocr")),
        dpi_ocr=_to_int(row.get("dpi_ocr"), DEFAULT_OCR_DPI),
        note_manoscritte=_text(row.get("note_manoscritte")),
        data_ultima_modifica=_text(row.get("data_ultima_modifica")),
    )


def _result_from_row(row: dict[str, Any]) -> ResultRecord:
    return ResultRecord(
        id_risultato=_text(row.get("id_risultato")),
        id_documento=_text(row.get("id_documento")),
        esame=_text(row.get("esame")),
        valore=_text(row.get("valore")),
        unita=_text(row.get("unita")),
        intervallo=_text(row.get("intervallo")),
        data=_text(row.get("data")),
        documento=_text(row.get("documento")),
        pagina=_to_int(row.get("pagina"), 1),
        stato_verifica=_text(row.get("stato_verifica")),
        confidenza_ocr=_to_float(row.get("confidenza_ocr")),
        esame_ocr=_text(row.get("esame_ocr")),
        valore_ocr=_text(row.get("valore_ocr")),
        unita_ocr=_text(row.get("unita_ocr")),
        intervallo_ocr=_text(row.get("intervallo_ocr")),
        data_ocr=_text(row.get("data_ocr")),
        riga_ocr=_text(row.get("riga_ocr")),
        corretto_manualmente=_text(row.get("corretto_manualmente")) or "NO",
        note=_text(row.get("note")),
        data_importazione=_text(row.get("data_importazione")),
        data_ultima_modifica=_text(row.get("data_ultima_modifica")),
        origine=_text(row.get("origine")),
    )


def _ocr_from_row(row: dict[str, Any]) -> OcrTextRecord:
    return OcrTextRecord(
        id_documento=_text(row.get("id_documento")),
        pagina=_to_int(row.get("pagina"), 1),
        segmento=_to_int(row.get("segmento"), 1),
        origine=_text(row.get("origine")),
        confidenza=_to_float(row.get("confidenza")),
        testo=_raw_text(row.get("testo")),
    )


def _correction_from_row(row: dict[str, Any]) -> CorrectionRecord:
    return CorrectionRecord(
        id_correzione=_text(row.get("id_correzione")),
        data_ora=_text(row.get("data_ora")),
        id_documento=_text(row.get("id_documento")),
        id_risultato=_text(row.get("id_risultato")),
        campo=_text(row.get("campo")),
        valore_precedente=_text(row.get("valore_precedente")),
        valore_nuovo=_text(row.get("valore_nuovo")),
        nota=_text(row.get("nota")),
    )


# ---------------------------------------------------------------------------
# Stili e scrittura
# ---------------------------------------------------------------------------
_HEADER_FILL = PatternFill("solid", fgColor="0F766E")
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
_HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
_BODY_ALIGN = Alignment(vertical="top", wrap_text=True)
_THIN_BORDER = Border(bottom=Side(style="thin", color="CBD5E1"))


def _style_header(ws: Worksheet, columns: list[Column]) -> None:
    for idx, (_, header, width) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=idx, value=header)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = _HEADER_ALIGN
        cell.border = _THIN_BORDER
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[1].height = 28
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}1"
    ws.sheet_view.showGridLines = False


def _refresh_sheet_layout(ws: Worksheet, columns: list[Column]) -> None:
    last_row = max(1, ws.max_row)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{last_row}"
    ws.freeze_panes = "A2"


def _append_dict(ws: Worksheet, columns: list[Column], values: dict[str, Any]) -> int:
    row_idx = ws.max_row + 1
    for col_idx, (key, _, _) in enumerate(columns, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=_cell_value(values.get(key)))
        cell.alignment = _BODY_ALIGN
    return row_idx


def _upsert_settings(ws: Worksheet, updates: dict[str, str]) -> None:
    index = _header_index(ws)
    key_col = index["Chiave"]
    value_col = index["Valore"]
    desc_col = index["Descrizione"]
    existing: dict[str, int] = {}
    for row_idx in range(2, ws.max_row + 1):
        key = _text(ws.cell(row=row_idx, column=key_col).value)
        if key:
            existing[key] = row_idx
    for key, value in updates.items():
        if key in existing:
            ws.cell(row=existing[key], column=value_col, value=_xml_safe(value))
        else:
            row_idx = ws.max_row + 1
            ws.cell(row=row_idx, column=key_col, value=_xml_safe(key))
            ws.cell(row=row_idx, column=value_col, value=_xml_safe(value))
            ws.cell(
                row=row_idx,
                column=desc_col,
                value=_DEFAULT_SETTINGS.get(key, ("", ""))[1],
            )


def _new_workbook(archive_id: str | None = None) -> Workbook:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = SHEET_RISULTATI
    for sheet_name in (SHEET_DOCUMENTI, SHEET_TESTO_OCR, SHEET_CORREZIONI, SHEET_IMPOSTAZIONI):
        wb.create_sheet(sheet_name)

    for sheet_name, columns in _SHEETS.items():
        _style_header(wb[sheet_name], columns)

    settings = dict(_DEFAULT_SETTINGS)
    settings["id_archivio"] = (archive_id or str(uuid.uuid4()), _DEFAULT_SETTINGS["id_archivio"][1])
    settings["data_creazione"] = (now_iso(), _DEFAULT_SETTINGS["data_creazione"][1])
    settings_ws = wb[SHEET_IMPOSTAZIONI]
    for key, (value, description) in settings.items():
        row_idx = settings_ws.max_row + 1
        settings_ws.cell(row=row_idx, column=1, value=key)
        settings_ws.cell(row=row_idx, column=2, value=value)
        settings_ws.cell(row=row_idx, column=3, value=description)

    wb.properties.title = "Medical OCR - Archivio sanitario"
    wb.properties.subject = "Risultati di esami e documenti importati"
    wb.properties.creator = APP_NAME
    wb.properties.description = "Archivio locale permanente di Medical OCR"
    return wb


def _write_temp_workbook(wb: Workbook, folder: Path, stem: str) -> Path:
    temp_path = folder / f".{stem}.{uuid.uuid4().hex}.tmp.xlsx"
    try:
        wb.save(temp_path)
        with open(temp_path, "rb+") as handle:
            os.fsync(handle.fileno())
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    return temp_path


def _replace_file(temp_path: Path, target_path: Path, action: str) -> None:
    try:
        os.replace(temp_path, target_path)
    except PermissionError as exc:
        raise ArchiveError(
            f"Impossibile {action}: il file Excel è aperto in un altro programma "
            f"oppure non è scrivibile ({target_path}). Chiudi Excel e riprova. "
            "L'archivio esistente non è stato modificato."
        ) from exc
    except OSError as exc:
        raise ArchiveError(
            f"Impossibile {action} ({target_path}): {exc}. "
            "L'archivio esistente non è stato modificato."
        ) from exc


def _verify_workbook_file(path: Path) -> dict[str, str]:
    """Verifica strutturale di un file XLSX; solleva ArchiveCorruptedError."""

    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ArchiveCorruptedError(f"File Excel non leggibile ({path}): {exc}") from exc
    try:
        problems = _schema_problems(wb)
        if problems:
            raise ArchiveCorruptedError(
                "Struttura archivio non valida: " + "; ".join(problems)
            )
        settings = _settings_from_ws(wb[SHEET_IMPOSTAZIONI])
        version = settings.get("versione_struttura", "")
        if version != SCHEMA_VERSION:
            raise ArchiveSchemaError(
                f"Versione della struttura dell'archivio non supportata: "
                f"trovata '{version}', supportata '{SCHEMA_VERSION}'."
            )
        return settings
    finally:
        wb.close()


def _validate_integrity_at(path: Path) -> IntegrityReport:
    path = Path(path)
    errors: list[str] = []
    warnings: list[str] = []
    counts: dict[str, int] = {}

    if not path.is_file():
        return IntegrityReport(False, [f"File non trovato: {path}"], [], {})
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        return IntegrityReport(False, [f"File Excel non leggibile: {exc}"], [], {})
    try:
        problems = _schema_problems(wb)
        if problems:
            return IntegrityReport(False, problems, [], {})

        settings = _settings_from_ws(wb[SHEET_IMPOSTAZIONI])
        if settings.get("versione_struttura") != SCHEMA_VERSION:
            errors.append(
                f"Versione struttura '{settings.get('versione_struttura', '')}' diversa "
                f"da quella supportata '{SCHEMA_VERSION}'."
            )

        docs = [_doc_from_row(r) for r in _iter_rows_as_dicts(wb[SHEET_DOCUMENTI], DOCUMENT_COLUMNS)]
        results = [_result_from_row(r) for r in _iter_rows_as_dicts(wb[SHEET_RISULTATI], RESULT_COLUMNS)]
        ocr_rows = [_ocr_from_row(r) for r in _iter_rows_as_dicts(wb[SHEET_TESTO_OCR], OCR_COLUMNS)]
        corrections = [
            _correction_from_row(r)
            for r in _iter_rows_as_dicts(wb[SHEET_CORREZIONI], CORRECTION_COLUMNS)
        ]
        counts = {
            "documenti": len(docs),
            "risultati": len(results),
            "pagine_ocr": len(ocr_rows),
            "correzioni": len(corrections),
        }

        # --- DOCUMENTI ---
        seen_doc_ids: set[str] = set()
        seen_hashes: dict[str, str] = {}
        doc_ids: set[str] = set()
        docs_by_id: dict[str, DocumentRecord] = {}
        for idx, doc in enumerate(docs, start=2):
            label = doc.id_documento or f"riga {idx}"
            if not doc.id_documento:
                errors.append(f"DOCUMENTI riga {idx}: ID documento mancante.")
                continue
            if doc.id_documento in seen_doc_ids:
                errors.append(f"DOCUMENTI: ID documento duplicato '{doc.id_documento}'.")
            seen_doc_ids.add(doc.id_documento)
            doc_ids.add(doc.id_documento)
            docs_by_id[doc.id_documento] = doc
            if not _SHA256_RE.fullmatch(doc.hash_sha256):
                errors.append(f"DOCUMENTI '{label}': hash SHA-256 mancante o non valido.")
            elif doc.hash_sha256 in seen_hashes:
                errors.append(
                    f"DOCUMENTI: hash duplicato tra '{seen_hashes[doc.hash_sha256]}' e '{label}'."
                )
            else:
                seen_hashes[doc.hash_sha256] = label
            if doc.numero_pagine <= 0:
                errors.append(f"DOCUMENTI '{label}': numero pagine non valido ({doc.numero_pagine}).")
            if not _is_iso_date(doc.data_documento):
                warnings.append(
                    f"DOCUMENTI '{label}': data documento non in formato ISO ({doc.data_documento})."
                )
            if doc.percorso_pdf_archivio:
                pdf_path = Path(doc.percorso_pdf_archivio)
                if not pdf_path.is_absolute():
                    pdf_path = path.parent / pdf_path
                if not pdf_path.is_file():
                    warnings.append(
                        f"DOCUMENTI '{label}': copia PDF non trovata ({doc.percorso_pdf_archivio})."
                    )
            else:
                warnings.append(f"DOCUMENTI '{label}': percorso PDF in archivio mancante.")

        # --- RISULTATI ---
        seen_result_ids: set[str] = set()
        result_ids: set[str] = set()
        for idx, res in enumerate(results, start=2):
            label = res.id_risultato or f"riga {idx}"
            if not res.id_risultato:
                errors.append(f"RISULTATI riga {idx}: ID risultato mancante.")
            elif res.id_risultato in seen_result_ids:
                errors.append(f"RISULTATI: ID risultato duplicato '{res.id_risultato}'.")
            seen_result_ids.add(res.id_risultato)
            result_ids.add(res.id_risultato)
            if res.id_documento not in doc_ids:
                errors.append(
                    f"RISULTATI '{label}': documento collegato inesistente '{res.id_documento}'."
                )
            if res.stato_verifica not in VALID_STATI:
                errors.append(
                    f"RISULTATI '{label}': stato di verifica non valido '{res.stato_verifica}'."
                )
            if res.pagina <= 0:
                errors.append(f"RISULTATI '{label}': numero pagina non valido ({res.pagina}).")
            doc = docs_by_id.get(res.id_documento)
            if doc is not None:
                if res.pagina > doc.numero_pagine:
                    warnings.append(
                        f"RISULTATI '{label}': pagina {res.pagina} oltre le pagine del documento ({doc.numero_pagine})."
                    )
                if res.documento and res.documento != doc.nome_file:
                    warnings.append(
                        f"RISULTATI '{label}': nome documento diverso da DOCUMENTI."
                    )
            if res.confidenza_ocr is not None and not (0.0 <= res.confidenza_ocr <= 1.0):
                warnings.append(
                    f"RISULTATI '{label}': confidenza OCR fuori intervallo ({res.confidenza_ocr})."
                )
            if not _is_iso_date(res.data):
                warnings.append(f"RISULTATI '{label}': data non in formato ISO ({res.data}).")
            if not res.esame:
                warnings.append(f"RISULTATI '{label}': esame vuoto.")
            if not res.valore:
                warnings.append(f"RISULTATI '{label}': valore vuoto.")
            if res.corretto_manualmente not in ("SI", "NO"):
                warnings.append(
                    f"RISULTATI '{label}': flag corretto manualmente non valido "
                    f"({res.corretto_manualmente})."
                )

        # --- TESTO_OCR ---
        seen_ocr_keys: set[tuple[str, int, int]] = set()
        ocr_pages_by_doc: dict[str, set[int]] = {}
        for idx, row in enumerate(ocr_rows, start=2):
            if row.id_documento not in doc_ids:
                errors.append(
                    f"TESTO_OCR riga {idx}: documento collegato inesistente '{row.id_documento}'."
                )
            if row.pagina <= 0 or row.segmento <= 0:
                errors.append(
                    f"TESTO_OCR riga {idx}: pagina/segmento non validi ({row.pagina}/{row.segmento})."
                )
            key = (row.id_documento, row.pagina, row.segmento)
            if key in seen_ocr_keys:
                errors.append(
                    f"TESTO_OCR: riga duplicata per documento={row.id_documento}, "
                    f"pagina={row.pagina}, segmento={row.segmento}."
                )
            seen_ocr_keys.add(key)
            ocr_pages_by_doc.setdefault(row.id_documento, set()).add(row.pagina)
        for doc_id, doc in docs_by_id.items():
            pages = ocr_pages_by_doc.get(doc_id, set())
            if pages and max(pages) > doc.numero_pagine:
                warnings.append(
                    f"DOCUMENTI '{doc_id}': TESTO_OCR contiene pagine oltre il numero dichiarato."
                )
            has_results = any(r.id_documento == doc_id for r in results)
            if has_results and not pages:
                warnings.append(f"DOCUMENTI '{doc_id}': risultati presenti ma testo OCR assente.")

        # --- CORREZIONI ---
        seen_corr_ids: set[str] = set()
        for idx, corr in enumerate(corrections, start=2):
            if not corr.id_correzione:
                errors.append(f"CORREZIONI riga {idx}: ID correzione mancante.")
            elif corr.id_correzione in seen_corr_ids:
                errors.append(f"CORREZIONI: ID correzione duplicato '{corr.id_correzione}'.")
            seen_corr_ids.add(corr.id_correzione)
            if corr.id_documento and corr.id_documento not in doc_ids:
                warnings.append(
                    f"CORREZIONI '{corr.id_correzione}': documento collegato inesistente."
                )
            if corr.id_risultato and corr.id_risultato not in result_ids:
                warnings.append(
                    f"CORREZIONI '{corr.id_correzione}': risultato collegato inesistente."
                )

        return IntegrityReport(ok=not errors, errors=errors, warnings=warnings, counts=counts)
    finally:
        wb.close()


# ---------------------------------------------------------------------------
# Archivio
# ---------------------------------------------------------------------------
class ArchiveStore:
    """Accesso all'unico file XLSX scelto dall'utente."""

    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path).expanduser().resolve()
        self.folder = self.path.parent

    # ----- percorsi -----
    @property
    def pdf_dir(self) -> Path:
        return self.folder / PDF_DIR_NAME

    @property
    def backup_dir(self) -> Path:
        return self.folder / BACKUP_DIR_NAME

    def pdf_path(self, relative_path: str) -> Path:
        p = Path(relative_path)
        return p if p.is_absolute() else self.folder / p

    def _ensure_dirs(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    # ----- creazione / apertura -----
    @classmethod
    def create_archive(
        cls, folder: str | os.PathLike[str], filename: str = ARCHIVE_FILENAME
    ) -> "ArchiveStore":
        folder_path = Path(folder).expanduser().resolve()
        validate_local_path(folder_path)
        if folder_path.exists() and not folder_path.is_dir():
            raise ArchiveError(f"Il percorso scelto non è una cartella: {folder_path}")
        if Path(filename).name != filename or not filename.lower().endswith(".xlsx"):
            raise ArchiveError("Il nome dell'archivio deve essere un semplice file .xlsx.")
        target = folder_path / filename
        if target.exists():
            raise ArchiveError(
                f"Esiste già un archivio in questa posizione: {target}. "
                "Usa 'Apri archivio esistente' per non sovrascriverlo."
            )
        folder_path.mkdir(parents=True, exist_ok=True)
        wb = _new_workbook()
        temp_path: Path | None = None
        try:
            temp_path = _write_temp_workbook(wb, folder_path, target.stem)
            _verify_workbook_file(temp_path)
            if target.exists():
                raise ArchiveError(f"L'archivio è stato creato nel frattempo: {target}")
            _replace_file(temp_path, target, "creare l'archivio")
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            wb.close()
        store = cls(target)
        store._ensure_dirs()
        return store

    @classmethod
    def open_archive(cls, path: str | os.PathLike[str]) -> "ArchiveStore":
        target = Path(path).expanduser().resolve()
        if not target.exists():
            raise ArchiveError(f"Archivio non trovato: {target}")
        if not target.is_file():
            raise ArchiveError(f"Il percorso dell'archivio non è un file: {target}")
        _verify_workbook_file(target)
        return cls(target)

    # ----- lock -----
    @contextmanager
    def _exclusive_lock(self, timeout: float = 10.0) -> Iterator[None]:
        self.folder.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(self.path.name + ".lock")
        handle = open(lock_path, "a+b")  # noqa: SIM115 - gestito nel finally
        acquired = False
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            deadline = time.monotonic() + timeout
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise ArchiveBusyError(
                            "L'archivio è in uso da un'altra operazione o istanza di Medical OCR. "
                            "Attendi la fine dell'operazione e riprova."
                        ) from exc
                    time.sleep(0.05)
            yield
        finally:
            if acquired:
                try:
                    handle.seek(0)
                    if os.name == "nt":
                        import msvcrt

                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            handle.close()

    # ----- backup -----
    def _make_backup_file(self, reason: str, verify: bool = True) -> Path:
        if not self.path.is_file():
            raise ArchiveError("Archivio non trovato: impossibile creare il backup.")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        safe_reason = re.sub(r"[^a-z0-9_-]+", "-", reason.lower()).strip("-") or "backup"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self.backup_dir / f"{self.path.stem}_{stamp}_{safe_reason}.xlsx"
        counter = 1
        while target.exists():
            target = self.backup_dir / f"{self.path.stem}_{stamp}_{safe_reason}_{counter}.xlsx"
            counter += 1
        # openpyxl riconosce il formato dall'estensione: il temporaneo deve
        # comunque terminare con .xlsx.
        temp_path = self.backup_dir / f".{target.name}.tmp.xlsx"
        try:
            shutil.copy2(self.path, temp_path)
            if verify:
                _verify_workbook_file(temp_path)
            with open(temp_path, "rb+") as handle:
                os.fsync(handle.fileno())
            os.replace(temp_path, target)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return target

    def _list_backups_unlocked(self) -> list[BackupInfo]:
        if not self.backup_dir.is_dir():
            return []
        prefix = self.path.stem + "_"
        items: list[BackupInfo] = []
        for file in self.backup_dir.glob("*.xlsx"):
            if file.name.startswith("."):
                continue
            reason = "sconosciuto"
            created_at = ""
            rest = file.stem[len(prefix) :] if file.stem.startswith(prefix) else ""
            match = _BACKUP_STAMP_RE.match(rest)
            if match:
                stamp, reason = match.group(1), match.group(2)
                try:
                    created_at = datetime.strptime(stamp, "%Y%m%d-%H%M%S-%f").isoformat(
                        timespec="seconds"
                    )
                except ValueError:
                    created_at = ""
            if not created_at:
                try:
                    created_at = datetime.fromtimestamp(file.stat().st_mtime).astimezone().isoformat(
                        timespec="seconds"
                    )
                except OSError:
                    created_at = ""
            try:
                sise = file.stat().st_size
            except OSError:
                sise = 0
            items.append(BackupInfo(path=file, created_at=created_at, size_bytes=sise, reason=reason))
        items.sort(key=lambda b: (b.created_at, b.path.name), reverse=True)
        return items

    def list_backups(self) -> list[BackupInfo]:
        return self._list_backups_unlocked()

    def _prune_automatic_backups(self) -> None:
        backups = [b for b in self._list_backups_unlocked() if b.reason != "manuale"]
        for old in backups[AUTO_BACKUP_KEEP:]:
            try:
                old.path.unlink()
            except OSError:
                pass

    def create_backup(self, reason: str = "manuale") -> Path:
        with self._exclusive_lock():
            _verify_workbook_file(self.path)
            backup = self._make_backup_file(reason, verify=True)
            if reason != "manuale":
                self._prune_automatic_backups()
            return backup

    def restore_backup(self, backup_path: str | os.PathLike[str]) -> None:
        source = Path(backup_path).expanduser().resolve()
        if not source.is_file():
            raise ArchiveError(f"Backup non trovato: {source}")
        with self._exclusive_lock():
            _verify_workbook_file(source)
            report = _validate_integrity_at(source)
            if not report.ok:
                raise ArchiveError(
                    "Il backup selezionato non supera il controllo di integrità e non può "
                    "essere ripristinato:\n" + "\n".join(report.errors)
                )
            if self.path.exists():
                # Anche se l'archivio attuale fosse corrotto, va conservato prima.
                self._make_backup_file("pre-ripristino", verify=False)
            self.folder.mkdir(parents=True, exist_ok=True)
            temp_path = self.folder / f".{self.path.stem}.ripristino.{uuid.uuid4().hex}.tmp.xlsx"
            try:
                shutil.copy2(source, temp_path)
                _verify_workbook_file(temp_path)
                _replace_file(temp_path, self.path, "ripristinare il backup")
            finally:
                temp_path.unlink(missing_ok=True)
            self._prune_automatic_backups()

    # ----- lettura -----
    def _load_read_workbook(self):
        if not self.path.is_file():
            raise ArchiveError(f"Archivio non trovato: {self.path}")
        try:
            wb = load_workbook(self.path, read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001
            raise ArchiveCorruptedError(f"Archivio non leggibile: {exc}") from exc
        try:
            problems = _schema_problems(wb)
            if problems:
                raise ArchiveCorruptedError("; ".join(problems))
        except Exception:
            wb.close()
            raise
        return wb

    def _load_edit_workbook(self):
        if not self.path.is_file():
            raise ArchiveError(f"Archivio non trovato: {self.path}")
        try:
            wb = load_workbook(self.path)
        except Exception as exc:  # noqa: BLE001
            raise ArchiveCorruptedError(f"Archivio non leggibile: {exc}") from exc
        problems = _schema_problems(wb)
        if problems:
            wb.close()
            raise ArchiveCorruptedError("; ".join(problems))
        settings = _settings_from_ws(wb[SHEET_IMPOSTAZIONI])
        if settings.get("versione_struttura") != SCHEMA_VERSION:
            wb.close()
            raise ArchiveSchemaError(
                f"Versione della struttura dell'archivio non supportata: "
                f"trovata '{settings.get('versione_struttura', '')}', "
                f"supportata '{SCHEMA_VERSION}'."
            )
        return wb

    def load_snapshot(self) -> ArchiveSnapshot:
        with self._exclusive_lock():
            wb = self._load_read_workbook()
            try:
                return ArchiveSnapshot(
                    impostazioni=_settings_from_ws(wb[SHEET_IMPOSTAZIONI]),
                    documenti=[
                        _doc_from_row(r)
                        for r in _iter_rows_as_dicts(wb[SHEET_DOCUMENTI], DOCUMENT_COLUMNS)
                    ],
                    risultati=[
                        _result_from_row(r)
                        for r in _iter_rows_as_dicts(wb[SHEET_RISULTATI], RESULT_COLUMNS)
                    ],
                    testo_ocr=[
                        _ocr_from_row(r)
                        for r in _iter_rows_as_dicts(wb[SHEET_TESTO_OCR], OCR_COLUMNS)
                    ],
                    correzioni=[
                        _correction_from_row(r)
                        for r in _iter_rows_as_dicts(wb[SHEET_CORREZIONI], CORRECTION_COLUMNS)
                    ],
                )
            except ArchiveError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ArchiveCorruptedError(f"Errore nella lettura dei dati: {exc}") from exc
            finally:
                wb.close()

    def find_document_by_hash(self, hash_sha256: str) -> DocumentRecord | None:
        digest = (hash_sha256 or "").lower()
        with self._exclusive_lock():
            wb = self._load_read_workbook()
            try:
                for row in _iter_rows_as_dicts(wb[SHEET_DOCUMENTI], DOCUMENT_COLUMNS):
                    if _text(row.get("hash_sha256")).lower() == digest:
                        return _doc_from_row(row)
                return None
            finally:
                wb.close()

    def get_document(self, document_id: str) -> DocumentRecord | None:
        snapshot = self.load_snapshot()
        return snapshot.documenti_per_id().get(document_id)

    def get_result(self, result_id: str) -> ResultRecord | None:
        for result in self.load_snapshot().risultati:
            if result.id_risultato == result_id:
                return result
        return None

    # ----- scrittura -----
    def _save_with_backup(self, wb: Workbook, reason: str) -> Path:
        """Backup + salvataggio atomico verificato. Il file originale resta intatto se fallisce."""

        backup = self._make_backup_file(reason, verify=True)
        temp_path: Path | None = None
        try:
            temp_path = _write_temp_workbook(wb, self.folder, self.path.stem)
            _verify_workbook_file(temp_path)
            _replace_file(temp_path, self.path, "salvare l'archivio")
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        self._prune_automatic_backups()
        return backup

    def add_document(
        self,
        source_pdf: str | os.PathLike[str],
        extraction: DocumentExtraction,
        original_filename: str | None = None,
    ) -> AddOutcome:
        """Aggiunge un documento e i suoi risultati, senza sovrascrivere nulla.

        Se l'hash SHA-256 è già presente, non esegue alcuna scrittura e restituisce
        esito "duplicato".
        """

        source = Path(source_pdf).expanduser().resolve()
        if not source.is_file():
            raise ArchiveError(f"PDF non trovato: {source}")
        digest = sha256_file(source)
        self._ensure_dirs()

        with self._exclusive_lock():
            wb = self._load_edit_workbook()
            pdf_created: Path | None = None
            saved_backup: Path | None = None
            try:
                docs_ws = wb[SHEET_DOCUMENTI]
                results_ws = wb[SHEET_RISULTATI]
                ocr_ws = wb[SHEET_TESTO_OCR]
                corr_ws = wb[SHEET_CORREZIONI]
                settings_ws = wb[SHEET_IMPOSTAZIONI]

                existing_docs = [
                    _doc_from_row(r)
                    for r in _iter_rows_as_dicts(docs_ws, DOCUMENT_COLUMNS)
                ]
                for doc in existing_docs:
                    if doc.hash_sha256.lower() == digest:
                        return AddOutcome(
                            esito="duplicato",
                            id_documento=doc.id_documento,
                            nome_file=doc.nome_file,
                            numero_risultati=sum(
                                1
                                for r in _iter_rows_as_dicts(results_ws, RESULT_COLUMNS)
                                if _text(r.get("id_documento")) == doc.id_documento
                            ),
                            messaggio=(
                                f"PDF già importato come '{doc.nome_file}' "
                                f"(documento {doc.id_documento}). Nessuna duplicazione eseguita."
                            ),
                        )

                used_doc_ids = {d.id_documento for d in existing_docs}
                used_result_ids = {
                    _text(r.get("id_risultato"))
                    for r in _iter_rows_as_dicts(results_ws, RESULT_COLUMNS)
                }
                used_corr_ids = {
                    _text(r.get("id_correzione"))
                    for r in _iter_rows_as_dicts(corr_ws, CORRECTION_COLUMNS)
                }

                doc_id = _new_id("DOC", used_doc_ids)
                target_pdf = self.pdf_dir / f"{doc_id}.pdf"
                while target_pdf.exists():
                    doc_id = _new_id("DOC", used_doc_ids)
                    target_pdf = self.pdf_dir / f"{doc_id}.pdf"

                timestamp = now_iso()
                file_name = _clean_filename(original_filename or source.name)
                doc_date = _iso_date_or_empty(extraction.data_documento)
                page_count = extraction.numero_pagine or len(extraction.pagine)
                if page_count <= 0:
                    raise ArchiveError("Il PDF non contiene pagine utilizzabili.")

                # Copia il PDF nell'archivio: il documento resta consultabile anche
                # se il file originale viene spostato o eliminato.
                tmp_pdf = self.pdf_dir / f".{doc_id}.pdf.tmp"
                try:
                    shutil.copy2(source, tmp_pdf)
                    os.replace(tmp_pdf, target_pdf)
                finally:
                    tmp_pdf.unlink(missing_ok=True)
                pdf_created = target_pdf

                doc_record = DocumentRecord(
                    id_documento=doc_id,
                    nome_file=file_name,
                    hash_sha256=digest,
                    data_importazione=timestamp,
                    data_documento=doc_date,
                    numero_pagine=page_count,
                    dimensione_byte=source.stat().st_size,
                    percorso_pdf_archivio=f"{PDF_DIR_NAME}/{target_pdf.name}",
                    percorso_pdf_originale=str(source),
                    motore_ocr=extraction.motore,
                    lingua_ocr=extraction.lingua,
                    dpi_ocr=int(extraction.dpi or DEFAULT_OCR_DPI),
                    note_manoscritte="",
                    data_ultima_modifica=timestamp,
                )
                _append_dict(docs_ws, DOCUMENT_COLUMNS, asdict(doc_record))

                result_count = 0
                for item in extraction.risultati:
                    result_id = _new_id("RES", used_result_ids)
                    data_value = _iso_date_or_empty(item.data) or doc_date
                    conf = None if item.confidenza is None else max(0.0, min(1.0, float(item.confidenza)))
                    if conf is not None and conf < VERIFICA_THRESHOLD:
                        stato = STATO_DA_CONTROLLARE
                    else:
                        stato = STATO_DA_VERIFICARE
                    record = ResultRecord(
                        id_risultato=result_id,
                        id_documento=doc_id,
                        esame=_xml_safe(item.esame).strip(),
                        valore=_xml_safe(item.valore).strip(),
                        unita=_xml_safe(item.unita).strip(),
                        intervallo=_xml_safe(item.intervallo).strip(),
                        data=data_value,
                        documento=file_name,
                        pagina=max(1, int(item.pagina or 1)),
                        stato_verifica=stato,
                        confidenza_ocr=conf,
                        esame_ocr=_xml_safe(item.esame).strip(),
                        valore_ocr=_xml_safe(item.valore).strip(),
                        unita_ocr=_xml_safe(item.unita).strip(),
                        intervallo_ocr=_xml_safe(item.intervallo).strip(),
                        data_ocr=data_value,
                        riga_ocr=_xml_safe(item.riga_ocr).strip(),
                        corretto_manualmente="NO",
                        note="",
                        data_importazione=timestamp,
                        data_ultima_modifica=timestamp,
                        origine=_xml_safe(item.origine).strip(),
                    )
                    _append_dict(results_ws, RESULT_COLUMNS, asdict(record))
                    result_count += 1

                for page in extraction.pagine:
                    page_number = max(1, int(page.numero or 1))
                    # Spezza il testo PRIMA di applicare il limite di cella Excel,
                    # così le pagine molto lunghe non vengono troncate.
                    raw_text = page.testo or ""
                    chunks = (
                        [
                            raw_text[i : i + OCR_CHUNK_SIZE]
                            for i in range(0, len(raw_text), OCR_CHUNK_SIZE)
                        ]
                        if raw_text
                        else [""]
                    )
                    for segment, chunk in enumerate(chunks, start=1):
                        _append_dict(
                            ocr_ws,
                            OCR_COLUMNS,
                            {
                                "id_documento": doc_id,
                                "pagina": page_number,
                                "segmento": segment,
                                "origine": page.origine,
                                "confidenza": page.confidenza,
                                "testo": chunk,
                            },
                        )

                _upsert_settings(
                    settings_ws,
                    {
                        "ultima_importazione": timestamp,
                        "ultimo_documento": doc_id,
                        "ultima_modifica": timestamp,
                    },
                )
                _refresh_sheet_layout(docs_ws, DOCUMENT_COLUMNS)
                _refresh_sheet_layout(results_ws, RESULT_COLUMNS)
                _refresh_sheet_layout(ocr_ws, OCR_COLUMNS)
                saved_backup = self._save_with_backup(wb, "import")
                pdf_created = None  # salvataggio riuscito: la copia PDF resta
                return AddOutcome(
                    esito="importato",
                    id_documento=doc_id,
                    nome_file=file_name,
                    numero_risultati=result_count,
                    messaggio=(
                        f"Importati {result_count} risultati. "
                        f"Backup preventivo: {saved_backup.name}"
                    ),
                )
            except Exception:
                if pdf_created is not None:
                    pdf_created.unlink(missing_ok=True)
                raise
            finally:
                wb.close()

    def add_manual_result(
        self,
        document_id: str,
        fields: dict[str, Any],
        *,
        nota: str = "",
    ) -> ResultRecord:
        """Aggiunge un risultato inserito manualmente (es. trascrizione manoscritta)."""

        esame = _xml_safe(fields.get("esame", "")).strip()
        valore = _xml_safe(fields.get("valore", "")).strip()
        if not esame:
            raise ValueError("Il campo Esame è obbligatorio.")
        if not valore:
            raise ValueError("Il campo Valore è obbligatorio.")
        try:
            data_value = normalize_date_input(str(fields.get("data", "") or ""))
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        try:
            pagina = int(fields.get("pagina", 1) or 1)
        except (TypeError, ValueError) as exc:
            raise ValueError("Numero pagina non valido.") from exc
        if pagina < 1:
            raise ValueError("Il numero pagina deve essere almeno 1.")
        stato = str(fields.get("stato_verifica", "") or STATO_DA_VERIFICARE)
        if stato not in VALID_STATI:
            raise ValueError("Stato di verifica non valido.")
        self._ensure_dirs()

        with self._exclusive_lock():
            wb = self._load_edit_workbook()
            try:
                docs_ws = wb[SHEET_DOCUMENTI]
                docs = {
                    _text(r.get("id_documento")): _doc_from_row(r)
                    for r in _iter_rows_as_dicts(docs_ws, DOCUMENT_COLUMNS)
                }
                doc = docs.get(document_id)
                if doc is None:
                    raise ArchiveError(f"Documento non trovato nell'archivio: {document_id}")
                if pagina > doc.numero_pagine:
                    raise ValueError(
                        f"La pagina {pagina} supera il numero di pagine del documento ({doc.numero_pagine})."
                    )
                results_ws = wb[SHEET_RISULTATI]
                used_results = {
                    _text(r.get("id_risultato"))
                    for r in _iter_rows_as_dicts(results_ws, RESULT_COLUMNS)
                }
                result_id = _new_id("RES", used_results)
                timestamp = now_iso()
                record = ResultRecord(
                    id_risultato=result_id,
                    id_documento=document_id,
                    esame=esame,
                    valore=valore,
                    unita=_xml_safe(fields.get("unita", "")).strip(),
                    intervallo=_xml_safe(fields.get("intervallo", "")).strip(),
                    data=data_value,
                    documento=doc.nome_file,
                    pagina=pagina,
                    stato_verifica=stato,
                    confidenza_ocr=None,
                    esame_ocr="",
                    valore_ocr="",
                    unita_ocr="",
                    intervallo_ocr="",
                    data_ocr="",
                    riga_ocr="",
                    corretto_manualmente="NO",
                    note=_xml_safe(fields.get("note", "")).strip(),
                    data_importazione=timestamp,
                    data_ultima_modifica=timestamp,
                    origine=ORIGINE_MANUALE,
                )
                _append_dict(results_ws, RESULT_COLUMNS, asdict(record))
                _upsert_settings(wb[SHEET_IMPOSTAZIONI], {"ultima_modifica": timestamp})
                _refresh_sheet_layout(results_ws, RESULT_COLUMNS)
                self._save_with_backup(wb, "risultato_manuale")
                return record
            finally:
                wb.close()

    def update_result(
        self,
        result_id: str,
        changes: dict[str, Any],
        *,
        nota: str = "",
    ) -> ResultRecord:
        """Corregge un risultato storico; registra lo storico in CORREZIONI."""

        allowed = {"esame", "valore", "unita", "intervallo", "data", "stato_verifica", "note"}
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Campi non modificabili: {', '.join(sorted(unknown))}")
        cleaned: dict[str, str] = {}
        for key, value in changes.items():
            text_value = _xml_safe("" if value is None else value).strip()
            if key == "data":
                text_value = normalize_date_input(text_value)
            if key == "stato_verifica" and text_value not in VALID_STATI:
                raise ValueError("Stato di verifica non valido.")
            if key in ("esame", "valore") and not text_value:
                raise ValueError(
                    f"Il campo {FIELD_LABELS.get(key, key)} non può essere vuoto."
                )
            cleaned[key] = text_value
        if not cleaned:
            current = self.get_result(result_id)
            if current is None:
                raise ArchiveError(f"Risultato non trovato: {result_id}")
            return current
        self._ensure_dirs()

        with self._exclusive_lock():
            wb = self._load_edit_workbook()
            try:
                results_ws = wb[SHEET_RISULTATI]
                loc = self._locate_row(results_ws, RESULT_COLUMNS, "id_risultato", result_id)
                if loc is None:
                    raise ArchiveError(f"Risultato non trovato: {result_id}")
                row_idx, current = loc
                assert isinstance(current, ResultRecord)
                changes_applied: list[tuple[str, str, str]] = []
                for key, new_value in cleaned.items():
                    old_value = _text(getattr(current, key))
                    if old_value == new_value:
                        continue
                    changes_applied.append((key, old_value, new_value))
                if not changes_applied:
                    return current

                timestamp = now_iso()
                new_values = {key: new_value for key, _, new_value in changes_applied}
                if any(key in CORRECTION_FIELDS for key, _, _ in changes_applied):
                    new_values["corretto_manualmente"] = "SI"
                new_values["data_ultima_modifica"] = timestamp

                index = _header_index(results_ws)
                for key, value in new_values.items():
                    header = next(h for k, h, _ in RESULT_COLUMNS if k == key)
                    results_ws.cell(row=row_idx, column=index[header], value=_cell_value(value))

                corr_ws = wb[SHEET_CORREZIONI]
                used_corr_ids = {
                    _text(r.get("id_correzione"))
                    for r in _iter_rows_as_dicts(corr_ws, CORRECTION_COLUMNS)
                }
                for key, old_value, new_value in changes_applied:
                    corr = CorrectionRecord(
                        id_correzione=_new_id("COR", used_corr_ids),
                        data_ora=timestamp,
                        id_documento=current.id_documento,
                        id_risultato=current.id_risultato,
                        campo=FIELD_LABELS.get(key, key),
                        valore_precedente=old_value,
                        valore_nuovo=new_value,
                        nota=_xml_safe(nota).strip(),
                    )
                    _append_dict(corr_ws, CORRECTION_COLUMNS, asdict(corr))
                _refresh_sheet_layout(corr_ws, CORRECTION_COLUMNS)
                _upsert_settings(wb[SHEET_IMPOSTAZIONI], {"ultima_modifica": timestamp})
                self._save_with_backup(wb, "correzione")
                final = replace(current, **new_values)
                return final
            finally:
                wb.close()

    def update_document_notes(self, document_id: str, note: str) -> DocumentRecord:
        """Salva la trascrizione manuale di annotazioni manoscritte."""

        text = _xml_safe(note).strip()
        self._ensure_dirs()
        with self._exclusive_lock():
            wb = self._load_edit_workbook()
            try:
                docs_ws = wb[SHEET_DOCUMENTI]
                loc = self._locate_row(docs_ws, DOCUMENT_COLUMNS, "id_documento", document_id)
                if loc is None:
                    raise ArchiveError(f"Documento non trovato: {document_id}")
                row_idx, current = loc
                assert isinstance(current, DocumentRecord)
                timestamp = now_iso()
                if current.note_manoscritte == text:
                    return current
                docs_index = _header_index(docs_ws)
                docs_ws.cell(
                    row=row_idx,
                    column=docs_index["Note manoscritte"],
                    value=_cell_value(text),
                )
                docs_ws.cell(
                    row=row_idx,
                    column=docs_index["Ultima modifica"],
                    value=_cell_value(timestamp),
                )
                corr_ws = wb[SHEET_CORREZIONI]
                used_corr_ids = {
                    _text(r.get("id_correzione"))
                    for r in _iter_rows_as_dicts(corr_ws, CORRECTION_COLUMNS)
                }
                corr = CorrectionRecord(
                    id_correzione=_new_id("COR", used_corr_ids),
                    data_ora=timestamp,
                    id_documento=document_id,
                    id_risultato="",
                    campo=FIELD_LABELS["note_manoscritte"],
                    valore_precedente=current.note_manoscritte,
                    valore_nuovo=text,
                    nota="",
                )
                _append_dict(corr_ws, CORRECTION_COLUMNS, asdict(corr))
                _refresh_sheet_layout(corr_ws, CORRECTION_COLUMNS)
                _upsert_settings(wb[SHEET_IMPOSTAZIONI], {"ultima_modifica": timestamp})
                self._save_with_backup(wb, "nota")
                return replace(
                    current, note_manoscritte=text, data_ultima_modifica=timestamp
                )
            finally:
                wb.close()

    @staticmethod
    def _locate_row(
        ws: Worksheet,
        columns: list[Column],
        key: str,
        value: str,
    ) -> tuple[int, DocumentRecord | ResultRecord] | None:
        index = _header_index(ws)
        header = next(h for k, h, _ in columns if k == key)
        id_col = index[header]
        for row_idx in range(2, ws.max_row + 1):
            if _text(ws.cell(row=row_idx, column=id_col).value) != value:
                continue
            values: dict[str, Any] = {}
            for col_idx, (field_key, field_header, _) in enumerate(columns, start=1):
                values[field_key] = ws.cell(row=row_idx, column=col_index_for(ws, field_header)).value
            if key == "id_documento":
                return row_idx, _doc_from_row(values)
            return row_idx, _result_from_row(values)
        return None

    # ----- diagnostica -----
    def validate_integrity(self) -> IntegrityReport:
        with self._exclusive_lock():
            return _validate_integrity_at(self.path)


def col_index_for(ws: Worksheet, header: str) -> int:
    """Indice 1-based dell'intestazione; usato nel salvataggio delle correzioni."""

    idx = _header_index(ws).get(header)
    if idx is None:
        raise ArchiveCorruptedError(f"Colonna mancante nell'archivio: {header}")
    return idx


# ---------------------------------------------------------------------------
# Funzioni di comodo
# ---------------------------------------------------------------------------
def create_archive(folder: str | os.PathLike[str]) -> ArchiveStore:
    return ArchiveStore.create_archive(folder)


def open_archive(path: str | os.PathLike[str]) -> ArchiveStore:
    return ArchiveStore.open_archive(path)


def validate_archive(path: str | os.PathLike[str]) -> IntegrityReport:
    return _validate_integrity_at(Path(path).expanduser().resolve())
