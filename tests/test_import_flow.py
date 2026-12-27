from __future__ import annotations

import json
from pathlib import Path

from medical_ocr.cli import main as cli_main
from medical_ocr.constants import STATO_VERIFICATO
from medical_ocr.excel_store import ArchiveStore


def _run_json(capsys, argv: list[str]) -> tuple[int, dict | list, str]:
    code = cli_main(argv)
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    return code, payload, captured.err


def test_cli_engine_reports_offline_engine(capsys):
    code, payload, _ = _run_json(capsys, ["--json", "engine"])
    assert code == 0
    assert payload["offline"] is True
    assert payload["major"] >= 5
    assert {"ita", "eng"}.issubset(set(payload["languages"]))
    assert Path(payload["executable"]).is_file()


def test_cli_end_to_end_import_duplicates_persistence_and_queries(samples, tmp_path, capsys):
    sample_dir, manifest = samples
    archive_dir = tmp_path / "archivio_cli"
    code, created, _ = _run_json(capsys, ["--json", "create-archive", str(archive_dir)])
    assert code == 0
    archive_path = Path(created["archive"])
    assert archive_path.is_file()

    scanned = sample_dir / "Referto_Emocromo_Rossi_scansionato.pdf"
    scanned_copy = sample_dir / "Referto_Emocromo_Rossi_copia.pdf"
    digital = sample_dir / "Referto_Digitale_Bianchi.pdf"
    code, result, _stderr = _run_json(
        capsys,
        [
            "--json",
            "--quiet",
            "--archive",
            str(archive_path),
            "import",
            str(scanned),
            str(scanned_copy),
            str(digital),
            str(digital),
        ],
    )
    assert code == 0
    assert result["importati"] == 2
    assert result["duplicati"] == 2
    assert result["errori"] == 0
    outcomes = [item["esito"] for item in result["documenti"]]
    assert outcomes == ["importato", "duplicato", "importato", "duplicato"]

    store = ArchiveStore.open_archive(archive_path)
    snapshot = store.load_snapshot()
    assert len(snapshot.documenti) == 2
    assert len(snapshot.risultati) == 35
    assert len({d.id_documento for d in snapshot.documenti}) == 2
    assert len({d.hash_sha256 for d in snapshot.documenti}) == 2
    assert len({r.id_risultato for r in snapshot.risultati}) == 35
    by_name = {d.nome_file: d for d in snapshot.documenti}
    assert by_name["Referto_Emocromo_Rossi_scansionato.pdf"].data_documento == "2026-03-15"
    assert by_name["Referto_Digitale_Bianchi.pdf"].data_documento == "2026-04-02"
    assert all((store.folder / d.percorso_pdf_archivio).is_file() for d in snapshot.documenti)
    assert snapshot.testo_pagina(by_name["Referto_Emocromo_Rossi_scansionato.pdf"].id_documento, 2)
    # La copia identica non è stata archiviata come documento separato.
    assert "Referto_Emocromo_Rossi_copia.pdf" not in by_name

    # Correzione manuale e riapertura: i dati restano quelli dell'Excel.
    emoglobina = next(
        r
        for r in snapshot.risultati
        if r.esame == "Emoglobina" and r.documento == "Referto_Emocromo_Rossi_scansionato.pdf"
    )
    store.update_result(emoglobina.id_risultato, {"valore": "14,3", "stato_verifica": STATO_VERIFICATO})
    reopened = ArchiveStore.open_archive(archive_path).load_snapshot()
    changed = next(r for r in reopened.risultati if r.id_risultato == emoglobina.id_risultato)
    assert changed.valore == "14,3"
    assert changed.valore_ocr == "14,2"
    assert changed.corretto_manualmente == "SI"
    assert len(reopened.documenti) == 2
    assert len(reopened.risultati) == 35
    assert len(reopened.correzioni) == 2

    # Una nuova importazione degli stessi PDF non duplica nulla.
    backups_before = len(store.list_backups())
    code, again, _ = _run_json(
        capsys,
        ["--json", "--quiet", "--archive", str(archive_path), "import", str(scanned), str(digital)],
    )
    assert code == 0
    assert again["importati"] == 0
    assert again["duplicati"] == 2
    assert again["errori"] == 0
    assert len(store.list_backups()) == backups_before
    assert len(store.load_snapshot().risultati) == 35

    # Ricerca, statistiche e integrità.
    code, listing, _ = _run_json(
        capsys, ["--archive", str(archive_path), "--json", "list", "--search", "colesterolo hdl"]
    )
    assert code == 0
    assert listing["totale"] == 3
    assert all("colesterolo hdl" in r["esame"].lower() for r in listing["risultati"])
    code, verified, _ = _run_json(
        capsys, ["--archive", str(archive_path), "--json", "list", "--status", STATO_VERIFICATO]
    )
    assert code == 0
    assert verified["totale"] == 1
    assert verified["risultati"][0]["valore"] == "14,3"

    code, stats, _ = _run_json(capsys, ["--archive", str(archive_path), "--json", "stats"])
    assert code == 0
    assert stats["documenti"] == 2
    assert stats["risultati"] == 35
    assert stats["correzioni"] == 2
    assert stats["stati"][STATO_VERIFICATO] == 1
    assert stats["schema"] == "1.0"

    code, report, _ = _run_json(capsys, ["--archive", str(archive_path), "--json", "validate"])
    assert code == 0
    assert report["ok"] is True
    assert report["errors"] == []


def test_cli_import_keeps_archive_safe_when_one_file_is_invalid(store: ArchiveStore, fake_pdf, make_extraction, capsys, tmp_path):
    store.add_document(fake_pdf, make_extraction())
    before = store.load_snapshot()
    broken = tmp_path / "rotto.pdf"
    broken.write_bytes(b"non e un pdf")
    code, payload, _ = _run_json(
        capsys,
        ["--json", "--quiet", "--archive", str(store.path), "import", str(fake_pdf), str(broken)],
    )
    assert code == 1
    assert payload["duplicati"] == 1
    assert payload["errori"] == 1
    assert payload["importati"] == 0
    after = store.load_snapshot()
    assert len(after.documenti) == len(before.documenti) == 1
    assert len(after.risultati) == len(before.risultati) == 1
    assert store.validate_integrity().ok


def test_cli_backup_and_restore_commands(store: ArchiveStore, fake_pdf, make_extraction, capsys):
    store.add_document(fake_pdf, make_extraction())
    result = store.load_snapshot().risultati[0]
    store.update_result(result.id_risultato, {"valore": "14,9"})

    code, backup_payload, _ = _run_json(capsys, ["--archive", str(store.path), "--json", "backup"])
    assert code == 0
    backup_path = Path(backup_payload["backup"])
    assert backup_path.is_file()
    assert backup_path.name.endswith("_manuale.xlsx")

    # Dopo il backup si modifica di nuovo l'archivio; il ripristino riporta a 14,9.
    store.update_result(result.id_risultato, {"valore": "15,0"})
    assert store.load_snapshot().risultati[0].valore == "15,0"
    code, restore_payload, _ = _run_json(
        capsys, ["--archive", str(store.path), "--json", "restore", str(backup_path)]
    )
    assert code == 0
    assert Path(restore_payload["archive"]) == store.path
    after = store.load_snapshot()
    assert after.risultati[0].valore == "14,9"
    assert "pre-ripristino" in [b.reason for b in store.list_backups()]
    assert store.validate_integrity().ok
