"""Interfaccia a riga di comando per test, automazione e diagnostica.

L'archivio resta lo stesso file Excel usato dall'interfaccia grafica. La CLI
non contiene funzioni di rete né telemetria.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

from .constants import APP_NAME, APP_VERSION, VALID_STATI
from .excel_store import ArchiveError, ArchiveStore, validate_archive
from .extraction.ocr_engine import OcrError, discover_tesseract
from .extraction.pdf_extractor import MedicalOcrPipeline
from .path_utils import sha256_file


# ---------------------------------------------------------------------------
# Utilità di stampa
# ---------------------------------------------------------------------------
def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text or "")
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return normalized.casefold()


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _truncate(value: str, width: int) -> str:
    value = "" if value is None else str(value)
    if len(value) <= width:
        return value
    return value[: max(0, width - 1)] + "…"


def _print_table(headers: Sequence[str], rows: Sequence[Sequence[str]], widths: Sequence[int]) -> None:
    rendered = ["  ".join(_truncate(h, widths[i]).ljust(widths[i]) for i, h in enumerate(headers))]
    rendered.append("  ".join("-" * width for width in widths))
    for row in rows:
        rendered.append(
            "  ".join(
                _truncate(row[i] if i < len(row) else "", widths[i]).ljust(widths[i])
                for i in range(len(headers))
            )
        )
    print("\n".join(rendered))


def _progress_printer(quiet: bool):
    def callback(page: int, total: int, stage: str) -> None:
        if not quiet:
            print(f"  pagina {page}/{total} · {stage}", file=sys.stderr)

    return callback


# ---------------------------------------------------------------------------
# Comandi
# ---------------------------------------------------------------------------
def _require_archive(args: argparse.Namespace) -> ArchiveStore:
    if not args.archive:
        raise ArchiveError("Specifica il file dell'archivio con --archive PERCORSO.")
    return ArchiveStore.open_archive(args.archive)


def cmd_engine(args: argparse.Namespace) -> int:
    info = discover_tesseract()
    payload = {
        "executable": str(info.executable),
        "tessdata_dir": str(info.tessdata_dir),
        "version": info.version,
        "major": info.major,
        "languages": list(info.languages),
        "offline": True,
    }
    if args.json:
        _print_json(payload)
    else:
        print(f"{APP_NAME} {APP_VERSION}")
        print(f"Tesseract: {info.display_version}")
        print(f"Eseguibile: {info.executable}")
        print(f"Modelli: {info.tessdata_dir}")
        print("Lingue disponibili: " + ", ".join(info.languages))
    return 0


def cmd_create_archive(args: argparse.Namespace) -> int:
    store = ArchiveStore.create_archive(args.dir)
    if args.json:
        _print_json({"archive": str(store.path), "schema": "1.0"})
    else:
        print(f"Archivio creato: {store.path}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    store = _require_archive(args)
    try:
        pipeline = MedicalOcrPipeline(dpi=args.dpi, languages=args.lang)
    except OcrError as exc:
        print(f"Errore OCR: {exc}", file=sys.stderr)
        return 1
    summary: dict[str, Any] = {
        "archive": str(store.path),
        "importati": 0,
        "duplicati": 0,
        "errori": 0,
        "documenti": [],
    }
    for raw in args.pdf:
        pdf = Path(raw).expanduser().resolve()
        item: dict[str, Any] = {"file": str(pdf), "esito": "", "messaggio": ""}
        try:
            if not pdf.is_file():
                raise ArchiveError(f"File non trovato: {pdf}")
            digest = sha256_file(pdf)
            existing = store.find_document_by_hash(digest)
            if existing is not None:
                item.update(
                    {
                        "esito": "duplicato",
                        "id_documento": existing.id_documento,
                        "risultati": 0,
                        "messaggio": f"già importato come {existing.nome_file}",
                    }
                )
                summary["duplicati"] += 1
            else:
                if not args.quiet:
                    print(f"Analisi di {pdf.name}…", file=sys.stderr)
                extraction = pipeline.extract(pdf, progress_callback=_progress_printer(args.quiet))
                outcome = store.add_document(pdf, extraction)
                item.update(
                    {
                        "esito": outcome.esito,
                        "id_documento": outcome.id_documento,
                        "risultati": outcome.numero_risultati,
                        "messaggio": outcome.messaggio,
                    }
                )
                if outcome.esito == "importato":
                    summary["importati"] += 1
                else:
                    summary["duplicati"] += 1
            if not args.quiet:
                print(
                    f"[{item['esito'].upper()}] {pdf.name} — {item['messaggio']}",
                    file=sys.stderr,
                )
        except Exception as exc:  # noqa: BLE001 - un file errato non blocca gli altri
            item.update({"esito": "errore", "risultati": 0, "messaggio": str(exc)})
            summary["errori"] += 1
            if not args.quiet:
                print(f"[ERRORE] {pdf.name} — {exc}", file=sys.stderr)
        summary["documenti"].append(item)
    if args.json:
        _print_json(summary)
    else:
        print(
            f"Importazione terminata: {summary['importati']} importati, "
            f"{summary['duplicati']} duplicati, {summary['errori']} errori."
        )
        for item in summary["documenti"]:
            print(f"  {item['esito'].upper():10s} {Path(item['file']).name}: {item['messaggio']}")
    return 1 if summary["errori"] else 0


def cmd_list(args: argparse.Namespace) -> int:
    store = _require_archive(args)
    snapshot = store.load_snapshot()
    query = _fold(args.search or "")
    tokens = query.split()
    rows: list[Any] = []
    for result in snapshot.risultati:
        if args.status and result.stato_verifica != args.status:
            continue
        if args.document and result.id_documento != args.document:
            continue
        if tokens:
            haystack = _fold(
                " ".join(
                    [
                        result.esame,
                        result.valore,
                        result.unita,
                        result.intervallo,
                        result.data,
                        result.documento,
                        result.note,
                        result.stato_verifica,
                    ]
                )
            )
            if not all(token in haystack for token in tokens):
                continue
        rows.append(result)
    if args.limit and args.limit > 0:
        rows = rows[: args.limit]
    if args.json:
        _print_json({"totale": len(rows), "risultati": [asdict(r) for r in rows]})
        return 0
    if not rows:
        print("Nessun risultato.")
        return 0
    headers = ["Stato", "Esame", "Valore", "Unità", "Intervallo", "Data", "Documento", "Pag.", "ID"]
    table = []
    for r in rows:
        table.append(
            [
                r.stato_verifica,
                r.esame,
                r.valore,
                r.unita,
                r.intervallo,
                r.data,
                r.documento,
                str(r.pagina),
                r.id_risultato,
            ]
        )
    _print_table(headers, table, [16, 30, 13, 12, 20, 11, 32, 4, 20])
    print(f"\n{len(rows)} risultati.")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    store = _require_archive(args)
    snapshot = store.load_snapshot()
    backups = store.list_backups()
    status_counts = {status: 0 for status in VALID_STATI}
    for result in snapshot.risultati:
        if result.stato_verifica in status_counts:
            status_counts[result.stato_verifica] += 1
    payload = {
        "archive": str(store.path),
        "schema": snapshot.impostazioni.get("versione_struttura", ""),
        "app_version": snapshot.impostazioni.get("versione_applicazione", ""),
        "documenti": len(snapshot.documenti),
        "risultati": len(snapshot.risultati),
        "pagine_ocr": len(snapshot.testo_ocr),
        "correzioni": len(snapshot.correzioni),
        "stati": status_counts,
        "backup": len(backups),
        "ultimo_backup": {
            "file": backups[0].path.name,
            "data": backups[0].created_at,
            "motivo": backups[0].reason,
        }
        if backups
        else None,
    }
    if args.json:
        _print_json(payload)
    else:
        print(f"Archivio: {store.path}")
        print(f"Documenti: {payload['documenti']}")
        print(f"Risultati: {payload['risultati']}")
        for status, count in status_counts.items():
            print(f"  {status}: {count}")
        print(f"Correzioni registrate: {payload['correzioni']}")
        print(f"Backup disponibili: {payload['backup']}")
        if payload["ultimo_backup"]:
            print(f"Ultimo backup: {payload['ultimo_backup']['file']} ({payload['ultimo_backup']['data']})")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    if not args.archive:
        raise ArchiveError("Specifica il file dell'archivio con --archive PERCORSO.")
    report = validate_archive(args.archive)
    if args.json:
        _print_json(
            {
                "ok": report.ok,
                "errors": report.errors,
                "warnings": report.warnings,
                "counts": report.counts,
            }
        )
    else:
        print(report.as_text())
    return 0 if report.ok else 1


def cmd_backup(args: argparse.Namespace) -> int:
    store = _require_archive(args)
    backup = store.create_backup("manuale")
    if args.json:
        _print_json({"backup": str(backup)})
    else:
        print(f"Backup creato: {backup}")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    store = _require_archive(args)
    store.restore_backup(args.backup_file)
    if args.json:
        _print_json(
            {
                "archive": str(store.path),
                "ripristinato_da": str(Path(args.backup_file).resolve()),
            }
        )
    else:
        print(f"Archivio ripristinato da: {Path(args.backup_file).resolve()}")
    return 0


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=f"{APP_NAME} CLI",
        description=(
            "Medical OCR — interfaccia a riga di comando per import, archivio, backup e diagnostica. "
            "Tutto funziona offline."
        ),
    )
    parser.add_argument(
        "--archive",
        metavar="FILE.xlsx",
        default=os.environ.get("MEDICAL_OCR_ARCHIVE"),
        help="Percorso dell'archivio Excel permanente (oppure variabile MEDICAL_OCR_ARCHIVE).",
    )
    parser.add_argument("--json", action="store_true", help="Output in formato JSON.")
    parser.add_argument("--quiet", action="store_true", help="Nasconde i progressi su stderr.")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMANDO")

    p = sub.add_parser("engine", help="Mostra versione e modelli di Tesseract.")
    p.set_defaults(func=cmd_engine)

    p = sub.add_parser("create-archive", help="Crea un nuovo archivio Excel in una cartella.")
    p.add_argument("dir", help="Cartella locale in cui creare MedicalOCR_Archivio.xlsx.")
    p.set_defaults(func=cmd_create_archive)

    p = sub.add_parser("import", help="Importa uno o più PDF nell'archivio.")
    p.add_argument("pdf", nargs="+", help="Uno o più file PDF.")
    p.add_argument("--dpi", type=int, default=300, help="Risoluzione OCR (default 300).")
    p.add_argument("--lang", default="ita+eng", help="Lingue OCR Tesseract (default ita+eng).")
    p.set_defaults(func=cmd_import)

    p = sub.add_parser("list", help="Elenca e cerca i risultati.")
    p.add_argument("--search", default="", help="Testo da cercare.")
    p.add_argument("--status", choices=list(VALID_STATI), help="Filtra per stato di verifica.")
    p.add_argument("--document", help="Filtra per ID documento.")
    p.add_argument("--limit", type=int, default=0, help="Numero massimo di righe (0 = tutte).")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("stats", help="Statistiche dell'archivio.")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("validate", help="Controllo completo di integrità dell'archivio.")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("backup", help="Crea subito un backup manuale.")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("restore", help="Ripristina un backup (con backup pre-ripristino).")
    p.add_argument("backup_file", help="File di backup .xlsx da ripristinare.")
    p.set_defaults(func=cmd_restore)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return int(args.func(args))
    except (ArchiveError, OcrError, ValueError, OSError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Operazione interrotta.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
