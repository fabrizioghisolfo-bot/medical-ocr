"""Costanti condivise dall'intera applicazione."""

from __future__ import annotations

APP_NAME = "Medical OCR"
APP_VERSION = "1.0.0"
APP_ID = "MedicalOCR"
SCHEMA_VERSION = "1.0"
ARCHIVE_FILENAME = "MedicalOCR_Archivio.xlsx"

PDF_DIR_NAME = "PDF"
BACKUP_DIR_NAME = "backup"

DEFAULT_OCR_LANG = "ita+eng"
DEFAULT_OCR_DPI = 300

SHEET_RISULTATI = "RISULTATI"
SHEET_DOCUMENTI = "DOCUMENTI"
SHEET_TESTO_OCR = "TESTO_OCR"
SHEET_CORREZIONI = "CORREZIONI"
SHEET_IMPOSTAZIONI = "IMPOSTAZIONI"
REQUIRED_SHEETS = (
    SHEET_RISULTATI,
    SHEET_DOCUMENTI,
    SHEET_TESTO_OCR,
    SHEET_CORREZIONI,
    SHEET_IMPOSTAZIONI,
)

STATO_DA_VERIFICARE = "Da verificare"
STATO_DA_CONTROLLARE = "Da controllare"
STATO_VERIFICATO = "Verificato"
VALID_STATI = (STATO_DA_VERIFICARE, STATO_DA_CONTROLLARE, STATO_VERIFICATO)
VERIFICA_THRESHOLD = 0.65

ORIGINE_OCR = "OCR Tesseract"
ORIGINE_PDF = "Testo incorporato PDF"
ORIGINE_RISULTATO_OCR = "OCR"
ORIGINE_RISULTATO_PDF = "Testo PDF"
ORIGINE_MANUALE = "Manuale"

# Campi modificabili dall'utente nella schermata di verifica.
EDITABLE_RESULT_FIELDS = ("esame", "valore", "unita", "intervallo", "data", "note")
CONTENT_RESULT_FIELDS = ("esame", "valore", "unita", "intervallo", "data", "note")
FIELD_LABELS = {
    "esame": "Esame",
    "valore": "Valore",
    "unita": "Unità",
    "intervallo": "Intervallo di riferimento",
    "data": "Data",
    "stato_verifica": "Stato verifica",
    "note": "Note",
    "note_manoscritte": "Note manoscritte",
}

# Campi che, se modificati, marcano il risultato come corretto manualmente.
CORRECTION_FIELDS = ("esame", "valore", "unita", "intervallo", "data", "note")

