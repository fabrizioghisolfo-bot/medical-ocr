"""Modelli dati condivisi tra OCR, archivio Excel e interfaccia."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# OCR / estrazione
# ---------------------------------------------------------------------------
@dataclass
class WordToken:
    """Parola OCR o parola del livello testo di un PDF, con riquadro assoluto."""

    text: str
    left: float
    top: float
    right: float
    bottom: float
    conf: Optional[float] = None  # 0..1; None per testo nativo
    block: int = 0
    par: int = 0
    line: int = 0

    @property
    def width(self) -> float:
        return max(0.0, self.right - self.left)

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)

    @property
    def cx(self) -> float:
        return (self.left + self.right) / 2.0

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2.0


@dataclass
class TextLine:
    """Riga visiva ottenuta raggruppando parole per coordinata verticale."""

    words: list[WordToken] = field(default_factory=list)

    @property
    def cy(self) -> float:
        if not self.words:
            return 0.0
        return sum(w.cy for w in self.words) / len(self.words)

    @property
    def top(self) -> float:
        return min((w.top for w in self.words), default=0.0)

    @property
    def bottom(self) -> float:
        return max((w.bottom for w in self.words), default=0.0)

    @property
    def left(self) -> float:
        return min((w.left for w in self.words), default=0.0)

    @property
    def right(self) -> float:
        return max((w.right for w in self.words), default=0.0)

    @property
    def text(self) -> str:
        return " ".join(w.text.strip() for w in self.words if w.text.strip()).strip()

    def confidence(self) -> Optional[float]:
        vals = [w.conf for w in self.words if w.conf is not None and w.text.strip()]
        if not vals:
            return None
        return sum(vals) / len(vals)


@dataclass
class ExtractedResult:
    esame: str
    valore: str
    unita: str = ""
    intervallo: str = ""
    data: str = ""
    pagina: int = 1
    confidenza: Optional[float] = None
    riga_ocr: str = ""
    origine: str = ""


@dataclass
class ExtractedPage:
    numero: int
    testo: str
    origine: str
    confidenza: Optional[float] = None


@dataclass
class DocumentExtraction:
    pagine: list[ExtractedPage] = field(default_factory=list)
    risultati: list[ExtractedResult] = field(default_factory=list)
    data_documento: str = ""
    numero_pagine: int = 0
    motore: str = ""
    lingua: str = ""
    dpi: int = 300

    @property
    def testo_completo(self) -> str:
        return "\n\n".join(p.testo for p in self.pagine if p.testo)


# ---------------------------------------------------------------------------
# Archivio
# ---------------------------------------------------------------------------
@dataclass
class DocumentRecord:
    id_documento: str
    nome_file: str
    hash_sha256: str
    data_importazione: str
    data_documento: str
    numero_pagine: int
    dimensione_byte: int
    percorso_pdf_archivio: str
    percorso_pdf_originale: str
    motore_ocr: str
    lingua_ocr: str
    dpi_ocr: int
    note_manoscritte: str = ""
    data_ultima_modifica: str = ""


@dataclass
class ResultRecord:
    id_risultato: str
    id_documento: str
    esame: str
    valore: str
    unita: str
    intervallo: str
    data: str
    documento: str
    pagina: int
    stato_verifica: str
    confidenza_ocr: Optional[float]
    esame_ocr: str = ""
    valore_ocr: str = ""
    unita_ocr: str = ""
    intervallo_ocr: str = ""
    data_ocr: str = ""
    riga_ocr: str = ""
    corretto_manualmente: str = "NO"
    note: str = ""
    data_importazione: str = ""
    data_ultima_modifica: str = ""
    origine: str = ""


@dataclass
class OcrTextRecord:
    id_documento: str
    pagina: int
    segmento: int
    origine: str
    confidenza: Optional[float]
    testo: str


@dataclass
class CorrectionRecord:
    id_correzione: str
    data_ora: str
    id_documento: str
    id_risultato: str
    campo: str
    valore_precedente: str
    valore_nuovo: str
    nota: str = ""


@dataclass
class ArchiveSnapshot:
    impostazioni: dict[str, str] = field(default_factory=dict)
    documenti: list[DocumentRecord] = field(default_factory=list)
    risultati: list[ResultRecord] = field(default_factory=list)
    testo_ocr: list[OcrTextRecord] = field(default_factory=list)
    correzioni: list[CorrectionRecord] = field(default_factory=list)

    def documenti_per_id(self) -> dict[str, DocumentRecord]:
        return {d.id_documento: d for d in self.documenti}

    def risultati_per_documento(self, doc_id: str) -> list[ResultRecord]:
        return [r for r in self.risultati if r.id_documento == doc_id]

    def testo_per_documento(self, doc_id: str) -> list[OcrTextRecord]:
        return [t for t in self.testo_ocr if t.id_documento == doc_id]

    def testo_pagina(self, doc_id: str, pagina: int) -> str:
        rows = [t for t in self.testo_ocr if t.id_documento == doc_id and t.pagina == pagina]
        rows.sort(key=lambda r: r.segmento)
        return "".join(r.testo for r in rows)


@dataclass
class AddOutcome:
    esito: str  # "importato" | "duplicato"
    id_documento: str
    nome_file: str
    numero_risultati: int = 0
    messaggio: str = ""


@dataclass
class BackupInfo:
    path: Path
    created_at: str
    size_bytes: int
    reason: str


@dataclass
class IntegrityReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    def as_text(self) -> str:
        lines: list[str] = []
        lines.append("ESITO: " + ("ARCHIVIO INTEGRO" if self.ok else "PROBLEMI RILEVATI"))
        if self.counts:
            lines.append(
                "Conteggi: "
                + ", ".join(f"{k}={v}" for k, v in self.counts.items())
            )
        if self.errors:
            lines.append("")
            lines.append(f"Errori ({len(self.errors)}):")
            lines.extend(f"  - {e}" for e in self.errors)
        if self.warnings:
            lines.append("")
            lines.append(f"Avvisi ({len(self.warnings)}):")
            lines.extend(f"  - {w}" for w in self.warnings)
        if not self.errors and not self.warnings:
            lines.append("Nessun errore o avviso rilevato.")
        return "\n".join(lines)

