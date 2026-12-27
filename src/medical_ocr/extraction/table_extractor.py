"""Ricostruzione di righe e colonne e conversione in risultati strutturati.

Il modulo non corregge mai un valore in base alla sua plausibilità clinica:
si limita a riordinare le parole in celle, associare le colonne tramite le
intestazioni (o la disposizione spaziale) e separare unità/intervallo quando
sono stati OCR-izzati nella stessa cella del valore.
"""

from __future__ import annotations

import bisect
import re
import statistics
import unicodedata
from dataclasses import dataclass

from ..models import ExtractedResult, TextLine, WordToken


@dataclass
class TableRow:
    """Riga di tabella già suddivisa in celle (griglia o tabella nativa PDF)."""

    cells: list[str]
    confidenza: float | None = None
    raw_text: str = ""


# ---------------------------------------------------------------------------
# Normalizzazione e vocabolari delle intestazioni
# ---------------------------------------------------------------------------
def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text or "")
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    normalized = normalized.casefold().replace("µ", "u").replace("μ", "u")
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _fold(text))


_EXAM_TOKENS = {
    "esame",
    "esami",
    "parametro",
    "parametri",
    "determinazione",
    "determinazioni",
    "analisi",
    "analita",
    "analiti",
    "test",
    "descrizione",
    "nome",
    "voce",
    "biomarcatore",
    "biomarcatori",
}
_VALUE_TOKENS = {"risultato", "risultati", "valore", "valori", "result", "results", "ris"}
_UNIT_TOKENS = {"unita", "unit", "um", "misura"}
_RANGE_TOKENS = {
    "intervallo",
    "intervalli",
    "riferimento",
    "riferimenti",
    "range",
    "limiti",
    "normalita",
    "rif",
}
_RANGE_PHRASES = {
    "valori di riferimento",
    "valore di riferimento",
    "valori di riferimento",
    "intervallo di riferimento",
    "intervalli di riferimento",
    "valori normali",
    "valori di normalita",
    "range di riferimento",
    "limiti di riferimento",
    "unita di misura",
}
_WORD_HEADER_PHRASES: list[tuple[tuple[str, ...], str]] = [
    (("valori", "di", "riferimento"), "intervallo"),
    (("valore", "di", "riferimento"), "intervallo"),
    (("intervallo", "di", "riferimento"), "intervallo"),
    (("intervalli", "di", "riferimento"), "intervallo"),
    (("range", "di", "riferimento"), "intervallo"),
    (("limiti", "di", "riferimento"), "intervallo"),
    (("valori", "di", "normalita"), "intervallo"),
    (("valori", "normali"), "intervallo"),
    (("unita", "di", "misura"), "unita"),
]

_SKIP_EXAM_NAMES = {
    "note",
    "nota",
    "metodo",
    "metodica",
    "metodo di analisi",
    "materiale",
    "commento",
    "commenti",
    "osservazioni",
    "data",
    "data prelievo",
    "data referto",
    "paziente",
    "referto",
    "esame",
    "esami",
    "parametro",
    "parametri",
    "risultato",
    "risultati",
    "valore",
    "valori",
    "unita",
    "unita di misura",
    "intervallo",
    "intervallo di riferimento",
    "riferimento",
    "valori di riferimento",
}
_HEADER_WORD_SET = _EXAM_TOKENS | _VALUE_TOKENS | _UNIT_TOKENS | _RANGE_TOKENS

_VALUE_NUMERIC_RE = re.compile(r"^[<>≤≥]?\s*[-+]?\d+(?:[.,]\d+)?(?:[*†‡])?$")
_DATE_LIKE_RE = re.compile(r"^\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}$")


def _clean(text: object) -> str:
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).replace("\u00a0", " ")).strip()


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    return float(statistics.median(values))


def _word_height(words: list[WordToken]) -> float:
    heights = [w.height for w in words if w.height > 0]
    return _median(heights) if heights else 18.0


def _line_height(lines: list[TextLine]) -> float:
    heights = [w.height for line in lines for w in line.words if w.height > 0]
    return _median(heights) if heights else 18.0


# ---------------------------------------------------------------------------
# Classificazione intestazioni
# ---------------------------------------------------------------------------
def classify_header_cell(text: str) -> str | None:
    folded = _fold(text)
    if not folded:
        return None
    padded = f" {folded} "
    for phrase in _RANGE_PHRASES:
        if f" {phrase} " in padded:
            return "intervallo"
    tokens = set(folded.split())
    if tokens & _RANGE_TOKENS:
        return "intervallo"
    if tokens & _UNIT_TOKENS or _compact(text) in {"um", "unita", "unita"}:
        return "unita"
    if tokens & _VALUE_TOKENS:
        return "valore"
    if tokens & _EXAM_TOKENS:
        return "esame"
    return None


def _classify_header_cells(cells: list[str]) -> dict[str, tuple[int, ...]] | None:
    """Mappa ruolo -> indici di colonna se la riga è un'intestazione di tabella."""

    roles: dict[int, str] = {}
    folded = [_fold(c) for c in cells]
    for idx, cell in enumerate(cells):
        role = classify_header_cell(cell)
        if role:
            roles[idx] = role

    # Intestazioni andate a capo in due colonne/celle: "Valori" | "riferimento".
    for idx in range(len(folded) - 1):
        left, right = folded[idx], folded[idx + 1]
        if left in {"valori", "valore", "intervallo", "intervalli", "range", "limiti", "valori di"} and (
            right == "riferimento"
            or right.startswith("riferimento")
            or right == "di riferimento"
        ):
            roles[idx] = "intervallo"
            roles[idx + 1] = "intervallo"
    for idx in range(len(folded) - 1):
        if folded[idx] in {"unita", "unita di"} and folded[idx + 1].startswith("misura"):
            roles[idx] = "unita"
            roles[idx + 1] = "unita"

    if len(roles) < 2 or not ({"esame", "valore"} & set(roles.values())):
        return None
    result: dict[str, tuple[int, ...]] = {}
    for col_idx, role in sorted(roles.items()):
        result.setdefault(role, ())
        result[role] = result[role] + (col_idx,)
    return result


@dataclass(frozen=True)
class WordHeaderLayout:
    anchors: tuple[tuple[float, str], ...]  # ordinate per x
    roles: tuple[str, ...]
    boundaries: tuple[float, ...]

    @property
    def columns(self) -> int:
        return len(self.roles)


def _single_word_role(token: str, raw_word: str) -> str | None:
    if token in _RANGE_TOKENS:
        return "intervallo"
    if token in _UNIT_TOKENS or _compact(raw_word) in {"um"}:
        return "unita"
    if token in _VALUE_TOKENS:
        return "valore"
    if token in _EXAM_TOKENS:
        return "esame"
    return None


def _header_layout_from_words(words: list[WordToken]) -> WordHeaderLayout | None:
    entries: list[tuple[str, int]] = []
    for wi, word in enumerate(words):
        for token in _fold(word.text).split():
            entries.append((token, wi))
    if not entries:
        return None

    consumed: set[int] = set()
    anchors: dict[str, float] = {}
    ordered_phrases = sorted(_WORD_HEADER_PHRASES, key=lambda item: -len(item[0]))
    for phrase, role in ordered_phrases:
        i = 0
        plen = len(phrase)
        while i <= len(entries) - plen:
            if tuple(entries[i + j][0] for j in range(plen)) == phrase:
                for j in range(plen):
                    consumed.add(entries[i + j][1])
                x = words[entries[i][1]].left
                anchors[role] = min(anchors.get(role, x), x)
                i += plen
            else:
                i += 1

    for pos, (token, wi) in enumerate(entries):
        if wi in consumed:
            continue
        # "Valori di" a fine riga: il seguito "riferimento" è su un'altra riga.
        next_token = entries[pos + 1][0] if pos + 1 < len(entries) else ""
        if token in {"valori", "valore", "intervallo", "intervalli"} and next_token == "di":
            continue
        role = _single_word_role(token, words[wi].text)
        if role:
            anchors[role] = min(anchors.get(role, words[wi].left), words[wi].left)

    if len(anchors) < 2 or not ({"esame", "valore"} & set(anchors)):
        return None
    ordered = sorted((x, role) for role, x in anchors.items())
    # Elimina ancore quasi coincidenti (es. intestazioni OCR spezzate).
    filtered: list[tuple[float, str]] = []
    for x, role in ordered:
        if filtered and abs(x - filtered[-1][0]) < 4.0:
            continue
        filtered.append((x, role))
    if len(filtered) < 2:
        return None
    xs = [x for x, _ in filtered]
    boundaries = tuple((xs[i] + xs[i + 1]) / 2.0 for i in range(len(xs) - 1))
    return WordHeaderLayout(
        anchors=tuple(filtered),
        roles=tuple(role for _, role in filtered),
        boundaries=boundaries,
    )


# ---------------------------------------------------------------------------
# Parole -> righe -> celle
# ---------------------------------------------------------------------------
def group_words_into_lines(words: list[WordToken]) -> list[TextLine]:
    """Raggruppa le parole in righe visive usando la coordinata y del centro."""

    candidates = [w for w in words if w.text and w.text.strip() and w.width >= 0 and w.height > 0]
    if not candidates:
        return []
    median_h = _word_height(candidates)
    tolerance = max(3.0, median_h * 0.6)
    ordered = sorted(candidates, key=lambda w: (w.cy, w.left))
    raw_lines: list[list[WordToken]] = []
    centers: list[float] = []
    for word in ordered:
        best_idx = -1
        best_delta = tolerance + 1.0
        for idx in range(max(0, len(raw_lines) - 6), len(raw_lines)):
            delta = abs(word.cy - centers[idx])
            if delta <= tolerance and delta < best_delta:
                best_idx = idx
                best_delta = delta
        if best_idx < 0:
            raw_lines.append([word])
            centers.append(word.cy)
        else:
            raw_lines[best_idx].append(word)
            centers[best_idx] = sum(w.cy for w in raw_lines[best_idx]) / len(raw_lines[best_idx])
    lines: list[TextLine] = []
    for group in raw_lines:
        # Dentro una riga l'ordine di lettura è da sinistra a destra: ordinare
        # per "top" invertirebbe parole con piccoli scarti verticali (es. "-"
        # o "10^6/µL" con apice).
        group.sort(key=lambda w: (w.left, w.top))
        lines.append(TextLine(words=group))
    lines.sort(key=lambda line: (line.cy, line.left))
    return lines


def _cells_from_boundaries(words: list[WordToken], boundaries: tuple[float, ...] | list[float]) -> list[str]:
    bins: list[list[WordToken]] = [[] for _ in range(len(boundaries) + 1)]
    for word in words:
        idx = bisect.bisect_right(boundaries, word.cx)
        bins[idx].append(word)
    cells: list[str] = []
    for bucket in bins:
        if not bucket:
            cells.append("")
            continue
        sub_lines = group_words_into_lines(bucket)
        cells.append(_clean(" ".join(line.text for line in sub_lines)))
    return cells


def _cells_from_layout(line: TextLine, layout: WordHeaderLayout) -> list[str]:
    return _cells_from_boundaries(line.words, layout.boundaries)


def _split_words_by_gaps(words: list[WordToken], threshold: float) -> list[list[WordToken]]:
    ordered = sorted(words, key=lambda w: w.left)
    segments: list[list[WordToken]] = []
    for word in ordered:
        if not segments or word.left - segments[-1][-1].right > threshold:
            segments.append([word])
        else:
            segments[-1].append(word)
    return segments


def infer_headerless_columns(lines: list[TextLine]) -> tuple[float, ...] | None:
    """Inferisce le colonne di una tabella senza intestazione dai vuoti tra parole."""

    if not lines:
        return None
    median_h = _line_height(lines)
    gap_threshold = max(10.0, median_h * 0.9)
    starts_lists: list[list[float]] = []
    counts: list[int] = []
    for line in lines:
        segments = _split_words_by_gaps(line.words, gap_threshold)
        if len(segments) >= 2:
            starts_lists.append([segment[0].left for segment in segments])
            counts.append(len(segments))
    if not starts_lists:
        return None
    mode = max(set(counts), key=lambda count: (counts.count(count), count))
    if not (2 <= mode <= 8):
        return None
    matching = [starts for starts in starts_lists if len(starts) == mode]
    anchors = [_median([starts[i] for starts in matching]) for i in range(mode)]
    tolerance = max(6.0, median_h * 0.6)
    merged: list[float] = []
    for x in anchors:
        if merged and abs(x - merged[-1]) <= tolerance:
            merged[-1] = (merged[-1] + x) / 2.0
        else:
            merged.append(x)
    if len(merged) < 2:
        return None
    return tuple(merged)


def _boundaries_from_anchors(anchors: list[float] | tuple[float, ...]) -> tuple[float, ...]:
    return tuple((anchors[i] + anchors[i + 1]) / 2.0 for i in range(len(anchors) - 1))


# ---------------------------------------------------------------------------
# Valori, unità e intervalli
# ---------------------------------------------------------------------------
_VALUE_AND_REST_RE = re.compile(
    r"^(?P<valore>[<>≤≥]?\s*[-+]?\d+(?:[.,]\d+)?)\s+(?P<resto>.+)$"
)
_RANGE_AT_END_RE = re.compile(
    r"(?P<intervallo>(?:(?:[<>≤≥]\s*=?\s*)?\d+(?:[.,]\d+)?\s*[-–—]\s*"
    r"(?:[<>≤≥]\s*=?\s*)?\d+(?:[.,]\d+)?|(?:[<>≤≥]\s*=?\s*)\d+(?:[.,]\d+)?)"
    r"(?:\s*[A-Za-zµμ%]+(?:/[A-Za-zµμ]+)?)?)\s*$"
)
_UNIT_TOKEN = (
    r"(?:%|‰|(?:10\^?\d+\s*/\s*[µμu]?L)|(?:/[µμu]?L)|"
    r"(?:[kmµμunp]?(?:g|mol|U|IU|UI|Eq)|mOsm|mmHg|mm/h|fL|pL|mL|ml|dL|dl|L|l|mm|cm|kg|Hz|ms|min|h|s)"
    r"(?:\s*/\s*[A-Za-zµμ0-9^]+)?)"
)
_UNIT_FULL_RE = re.compile(rf"^{_UNIT_TOKEN}$", re.IGNORECASE)
_RANGE_TOKEN = (
    r"(?:(?:[<>≤≥]\s*=?\s*)?\d+(?:[.,]\d+)?\s*[-–—]\s*(?:[<>≤≥]\s*=?\s*)?\d+(?:[.,]\d+)?"
    r"|(?:[<>≤≥]\s*=?\s*)\d+(?:[.,]\d+)?"
    r"|(?:negativo|positivo|assente|presente|normale|non\s+reagente|reagente|tracce|trace))"
)
_RANGE_FULL_RE = re.compile(rf"^{_RANGE_TOKEN}$", re.IGNORECASE)
_RANGE_TOKEN_RE = re.compile(_RANGE_TOKEN, re.IGNORECASE)
_QUALITATIVE_VALUE_RE = re.compile(
    r"^(?:negativo|positivo|assente|presente|normale|anormale|reattivo|non\s+reagente|"
    r"tracce|trace|limpido|torbido|giallo|ambrato|rosso|rosato|incolore|emolizzato|"
    r"insufficiente|non\s+eseguito|vedi\s+note|\d+\+?)$",
    re.IGNORECASE,
)


def _canonical_interval_for_compare(value: str) -> str:
    value = value.casefold().replace("–", "-").replace("—", "-").replace("−", "-")
    return re.sub(r"\s+", "", value)


def _looks_like_range(value: str) -> bool:
    return bool(_RANGE_FULL_RE.fullmatch(_clean(value)))


def _looks_like_unit(value: str) -> bool:
    return bool(_UNIT_FULL_RE.fullmatch(_clean(value)))


def _valid_value(value: str) -> bool:
    value = _clean(value)
    if not value or len(value) > 120:
        return False
    if _DATE_LIKE_RE.fullmatch(value):
        return False
    if _VALUE_NUMERIC_RE.fullmatch(value):
        return True
    if _QUALITATIVE_VALUE_RE.fullmatch(value):
        return True
    # Valori qualitativi brevi non presenti nel vocabolario (es. "Non rilevabile").
    words = value.split()
    if len(value) <= 24 and len(words) <= 3 and any(ch.isalpha() for ch in value):
        if not any(len(word) > 18 for word in words):
            return True
    return False


def split_embedded_unit_range(
    valore: str, unita: str, intervallo: str
) -> tuple[str, str, str]:
    """Separa unità/intervallo rimasti dentro la cella del valore.

    Non modifica cifre, separatori decimali o intervalli: si limita a spostare
    porzioni di testo che sono chiaramente unità o intervalli.
    """

    valore = _clean(valore)
    unita = _clean(unita)
    intervallo = _clean(intervallo)
    match = _VALUE_AND_REST_RE.match(valore)
    if not match:
        return valore, unita, intervallo
    value_part = _clean(match.group("valore"))
    rest = _clean(match.group("resto"))
    if not unita:
        range_match = _RANGE_AT_END_RE.search(rest)
        if not intervallo:
            if range_match:
                possible_unit = _clean(rest[: range_match.start()])
                if not possible_unit or _looks_like_unit(possible_unit):
                    return value_part, possible_unit, _clean(range_match.group("intervallo"))
            if _looks_like_unit(rest):
                return value_part, rest, intervallo
        else:
            if _looks_like_unit(rest):
                return value_part, rest, intervallo
            # L'intervallo è già nella sua colonna, ma la cella del valore lo
            # ripete (ad es. OCR di celle unite): si recupera almeno l'unità.
            if range_match and _canonical_interval_for_compare(
                _clean(range_match.group("intervallo"))
            ) == _canonical_interval_for_compare(intervallo):
                possible_unit = _clean(rest[: range_match.start()])
                if possible_unit and _looks_like_unit(possible_unit):
                    return value_part, possible_unit, intervallo
    return valore, unita, intervallo


# ---------------------------------------------------------------------------
# Costruzione risultato
# ---------------------------------------------------------------------------
def _make_result(
    role_values: dict[str, str],
    *,
    confidenza: float | None,
    raw_text: str,
    pagina: int,
    data: str,
    origine: str,
) -> ExtractedResult | None:
    esame = _clean(role_values.get("esame", ""))
    valore = _clean(role_values.get("valore", ""))
    unita = _clean(role_values.get("unita", ""))
    intervallo = _clean(role_values.get("intervallo", ""))
    if not esame or not valore:
        return None
    folded_esame = _fold(esame)
    if folded_esame in _SKIP_EXAM_NAMES:
        return None
    # Un'intestazione non riconosciuta come tale non deve diventare un risultato.
    value_tokens = set(_fold(valore).split()) & _HEADER_WORD_SET
    exam_tokens = set(_fold(esame).split()) & {"esame", "parametro", "parametri", "analisi", "voce"}
    if value_tokens and exam_tokens and not _VALUE_NUMERIC_RE.fullmatch(valore):
        return None
    valore, unita, intervallo = split_embedded_unit_range(valore, unita, intervallo)
    if not _valid_value(valore):
        return None
    return ExtractedResult(
        esame=esame,
        valore=valore,
        unita=unita,
        intervallo=intervallo,
        data=data,
        pagina=pagina,
        confidenza=confidenza,
        riga_ocr=_clean(raw_text),
        origine=origine,
    )


# ---------------------------------------------------------------------------
# Tabelle con celle esplicite (griglia OCR, tabelle native PDF)
# ---------------------------------------------------------------------------
def rows_to_results(
    rows: list[TableRow],
    *,
    pagina: int,
    data: str = "",
    origine: str = "",
) -> list[ExtractedResult]:
    """Converte righe di cella in risultati, riconoscendo le intestazioni."""

    if not rows:
        return []
    headers: list[tuple[int, dict[str, tuple[int, ...]]]] = []
    for idx, row in enumerate(rows):
        layout = _classify_header_cells(row.cells)
        if layout:
            headers.append((idx, layout))

    results: list[ExtractedResult] = []
    if headers:
        for pos, (header_idx, layout) in enumerate(headers):
            end = headers[pos + 1][0] if pos + 1 < len(headers) else len(rows)
            for row in rows[header_idx + 1 : end]:
                if _classify_header_cells(row.cells):
                    continue
                role_values: dict[str, str] = {}
                for role, col_indices in layout.items():
                    pieces = [
                        _clean(row.cells[c])
                        for c in col_indices
                        if c < len(row.cells) and _clean(row.cells[c])
                    ]
                    if pieces:
                        role_values[role] = " ".join(pieces)
                result = _make_result(
                    role_values,
                    confidenza=row.confidenza,
                    raw_text=row.raw_text or " | ".join(row.cells),
                    pagina=pagina,
                    data=data,
                    origine=origine,
                )
                if result:
                    results.append(result)
        return results

    # Nessuna intestazione: si usa l'ordine tipico Esame | Risultato | Unità | Intervallo.
    max_cols = max(len(row.cells) for row in rows)
    if max_cols < 2:
        return []
    if max_cols == 2:
        roles = ["esame", "valore"]
    elif max_cols == 3:
        third = [_clean(row.cells[2]) for row in rows if len(row.cells) > 2 and _clean(row.cells[2])]
        mostly_range = third and sum(1 for v in third if _looks_like_range(v)) >= len(third) / 2
        mostly_unit = third and sum(1 for v in third if _looks_like_unit(v)) >= len(third) / 2
        roles = ["esame", "valore", "intervallo" if mostly_range and not mostly_unit else "unita"]
        if not mostly_range and not mostly_unit:
            roles = ["esame", "valore", "intervallo"]
    else:
        roles = ["esame", "valore", "unita", "intervallo"]
    for row in rows:
        role_values = {
            role: _clean(row.cells[idx]) for idx, role in enumerate(roles) if idx < len(row.cells)
        }
        result = _make_result(
            role_values,
            confidenza=row.confidenza,
            raw_text=row.raw_text or " | ".join(row.cells),
            pagina=pagina,
            data=data,
            origine=origine,
        )
        if result:
            results.append(result)
    return results


# ---------------------------------------------------------------------------
# Tabelle senza griglia, ricostruite dalle parole
# ---------------------------------------------------------------------------
def _role_values_for_layout(
    line: TextLine, layout: WordHeaderLayout, columns: int
) -> dict[str, str]:
    cells = _cells_from_boundaries(line.words, layout.boundaries)
    if len(cells) < columns:
        cells += [""] * (columns - len(cells))
    return {layout.roles[idx]: cells[idx] for idx in range(columns)}


def _default_roles(count: int, third_values: list[str]) -> list[str]:
    if count == 2:
        return ["esame", "valore"]
    if count == 3:
        mostly_range = third_values and sum(1 for v in third_values if _looks_like_range(v)) >= len(third_values) / 2
        mostly_unit = third_values and sum(1 for v in third_values if _looks_like_unit(v)) >= len(third_values) / 2
        if mostly_unit and not mostly_range:
            return ["esame", "valore", "unita"]
        return ["esame", "valore", "intervallo"]
    roles = ["esame", "valore", "unita", "intervallo"]
    return roles[:count]


def lines_to_results(
    lines: list[TextLine],
    *,
    pagina: int,
    data: str = "",
    origine: str = "",
) -> list[ExtractedResult]:
    """Ricostruisce risultati da righe visive (OCR o parole di un PDF digitale)."""

    clean_lines = [line for line in lines if line.text.strip()]
    if not clean_lines:
        return []
    header_entries: list[tuple[int, WordHeaderLayout]] = []
    for idx, line in enumerate(clean_lines):
        layout = _header_layout_from_words(line.words)
        if layout:
            header_entries.append((idx, layout))

    results: list[ExtractedResult] = []
    if header_entries:
        for pos, (header_idx, layout) in enumerate(header_entries):
            end = header_entries[pos + 1][0] if pos + 1 < len(header_entries) else len(clean_lines)
            for line in clean_lines[header_idx + 1 : end]:
                role_values = _role_values_for_layout(line, layout, layout.columns)
                result = _make_result(
                    role_values,
                    confidenza=line.confidence(),
                    raw_text=line.text,
                    pagina=pagina,
                    data=data,
                    origine=origine,
                )
                if result:
                    results.append(result)
        return results

    anchors = infer_headerless_columns(clean_lines)
    if not anchors:
        return []
    boundaries = _boundaries_from_anchors(anchors)
    sample_cells = [_cells_from_boundaries(line.words, boundaries) for line in clean_lines]
    third_values: list[str] = []
    if len(anchors) == 3:
        third_values = [
            _clean(cells[2]) for cells in sample_cells if len(cells) > 2 and _clean(cells[2])
        ]
    roles = _default_roles(len(anchors), third_values)
    for line, cells in zip(clean_lines, sample_cells):
        role_values = {
            role: _clean(cells[idx]) for idx, role in enumerate(roles) if idx < len(cells)
        }
        result = _make_result(
            role_values,
            confidenza=line.confidence(),
            raw_text=line.text,
            pagina=pagina,
            data=data,
            origine=origine,
        )
        if result:
            results.append(result)
    return results


# ---------------------------------------------------------------------------
# Fallback per referti testuali senza tabella riconoscibile
# ---------------------------------------------------------------------------
_FREE_LINE_RE = re.compile(
    r"^(?P<esame>[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\s'’/.,()\-]{1,60}?)\s+"
    r"(?P<valore>[<>≤≥]?\s*[-+]?\d+(?:[.,]\d+)?|"
    r"negativo|positivo|assente|presente|normale|reattivo|non\s+reagente|tracce|trace)\s+"
    r"(?P<resto>(?:(?:" + _UNIT_TOKEN + r")\s+)?(?:" + _RANGE_TOKEN + r")(?:\s+(?:" + _UNIT_TOKEN + r"))?|"
    r"(?:" + _UNIT_TOKEN + r")\s+(?:" + _RANGE_TOKEN + r")|"
    r"(?:" + _UNIT_TOKEN + r"))\s*$",
    re.IGNORECASE,
)


def _parse_free_line(line_text: str) -> tuple[str, str, str, str] | None:
    text = _clean(line_text)
    if not text or len(text) > 180:
        return None
    # Toglie numerazione di riga o elenchi puntati.
    text = re.sub(r"^\s*(?:\d{1,2}[.)]\s+|[-•*]\s+)", "", text)
    match = _FREE_LINE_RE.match(text)
    if not match:
        return None
    esame = _clean(match.group("esame")).strip(" .:-")
    valore = _clean(match.group("valore"))
    resto = _clean(match.group("resto"))
    if not esame or _fold(esame) in _SKIP_EXAM_NAMES:
        return None
    unita = ""
    intervallo = ""
    range_match = _RANGE_TOKEN_RE.search(resto)
    if not range_match:
        return None
    intervallo = _clean(range_match.group(0))
    leftover = _clean(resto[: range_match.start()] + " " + resto[range_match.end() :])
    if leftover:
        if _looks_like_unit(leftover):
            unita = leftover
        else:
            # Prova a togliere l'unità all'inizio o alla fine.
            parts = leftover.split()
            if parts and _looks_like_unit(parts[0]):
                unita = " ".join(parts[:1])
            elif parts and _looks_like_unit(parts[-1]):
                unita = parts[-1]
            else:
                return None
    return esame, valore, unita, intervallo


def free_text_results(
    lines: list[str],
    *,
    pagina: int,
    data: str = "",
    origine: str = "",
) -> list[ExtractedResult]:
    results: list[ExtractedResult] = []
    for line in lines:
        parsed = _parse_free_line(line)
        if not parsed:
            continue
        esame, valore, unita, intervallo = parsed
        results.append(
            ExtractedResult(
                esame=esame,
                valore=valore,
                unita=unita,
                intervallo=intervallo,
                data=data,
                pagina=pagina,
                confidenza=None,
                riga_ocr=_clean(line),
                origine=origine,
            )
        )
    return results
