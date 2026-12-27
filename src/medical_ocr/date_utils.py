"""Riconoscimento e normalizzazione prudente delle date dei referti.

Le date vengono convertite in ISO (AAAA-MM-GG) solo quando sono leggibili con
certezza. In caso contrario il campo resta vuoto: non viene mai inventata una
data.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

_MONTHS_IT = {
    "gennaio": 1,
    "febbraio": 2,
    "marzo": 3,
    "aprile": 4,
    "maggio": 5,
    "giugno": 6,
    "luglio": 7,
    "agosto": 8,
    "settembre": 9,
    "ottobre": 10,
    "novembre": 11,
    "dicembre": 12,
    "gen": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "mag": 5,
    "giu": 6,
    "lug": 7,
    "ago": 8,
    "set": 9,
    "ott": 10,
    "nov": 11,
    "dic": 12,
}

_NUM_DATE_DMY = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?!\d)")
_NUM_DATE_YMD = re.compile(r"(?<!\d)(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})(?!\d)")
_TEXT_DATE = re.compile(
    r"(?<!\d)(\d{1,2})\s+([A-Za-zÀ-ÿ]{3,9})\.?\s+(\d{4})(?!\d)", re.IGNORECASE
)

_EXAM_LABEL = re.compile(
    r"(?:data\s+(?:del\s+)?(?:prelievo|esame|analisi|accettazione|emissione)|"
    r"prelevato\s+il|prelievo\s+del|esame\s+del)\s*[:\-]?\s*",
    re.IGNORECASE,
)
_REPORT_LABEL = re.compile(
    r"(?:data\s+(?:del\s+)?(?:referto|refertazione|richiesta|decorso|stampa)|"
    r"referto\s+del|richiesta\s+del)\s*[:\-]?\s*",
    re.IGNORECASE,
)
_BIRTH_LABEL_AT_END = re.compile(
    r"(?:data\s+di\s+nascita|data\s+nascita|nato\s+il|nata\s+il)\s*[:\-]?\s*$",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace("\u00a0", " ")


def _make_iso(year: int, month: int, day: int) -> str | None:
    if not (1900 <= year <= 2100):
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def normalize_date_input(value: str) -> str:
    """Converte l'input utente in ISO; stringa vuota se campo vuoto.

    Solleva ValueError se il formato non è riconoscibile. Non effettua alcuna
    correzione "plausibilistica" di date cliniche.
    """

    raw = _normalize_text(value).strip()
    if not raw:
        return ""
    m = re.fullmatch(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})", raw)
    if m:
        iso = _make_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if iso:
            return iso
        raise ValueError("Data non valida.")
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", raw)
    if m:
        iso = _make_iso(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if iso:
            return iso
        raise ValueError("Data non valida.")
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-zÀ-ÿ]{3,9})\.?\s+(\d{4})", raw, re.IGNORECASE)
    if m:
        month = _MONTHS_IT.get(m.group(2).lower())
        if month:
            iso = _make_iso(int(m.group(3)), month, int(m.group(1)))
            if iso:
                return iso
    raise ValueError("Data non valida. Usa AAAA-MM-GG oppure GG/MM/AAAA.")


def _iter_dates(text: str) -> list[tuple[int, str]]:
    """Restituisce (posizione, data ISO) per tutte le date numeriche/testuali."""

    found: list[tuple[int, str]] = []
    for regex in (_NUM_DATE_YMD, _NUM_DATE_DMY):
        for m in regex.finditer(text):
            if regex is _NUM_DATE_YMD:
                iso = _make_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            else:
                iso = _make_iso(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            if iso:
                found.append((m.start(), iso))
    for m in _TEXT_DATE.finditer(text):
        month = _MONTHS_IT.get(m.group(2).lower())
        if month:
            iso = _make_iso(int(m.group(3)), month, int(m.group(1)))
            if iso:
                found.append((m.start(), iso))
    found.sort(key=lambda item: item[0])
    return found


def _date_near_label(text: str, label_regex: re.Pattern[str], window: int = 45) -> str:
    for m in label_regex.finditer(text):
        segment = text[m.end() : m.end() + window]
        dates = _iter_dates(segment)
        if dates:
            # La data deve essere ragionevolmente vicina all'etichetta.
            if dates[0][0] <= 25:
                return dates[0][1]
    return ""


def _first_generic_date(text: str) -> str:
    for pos, iso in _iter_dates(text):
        # Esclude solo la data che segue immediatamente un'etichetta di nascita.
        # In una riga con più colonne (nascita | prelievo) la seconda data resta
        # utilizzabile.
        prefix = text[max(0, pos - 35) : pos]
        if _BIRTH_LABEL_AT_END.search(prefix):
            continue
        return iso
    return ""


def find_document_date(text: str) -> str:
    """Estrae la data del documento con priorità a prelievo/esame.

    Ordine: data prelievo/esame/analisi, data referto/richiesta, prima data
    generica non di nascita. Se non c'è nulla di leggibile restituisce "".
    """

    clean = _normalize_text(text)
    if not clean.strip():
        return ""
    for label in (_EXAM_LABEL, _REPORT_LABEL):
        value = _date_near_label(clean, label)
        if value:
            return value
    return _first_generic_date(clean)
