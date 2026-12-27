#!/usr/bin/env python3
"""Confronta l'estrazione di un PDF con un ground truth CSV/JSON.

Il benchmark è pensato per i PDF sanitari reali che verranno forniti
successivamente. Non modifica alcun archivio Excel e non invia dati da nessuna
parte: usa esattamente la pipeline OCR locale dell'app.

Formato ground truth CSV (separatore rilevato automaticamente, intestazione
obbligatoria):

    pagina;esame;valore;unita;intervallo;data
    1;Emoglobina;14,2;g/dL;13,0 - 17,0;2026-03-15

Formato JSON: lista di oggetti con le stesse chiavi (oppure un oggetto con
chiave "righe" / "risultati" / "rows").

Uso:
    python scripts/benchmark_pdf.py --pdf referto.pdf --ground-truth gt.csv \
        --json report.json --expected-date 2026-03-15
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from medical_ocr.date_utils import normalize_date_input  # noqa: E402
from medical_ocr.extraction.pdf_extractor import MedicalOcrPipeline  # noqa: E402
from medical_ocr.models import ExtractedResult  # noqa: E402


# ---------------------------------------------------------------------------
# Normalizzazione per il confronto
# ---------------------------------------------------------------------------
def _fold(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).casefold()
    value = value.replace("µ", "u").replace("μ", "u").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", value).strip()


def canon_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_accents.casefold().replace("\u00a0", " ")).strip()


def canon_unit(value: str) -> str:
    return re.sub(r"\s+", "", _fold(value))


def canon_range(value: str) -> str:
    result = _fold(value).replace("–", "-").replace("—", "-").replace("−", "-")
    result = result.replace("≤", "<=").replace("≥", ">=")
    return re.sub(r"\s+", "", result)


def canon_value(value: str) -> str:
    return _fold(value)


_HEADER_ALIASES = {
    "pagina": "pagina",
    "page": "pagina",
    "esame": "esame",
    "parametro": "esame",
    "analisi": "esame",
    "test": "esame",
    "nome": "esame",
    "valore": "valore",
    "risultato": "valore",
    "result": "valore",
    "value": "valore",
    "unita": "unita",
    "unità": "unita",
    "um": "unita",
    "unit": "unita",
    "intervallo": "intervallo",
    "intervallo_riferimento": "intervallo",
    "riferimento": "intervallo",
    "range": "intervallo",
    "ref": "intervallo",
    "data": "data",
    "date": "data",
}


def _normalize_key(key: str) -> str:
    return re.sub(r"[\s_\-]+", "_", _fold(key)).strip("_")


def _canonical_row(raw: dict[str, Any]) -> dict[str, Any]:
    mapped: dict[str, Any] = {}
    for key, value in raw.items():
        target = _HEADER_ALIASES.get(_normalize_key(str(key)))
        if target and target not in mapped:
            mapped[target] = value
    esame = str(mapped.get("esame", "") or "").strip()
    valore = str(mapped.get("valore", "") or "").strip()
    if not esame or not valore:
        raise ValueError(f"Riga di ground truth senza esame o valore: {raw!r}")
    try:
        pagina = int(str(mapped.get("pagina", 1) or 1))
    except ValueError as exc:
        raise ValueError(f"Pagina non valida nel ground truth: {raw!r}") from exc
    if pagina < 1:
        raise ValueError(f"Pagina non valida nel ground truth: {pagina}")
    raw_date = str(mapped.get("data", "") or "").strip()
    date_iso = ""
    if raw_date:
        try:
            date_iso = normalize_date_input(raw_date)
        except ValueError as exc:
            raise ValueError(f"Data non valida nel ground truth: {raw_date!r}") from exc
    return {
        "pagina": pagina,
        "esame": esame,
        "valore": valore,
        "unita": str(mapped.get("unita", "") or "").strip(),
        "intervallo": str(mapped.get("intervallo", "") or "").strip(),
        "data": date_iso,
    }


def load_ground_truth(path: str | Path) -> list[dict[str, Any]]:
    ground_truth = Path(path).expanduser()
    if not ground_truth.is_file():
        raise FileNotFoundError(f"Ground truth non trovato: {ground_truth}")
    suffix = ground_truth.suffix.lower()
    if suffix == ".json":
        data = json.loads(ground_truth.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            for key in ("righe", "risultati", "rows", "results"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                raise ValueError(
                    "JSON ground truth non riconosciuto: serve una lista di righe "
                    "oppure un oggetto con chiave 'righe'/'risultati'/'rows'."
                )
        if not isinstance(data, list):
            raise ValueError("Il ground truth JSON deve contenere una lista di righe.")
        return [_canonical_row(row) for row in data if isinstance(row, dict)]
    if suffix not in (".csv", ".tsv", ".txt"):
        raise ValueError("Formato ground truth non supportato: usa .csv, .tsv o .json.")

    text = ground_truth.read_text(encoding="utf-8-sig")
    sample = "\n".join(text.splitlines()[:20])
    delimiter = "\t" if suffix == ".tsv" else ";"
    if suffix != ".tsv":
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        raise ValueError("Il file di ground truth è vuoto o privo di intestazione.")
    rows = []
    for raw in reader:
        if not any(str(v or "").strip() for v in raw.values()):
            continue
        rows.append(_canonical_row(raw))
    return rows


# ---------------------------------------------------------------------------
# Confronto
# ---------------------------------------------------------------------------
def _field_result(correct: int, total: int) -> dict[str, Any]:
    return {
        "correct": correct,
        "total": total,
        "accuracy": (correct / total) if total else None,
    }


def score_results(
    expected: list[dict[str, Any]],
    actual: Sequence[ExtractedResult],
    *,
    actual_document_date: str = "",
    expected_document_date: str = "",
) -> dict[str, Any]:
    """Confronta righe attese e risultati estratti; restituisce metriche e dettagli."""

    unmatched_actual = set(range(len(actual)))
    matched_details: list[dict[str, Any]] = []
    counts = {"esame": 0, "valore": 0, "unita": 0, "intervallo": 0, "data": 0}
    date_defined = 0
    tp = 0
    page_matches = 0

    for exp in expected:
        exp_name = canon_text(exp["esame"])
        candidates = [
            idx
            for idx in unmatched_actual
            if canon_text(actual[idx].esame) == exp_name
        ]
        chosen: int | None = None
        if candidates:
            same_page = [idx for idx in candidates if actual[idx].pagina == exp["pagina"]]
            chosen = (same_page or sorted(candidates))[0]
        if chosen is None:
            if exp.get("data"):
                date_defined += 1
            matched_details.append(
                {
                    "stato": "mancante",
                    "atteso": exp,
                    "trovato": None,
                    "campi_difformi": ["esame", "valore", "unita", "intervallo", "data"],
                    "pagina_corretta": False,
                }
            )
            continue

        unmatched_actual.remove(chosen)
        found = actual[chosen]
        tp += 1
        page_ok = found.pagina == exp["pagina"]
        if page_ok:
            page_matches += 1
        mismatches: list[str] = []
        counts["esame"] += 1

        if canon_value(found.valore) == canon_value(exp["valore"]):
            counts["valore"] += 1
        else:
            mismatches.append("valore")
        if canon_unit(found.unita) == canon_unit(exp["unita"]):
            counts["unita"] += 1
        else:
            mismatches.append("unita")
        if canon_range(found.intervallo) == canon_range(exp["intervallo"]):
            counts["intervallo"] += 1
        else:
            mismatches.append("intervallo")
        if exp.get("data"):
            date_defined += 1
            if found.data == exp["data"]:
                counts["data"] += 1
            else:
                mismatches.append("data")
        if not page_ok:
            mismatches.append("pagina")
        matched_details.append(
            {
                "stato": "ok" if not mismatches else "difforme",
                "atteso": exp,
                "trovato": {
                    "pagina": found.pagina,
                    "esame": found.esame,
                    "valore": found.valore,
                    "unita": found.unita,
                    "intervallo": found.intervallo,
                    "data": found.data,
                    "confidenza": found.confidenza,
                },
                "campi_difformi": mismatches,
                "pagina_corretta": page_ok,
            }
        )

    extras = [
        {
            "stato": "extra",
            "atteso": None,
            "trovato": {
                "pagina": actual[idx].pagina,
                "esame": actual[idx].esame,
                "valore": actual[idx].valore,
                "unita": actual[idx].unita,
                "intervallo": actual[idx].intervallo,
                "data": actual[idx].data,
                "confidenza": actual[idx].confidenza,
            },
            "campi_difformi": [],
            "pagina_corretta": False,
        }
        for idx in sorted(unmatched_actual)
    ]

    fp = len(extras)
    fn = len(expected) - tp
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    expected_date = ""
    if expected_document_date:
        expected_date = normalize_date_input(expected_document_date)

    return {
        "attesi": len(expected),
        "estratti": len(actual),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "pagina_corretta": _field_result(page_matches, len(expected)),
        "accuratezza_campi": {
            "esame": _field_result(counts["esame"], len(expected)),
            "valore": _field_result(counts["valore"], len(expected)),
            "unita": _field_result(counts["unita"], len(expected)),
            "intervallo": _field_result(counts["intervallo"], len(expected)),
            "data": _field_result(counts["data"], date_defined),
        },
        "data_documento": {
            "attesa": expected_date,
            "trovata": actual_document_date,
            "corretta": (actual_document_date == expected_date) if expected_date else None,
        },
        "dettagli": matched_details + extras,
    }


def _format_accuracy(value: dict[str, Any]) -> str:
    if value["accuracy"] is None:
        return "n/d"
    return f"{value['correct']}/{value['total']} ({value['accuracy'] * 100:.1f}%)"


def format_report(report: dict[str, Any], pdf_path: str, ground_truth_path: str) -> str:
    lines = [
        f"PDF: {pdf_path}",
        f"Ground truth: {ground_truth_path}",
        f"Righe attese: {report['attesi']} · righe estratte: {report['estratti']}",
        (
            f"TP: {report['tp']} · FP: {report['fp']} · FN: {report['fn']} · "
            f"Precision: {report['precision'] * 100:.1f}% · Recall: {report['recall'] * 100:.1f}% · "
            f"F1: {report['f1'] * 100:.1f}%"
        ),
        f"Pagina corretta: {_format_accuracy(report['pagina_corretta'])}",
        "Accuratezza sui campi (sulle righe attese):",
    ]
    for name in ("esame", "valore", "unita", "intervallo", "data"):
        lines.append(f"  {name}: {_format_accuracy(report['accuratezza_campi'][name])}")
    date_info = report["data_documento"]
    if date_info["attesa"]:
        lines.append(
            f"Data documento: attesa {date_info['attesa']}, trovata "
            f"{date_info['trovata'] or '—'} ({'corretta' if date_info['corretta'] else 'diversa'})"
        )
    else:
        lines.append(f"Data documento trovata: {date_info['trovata'] or '—'}")
    problems = [d for d in report["dettagli"] if d["stato"] != "ok"]
    if problems:
        lines.append("")
        lines.append(f"Difformità ({len(problems)}):")
        for detail in problems:
            if detail["stato"] == "mancante":
                exp = detail["atteso"]
                lines.append(
                    f"  MANCANTE p{exp['pagina']} «{exp['esame']}» = {exp['valore']} "
                    f"{exp['unita']} [{exp['intervallo']}]"
                )
            elif detail["stato"] == "extra":
                found = detail["trovato"]
                lines.append(
                    f"  EXTRA p{found['pagina']} «{found['esame']}» = {found['valore']} "
                    f"{found['unita']} [{found['intervallo']}]"
                )
            else:
                exp, found = detail["atteso"], detail["trovato"]
                lines.append(
                    f"  DIFFORME p{exp['pagina']} «{exp['esame']}» campi "
                    f"{', '.join(detail['campi_difformi'])}: atteso "
                    f"{exp['valore']} {exp['unita']} [{exp['intervallo']}] / trovato "
                    f"{found['valore']} {found['unita']} [{found['intervallo']}]"
                )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark locale di estrazione PDF contro un ground truth CSV/JSON. "
            "Non modifica l'archivio Excel e non usa la rete."
        )
    )
    parser.add_argument("--pdf", required=True, help="PDF da analizzare.")
    parser.add_argument("--ground-truth", required=True, help="CSV/TSV/JSON con le righe attese.")
    parser.add_argument("--dpi", type=int, default=300, help="DPI OCR (default 300).")
    parser.add_argument("--lang", default="ita+eng", help="Lingue Tesseract (default ita+eng).")
    parser.add_argument("--expected-date", default="", help="Data documento attesa (facoltativa).")
    parser.add_argument("--json", metavar="REPORT.json", help="Salva il report completo in JSON.")
    parser.add_argument("--quiet", action="store_true", help="Nasconde i progressi OCR.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    try:
        expected = load_ground_truth(args.ground_truth)
        pipeline = MedicalOcrPipeline(dpi=args.dpi, languages=args.lang)

        def progress(page: int, total: int, stage: str) -> None:
            if not args.quiet:
                print(f"  pagina {page}/{total} · {stage}", file=sys.stderr)

        extraction = pipeline.extract(args.pdf, progress_callback=progress)
        report = score_results(
            expected,
            extraction.risultati,
            actual_document_date=extraction.data_documento,
            expected_document_date=args.expected_date,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Errore benchmark: {exc}", file=sys.stderr)
        return 1

    report["pdf"] = str(Path(args.pdf).expanduser().resolve())
    report["ground_truth"] = str(Path(args.ground_truth).expanduser().resolve())
    report["motore"] = extraction.motore
    print(format_report(report, args.pdf, args.ground_truth))
    if args.json:
        target = Path(args.json).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nReport JSON salvato in: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

