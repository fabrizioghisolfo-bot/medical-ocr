from __future__ import annotations

import shutil
from dataclasses import asdict
from pathlib import Path

import openpyxl
import pytest

import medical_ocr.excel_store as excel_store
from medical_ocr.constants import (
    ARCHIVE_FILENAME,
    REQUIRED_SHEETS,
    SCHEMA_VERSION,
    SHEET_CORREZIONI,
    SHEET_DOCUMENTI,
    SHEET_IMPOSTAZIONI,
    SHEET_RISULTATI,
    SHEET_TESTO_OCR,
    STATO_DA_CONTROLLARE,
    STATO_DA_VERIFICARE,
    STATO_VERIFICATO,
)
from medical_ocr.excel_store import (
    ArchiveError,
    ArchiveSchemaError,
    ArchiveStore,
    validate_archive,
)
from medical_ocr.models import ExtractedPage, ExtractedResult


def _two_results() -> list[ExtractedResult]:
    return [
        ExtractedResult(
            esame="Emoglobina",
            valore="14,2",
            unita="g/dL",
            intervallo="13,0 - 17,0",
            pagina=1,
            confidenza=0.93,
            riga_ocr="Emoglobina 14,2 g/dL 13,0 - 17,0",
            origine="OCR",
        ),
        ExtractedResult(
            esame="Globuli bianchi",
            valore="6.200",
            unita="/µL",
            intervallo="4.000 - 10.000",
            pagina=2,
            confidenza=0.40,
            riga_ocr="Globuli bianchi 6.200 /µL 4.000 - 10.000",
            origine="OCR",
        ),
    ]


def _second_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "secondo_referto.pdf"
    path.write_bytes(b"%PDF-1.4\n% secondo documento di test\n%%EOF\n")
    return path


def test_create_archive_has_required_sheets_settings_and_folders(store: ArchiveStore):
    assert store.path.name == ARCHIVE_FILENAME
    assert store.path.is_file()
    assert store.pdf_dir.is_dir()
    assert store.backup_dir.is_dir()
    wb = openpyxl.load_workbook(store.path, read_only=True, data_only=True)
    try:
        assert wb.sheetnames == list(REQUIRED_SHEETS)
        headers = {
            "RISULTATI": ["ID Risultato", "ID Documento", "Esame", "Valore", "Unità", "Intervallo di riferimento", "Data", "Documento", "Pagina"],
            "DOCUMENTI": ["ID Documento", "Nome file", "Hash SHA-256", "Data importazione"],
            "IMPOSTAZIONI": ["Chiave", "Valore", "Descrizione"],
        }
        for sheet, expected in headers.items():
            row = next(wb[sheet].iter_rows(min_row=1, max_row=1, values_only=True))
            assert list(row[: len(expected)]) == expected
        settings_rows = list(wb[SHEET_IMPOSTAZIONI].iter_rows(min_row=2, values_only=True))
        settings = {str(row[0]): str(row[1]) for row in settings_rows if row[0]}
        assert settings["versione_struttura"] == SCHEMA_VERSION
        assert settings["applicazione"] == "Medical OCR"
        assert len(settings["id_archivio"]) >= 32
        # I fogli dati sono vuoti, con le sole intestazioni.
        assert wb[SHEET_RISULTATI].max_row == 1
        assert wb[SHEET_DOCUMENTI].max_row == 1
        assert wb[SHEET_TESTO_OCR].max_row == 1
        assert wb[SHEET_CORREZIONI].max_row == 1
    finally:
        wb.close()
    report = store.validate_integrity()
    assert report.ok, report.as_text()
    assert report.counts == {"documenti": 0, "risultati": 0, "pagine_ocr": 0, "correzioni": 0}


def test_create_archive_refuses_to_overwrite_existing(store: ArchiveStore, fake_pdf, make_extraction):
    store.add_document(fake_pdf, make_extraction())
    before = store.path.read_bytes()
    with pytest.raises(ArchiveError, match="Esiste già"):
        ArchiveStore.create_archive(store.folder)
    assert store.path.read_bytes() == before
    assert len(store.load_snapshot().documenti) == 1


def test_first_import_appends_document_results_and_ocr_with_backup(
    store: ArchiveStore, fake_pdf, make_extraction
):
    extraction = make_extraction(results=_two_results(), numero_pagine=2)
    outcome = store.add_document(fake_pdf, extraction)
    assert outcome.esito == "importato"
    assert outcome.numero_risultati == 2
    snapshot = store.load_snapshot()
    assert len(snapshot.documenti) == 1
    assert len(snapshot.risultati) == 2
    doc = snapshot.documenti[0]
    assert doc.id_documento == outcome.id_documento
    assert doc.nome_file == "referto.pdf"
    assert doc.numero_pagine == 2
    assert doc.dimensione_byte == fake_pdf.stat().st_size
    assert doc.data_documento == "2026-03-15"
    assert len(doc.hash_sha256) == 64
    assert int(doc.hash_sha256, 16) >= 0
    assert doc.percorso_pdf_archivio == f"PDF/{doc.id_documento}.pdf"
    pdf_copy = store.folder / doc.percorso_pdf_archivio
    assert pdf_copy.read_bytes() == fake_pdf.read_bytes()

    assert len({r.id_risultato for r in snapshot.risultati}) == 2
    assert all(r.id_documento == doc.id_documento for r in snapshot.risultati)
    high, low = snapshot.risultati
    assert high.esame == "Emoglobina"
    assert high.valore == "14,2" and high.valore_ocr == "14,2"
    assert high.unita == "g/dL" and high.intervallo == "13,0 - 17,0"
    assert high.data == "2026-03-15" and high.data_ocr == "2026-03-15"
    assert high.stato_verifica == STATO_DA_VERIFICARE
    assert high.corretto_manualmente == "NO"
    assert high.confidenza_ocr == pytest.approx(0.93)
    assert low.stato_verifica == STATO_DA_CONTROLLARE
    assert low.pagina == 2
    assert low.documento == "referto.pdf"
    assert "Globuli bianchi" in low.riga_ocr

    text = snapshot.testo_pagina(doc.id_documento, 2)
    assert "Testo OCR sintetico pagina 2" in text
    assert "Data prelievo: 15/03/2026" in text
    assert snapshot.impostazioni["ultima_importazione"]

    backups = store.list_backups()
    assert len(backups) == 1
    assert backups[0].reason == "import"
    # Il backup è un archivio completo e precedente all'importazione (vuoto).
    backup_report = validate_archive(backups[0].path)
    assert backup_report.ok
    assert backup_report.counts["documenti"] == 0


def test_duplicate_hash_is_not_imported_twice_even_with_another_filename(
    store: ArchiveStore, fake_pdf, make_extraction, tmp_path
):
    first = store.add_document(fake_pdf, make_extraction())
    assert first.esito == "importato"
    before = store.load_snapshot()
    backups_before = len(store.list_backups())

    copy_path = tmp_path / "copia_con_nome_diverso.pdf"
    shutil.copyfile(fake_pdf, copy_path)
    duplicate = store.add_document(copy_path, make_extraction(numero_pagine=3))
    assert duplicate.esito == "duplicato"
    assert duplicate.id_documento == first.id_documento
    assert "già importato" in duplicate.messaggio.lower()
    after = store.load_snapshot()
    assert len(after.documenti) == len(before.documenti) == 1
    assert len(after.risultati) == len(before.risultati) == 1
    assert len(store.list_backups()) == backups_before
    assert after.documenti[0].numero_pagine == 1


def test_correction_preserves_original_ocr_and_logs_history(
    store: ArchiveStore, fake_pdf, make_extraction
):
    store.add_document(fake_pdf, make_extraction(results=_two_results(), numero_pagine=2))
    snapshot = store.load_snapshot()
    target, untouched = snapshot.risultati
    backups_before = len(store.list_backups())

    updated = store.update_result(
        target.id_risultato,
        {
            "valore": "14,3",
            "data": "16/03/2026",
            "stato_verifica": STATO_VERIFICATO,
            "note": "Valore ricontrollato sul PDF",
        },
        nota="correzione di prova",
    )
    assert updated.valore == "14,3"
    assert updated.data == "2026-03-16"
    assert updated.stato_verifica == STATO_VERIFICATO
    assert updated.note == "Valore ricontrollato sul PDF"
    assert updated.corretto_manualmente == "SI"
    # I campi OCR originali non vengono sovrascritti.
    assert updated.valore_ocr == "14,2"
    assert updated.data_ocr == "2026-03-15"
    assert updated.esame_ocr == "Emoglobina"
    assert updated.riga_ocr == target.riga_ocr
    assert updated.data_ultima_modifica
    after = store.load_snapshot()
    assert len(after.correzioni) == 4
    assert {c.campo for c in after.correzioni} == {
        "Valore",
        "Data",
        "Stato verifica",
        "Note",
    }
    assert all(c.id_risultato == target.id_risultato for c in after.correzioni)
    assert next(c for c in after.correzioni if c.campo == "Valore").valore_precedente == "14,2"
    assert next(c for c in after.correzioni if c.campo == "Valore").valore_nuovo == "14,3"
    assert next(c for c in after.correzioni if c.campo == "Valore").nota == "correzione di prova"
    assert len(store.list_backups()) == backups_before + 1
    assert store.list_backups()[0].reason == "correzione"
    # Il secondo risultato non è stato toccato.
    updated_untouched = next(r for r in after.risultati if r.id_risultato == untouched.id_risultato)
    assert updated_untouched.corretto_manualmente == "NO"
    assert updated_untouched.stato_verifica == STATO_DA_CONTROLLARE


def test_status_only_change_is_logged_but_does_not_flag_manual_correction(
    store: ArchiveStore, fake_pdf, make_extraction
):
    store.add_document(fake_pdf, make_extraction())
    result = store.load_snapshot().risultati[0]
    updated = store.update_result(result.id_risultato, {"stato_verifica": STATO_VERIFICATO})
    assert updated.corretto_manualmente == "NO"
    assert updated.valore_ocr == "14,2"
    corr = store.load_snapshot().correzioni
    assert len(corr) == 1
    assert corr[0].campo == "Stato verifica"


def test_invalid_correction_is_rejected_without_touching_archive(
    store: ArchiveStore, fake_pdf, make_extraction
):
    store.add_document(fake_pdf, make_extraction())
    result = store.load_snapshot().risultati[0]
    backups_before = len(store.list_backups())
    with pytest.raises(ValueError):
        store.update_result(result.id_risultato, {"data": "31/02/2026"})
    with pytest.raises(ValueError):
        store.update_result(result.id_risultato, {"esame": "  "})
    with pytest.raises(ValueError):
        store.update_result(result.id_risultato, {"valore": ""})
    with pytest.raises(ValueError):
        store.update_result(result.id_risultato, {"campo_ignoto": "x"})
    snapshot = store.load_snapshot()
    assert snapshot.risultati[0].valore == "14,2"
    assert snapshot.risultati[0].data == "2026-03-15"
    assert len(snapshot.correzioni) == 0
    assert len(store.list_backups()) == backups_before


def test_no_op_correction_does_not_create_backup(store: ArchiveStore, fake_pdf, make_extraction):
    store.add_document(fake_pdf, make_extraction())
    result = store.load_snapshot().risultati[0]
    backups_before = len(store.list_backups())
    same = store.update_result(result.id_risultato, {"valore": "14,2"})
    assert same.valore == "14,2"
    assert len(store.list_backups()) == backups_before
    assert store.load_snapshot().correzioni == []


def test_manual_notes_and_manual_result_are_persisted(
    store: ArchiveStore, fake_pdf, make_extraction
):
    store.add_document(fake_pdf, make_extraction(results=_two_results(), numero_pagine=2))
    doc = store.load_snapshot().documenti[0]
    updated_doc = store.update_document_notes(doc.id_documento, "Annotazione manoscritta: digiuno 8 ore")
    assert updated_doc.note_manoscritte == "Annotazione manoscritta: digiuno 8 ore"

    manual = store.add_manual_result(
        doc.id_documento,
        {
            "esame": "Esame aggiunto a mano",
            "valore": "10",
            "unita": "U/L",
            "intervallo": "< 40",
            "data": "16/03/2026",
            "pagina": 2,
            "stato_verifica": STATO_VERIFICATO,
            "note": "trascrizione",
        },
    )
    assert manual.origine == "Manuale"
    assert manual.data == "2026-03-16"
    assert manual.pagina == 2
    assert manual.confidenza_ocr is None
    assert manual.esame_ocr == "" and manual.valore_ocr == ""
    snapshot = store.load_snapshot()
    assert len(snapshot.risultati) == 3
    assert len({r.id_risultato for r in snapshot.risultati}) == 3
    assert snapshot.documenti[0].note_manoscritte.startswith("Annotazione")
    assert {c.campo for c in snapshot.correzioni} == {"Note manoscritte"}
    assert snapshot.correzioni[0].id_documento == doc.id_documento
    assert snapshot.correzioni[0].id_risultato == ""
    with pytest.raises(ValueError):
        store.add_manual_result(doc.id_documento, {"esame": "", "valore": "1"})
    with pytest.raises(ValueError):
        store.add_manual_result(doc.id_documento, {"esame": "X", "valore": ""})
    with pytest.raises(ValueError):
        store.add_manual_result(doc.id_documento, {"esame": "X", "valore": "1", "pagina": 99})
    with pytest.raises(ValueError):
        store.add_manual_result(doc.id_documento, {"esame": "X", "valore": "1", "data": "non-data"})
    assert len(store.load_snapshot().risultati) == 3


def test_persistence_reopen_backup_and_restore(store: ArchiveStore, fake_pdf, make_extraction, tmp_path):
    store.add_document(fake_pdf, make_extraction())
    # Backup manuale dello stato con un documento.
    manual_backup = store.create_backup("manuale")
    assert manual_backup.is_file()

    second = _second_pdf(tmp_path)
    store.add_document(second, make_extraction(results=[], numero_pagine=1))
    assert len(store.load_snapshot().documenti) == 2

    # Riapertura come in una nuova sessione.
    reopened = ArchiveStore.open_archive(store.path)
    snapshot = reopened.load_snapshot()
    assert len(snapshot.documenti) == 2
    assert len(snapshot.risultati) == 1
    assert snapshot.testo_pagina(snapshot.documenti[0].id_documento, 1)
    assert reopened.validate_integrity().ok

    reopened.restore_backup(manual_backup)
    after_restore = ArchiveStore.open_archive(store.path).load_snapshot()
    assert len(after_restore.documenti) == 1
    assert len(after_restore.risultati) == 1
    assert len(after_restore.correzioni) == 0
    reasons = [b.reason for b in store.list_backups()]
    assert "pre-ripristino" in reasons
    assert "manuale" in reasons
    assert store.validate_integrity().ok


def test_corrupted_archive_is_detected_and_restored_from_backup(
    store: ArchiveStore, fake_pdf, make_extraction
):
    store.add_document(fake_pdf, make_extraction())
    backup = store.create_backup("manuale")
    expected = store.load_snapshot()
    original_bytes = store.path.read_bytes()

    store.path.write_bytes("questo non è un file xlsx".encode("utf-8"))
    with pytest.raises(ArchiveError):
        store.load_snapshot()
    report = validate_archive(store.path)
    assert not report.ok
    assert report.errors

    store.restore_backup(backup)
    restored = store.load_snapshot()
    assert len(restored.documenti) == len(expected.documenti) == 1
    assert len(restored.risultati) == len(expected.risultati) == 1
    assert store.path.read_bytes() == original_bytes
    assert store.validate_integrity().ok
    assert "pre-ripristino" in [b.reason for b in store.list_backups()]


def test_integrity_report_detects_tampered_duplicate_hash(store: ArchiveStore, fake_pdf, make_extraction):
    store.add_document(fake_pdf, make_extraction())
    wb = openpyxl.load_workbook(store.path)
    ws = wb[SHEET_DOCUMENTI]
    # Duplica la riga documento alterando solo l'ID: l'hash risulta duplicato.
    values = [ws.cell(row=2, column=col).value for col in range(1, ws.max_column + 1)]
    values[0] = "DOC-ALTERATO"
    ws.append(values)
    wb.save(store.path)
    wb.close()
    report = validate_archive(store.path)
    assert not report.ok
    assert any("hash duplicato" in message.lower() for message in report.errors)
    assert report.counts["documenti"] == 2


def test_unsupported_schema_version_is_refused(store: ArchiveStore, fake_pdf, make_extraction, tmp_path):
    store.add_document(fake_pdf, make_extraction())
    wb = openpyxl.load_workbook(store.path)
    ws = wb[SHEET_IMPOSTAZIONI]
    for row in range(2, ws.max_row + 1):
        if ws.cell(row=row, column=1).value == "versione_struttura":
            ws.cell(row=row, column=2, value="9.9")
    wb.save(store.path)
    wb.close()
    with pytest.raises(ArchiveSchemaError):
        ArchiveStore.open_archive(store.path)
    assert not validate_archive(store.path).ok
    # Un salvataggio non deve mai partire su uno schema non supportato.
    with pytest.raises(ArchiveError):
        store.update_document_notes(store.load_snapshot().documenti[0].id_documento, "x")


def test_failed_save_keeps_original_intact_and_cleans_new_pdf(
    store: ArchiveStore, fake_pdf, make_extraction, tmp_path, monkeypatch
):
    store.add_document(fake_pdf, make_extraction())
    before = store.load_snapshot()
    before_bytes = store.path.read_bytes()
    pdf_files_before = sorted(p.name for p in store.pdf_dir.glob("*.pdf"))

    def broken_save(*args, **kwargs):
        raise OSError("disco pieno simulato")

    monkeypatch.setattr(excel_store, "_write_temp_workbook", broken_save)
    with pytest.raises(OSError):
        store.add_document(_second_pdf(tmp_path), make_extraction(numero_pagine=1))
    after = store.load_snapshot()
    assert store.path.read_bytes() == before_bytes
    assert len(after.documenti) == len(before.documenti) == 1
    assert len(after.risultati) == len(before.risultati) == 1
    assert sorted(p.name for p in store.pdf_dir.glob("*.pdf")) == pdf_files_before
    assert not list(store.folder.glob("*.tmp.xlsx"))
    # Il backup preventivo è stato creato ma l'archivio non è stato modificato.
    assert store.list_backups()[0].reason == "import"


def test_long_ocr_text_is_chunked_without_loss(store: ArchiveStore, fake_pdf, make_extraction):
    long_text = "".join(f"Riga {i:05d} - contenuto OCR di prova.\n" for i in range(2600))
    assert len(long_text) > 65000
    extraction = make_extraction(
        pages=[ExtractedPage(numero=1, testo=long_text, origine="OCR Tesseract", confidenza=0.9)]
    )
    outcome = store.add_document(fake_pdf, extraction)
    snapshot = store.load_snapshot()
    rows = snapshot.testo_per_documento(outcome.id_documento)
    expected_segments = (len(long_text) + 29999) // 30000
    assert expected_segments == 4
    assert len(rows) == expected_segments
    assert [r.segmento for r in rows] == list(range(1, expected_segments + 1))
    assert snapshot.testo_pagina(outcome.id_documento, 1) == long_text
    assert store.validate_integrity().ok
