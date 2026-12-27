from __future__ import annotations

import time
from pathlib import Path

import pytest

from medical_ocr.config import AppConfig
from medical_ocr.constants import STATO_VERIFICATO
from medical_ocr.excel_store import ArchiveStore


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    from medical_ocr.ui.theme import apply_theme

    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    yield app


def _wait_until(app, predicate, timeout: float = 90.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.03)
    app.processEvents()
    return bool(predicate())


def _close_window(app, window) -> None:
    try:
        window.review_page.viewer.close_document(show_message=False)
    except Exception:
        pass
    window.close()
    window.deleteLater()
    for _ in range(5):
        app.processEvents()
        time.sleep(0.02)


@pytest.fixture
def seeded(samples, extractions, tmp_path):
    sample_dir, _manifest = samples
    store = ArchiveStore.create_archive(tmp_path / "archivio_ui")
    pdf = sample_dir / "Referto_Digitale_Bianchi.pdf"
    outcome = store.add_document(pdf, extractions["digitale_bianchi"])
    return store, outcome


def test_main_window_pages_archive_filter_and_review_pdf(qapp, seeded, tmp_path):
    from PySide6.QtWidgets import QApplication

    from medical_ocr.ui.main_window import MainWindow
    from medical_ocr.ui.setup_dialog import SetupDialog

    store, outcome = seeded
    window = MainWindow(store, AppConfig(archive_path=str(store.path)))
    window.show()
    qapp.processEvents()
    try:
        assert window.stack.count() == 4
        assert window.nav_buttons[0].isChecked()
        archive = window.archive_page
        assert archive.table.rowCount() == 18
        assert archive.doc_combo.count() == 2  # Tutti + un documento
        assert archive.count_label.text().startswith("18")

        # Ricerca e filtri.
        archive.search_edit.setText("emoglobina")
        qapp.processEvents()
        visible = [r for r in range(archive.table.rowCount()) if not archive.table.isRowHidden(r)]
        assert len(visible) == 1
        archive.search_edit.setText("nessun-esame-inventato")
        qapp.processEvents()
        assert archive.stack.currentIndex() == 1
        assert "Nessun risultato" in archive.empty_title.text()
        archive._reset_filters()
        qapp.processEvents()
        assert archive.stack.currentIndex() == 0
        visible = [r for r in range(archive.table.rowCount()) if not archive.table.isRowHidden(r)]
        assert len(visible) == 18
        archive.search_edit.setText("colesterolo")
        qapp.processEvents()
        visible = [r for r in range(archive.table.rowCount()) if not archive.table.isRowHidden(r)]
        assert len(visible) == 5
        archive._reset_filters()
        qapp.processEvents()

        # Apertura della schermata di verifica: PDF a sinistra, risultati a destra.
        window._navigate(2)
        qapp.processEvents()
        review = window.review_page
        assert window.stack.currentIndex() == 2
        assert review.doc_combo.count() == 1
        assert review.results_table.rowCount() == 18
        assert review.viewer.page_count == 2
        assert review.current_result is not None
        assert review.current_document is not None
        assert review.current_document.id_documento == outcome.id_documento
        assert review.esame_edit.text() == "Emoglobina"
        assert review.valore_edit.text() == "14,2"
        assert review.unita_edit.text() == "g/dL"
        assert review.data_edit.text() == "2026-04-02"
        assert not review.save_btn.isEnabled()
        assert "Dati OCR originali" in review.original_label.text()
        assert "Emoglobina" in review.ocr_text.toPlainText()

        # Navigazione tra le pagine del PDF: il testo OCR cambia con la pagina.
        review.viewer.go_to_page(2)
        qapp.processEvents()
        assert review.viewer.current_page == 2
        assert review.ocr_page_label.text() == "Pagina 2"
        assert "Colesterolo totale" in review.ocr_text.toPlainText()

        # Le altre pagine si aprono senza errori.
        window._navigate(1)
        qapp.processEvents()
        assert window.import_page.pipeline is not None
        assert "OCR locale pronto" in window.import_page.engine_label.text()
        window._navigate(3)
        qapp.processEvents()
        assert window.backup_page.stat_docs.text() == "1"
        assert window.backup_page.stat_results.text() == "18"
        assert window.backup_page.backup_table.rowCount() == 1

        # Screenshot per documentazione (non è un test visivo automatico).
        window._navigate(2)
        qapp.processEvents()
        pixmap = window.grab()
        assert not pixmap.isNull()
        assert pixmap.save(str(tmp_path / "finestra_verifica.png"))

        # La finestra di configurazione si costruisce correttamente.
        dialog = SetupDialog("Messaggio di prova per il primo avvio.")
        assert dialog.store is None and dialog.config is None
        assert dialog.folder_edit.text()
        dialog.close()
    finally:
        _close_window(qapp, window)


def test_gui_correction_updates_excel_and_preserves_original_ocr(qapp, seeded):
    from medical_ocr.ui.main_window import MainWindow

    store, _ = seeded
    window = MainWindow(store, AppConfig(archive_path=str(store.path)))
    window.show()
    window._navigate(2)
    qapp.processEvents()
    review = window.review_page
    try:
        target = review.current_result
        assert target is not None
        review.valore_edit.setText("14,3")
        idx = review.stato_combo.findData(STATO_VERIFICATO)
        review.stato_combo.setCurrentIndex(idx)
        qapp.processEvents()
        assert review.save_btn.isEnabled()
        assert review.is_dirty

        review._save_current()
        qapp.processEvents()
        snapshot = store.load_snapshot()
        saved = next(r for r in snapshot.risultati if r.id_risultato == target.id_risultato)
        assert saved.valore == "14,3"
        assert saved.valore_ocr == "14,2"
        assert saved.stato_verifica == STATO_VERIFICATO
        assert saved.corretto_manualmente == "SI"
        assert len(snapshot.correzioni) == 2
        assert "Correzione salvata" in review.form_status.text()
        assert not review.is_dirty
        # L'archivio storico si aggiorna tramite il segnale della ReviewPage.
        assert window.archive_page.table.rowCount() == 18
        statuses = {
            window.archive_page.table.item(row, 0).text()
            for row in range(window.archive_page.table.rowCount())
        }
        assert STATO_VERIFICATO in statuses

        # Salvataggio della nota manoscritta e mantenimento del risultato corrente.
        current_id = review._current_result_id
        review.tabs.setCurrentIndex(2)
        review.notes_edit.setPlainText("Nota manoscritta: digiuno da 8 ore.")
        qapp.processEvents()
        assert review.save_note_btn.isEnabled()
        review._save_note()
        qapp.processEvents()
        after_note = store.load_snapshot()
        doc = after_note.documenti[0]
        assert doc.note_manoscritte == "Nota manoscritta: digiuno da 8 ore."
        assert review._current_result_id == current_id
        assert "Nota manoscritta salvata" in review.notes_status.text()
        assert {c.campo for c in after_note.correzioni} == {"Valore", "Stato verifica", "Note manoscritte"}
    finally:
        _close_window(qapp, window)


def test_gui_import_worker_and_duplicate_detection(qapp, samples, tmp_path):
    from medical_ocr.ui.main_window import MainWindow

    sample_dir, _manifest = samples
    store = ArchiveStore.create_archive(tmp_path / "archivio_import_ui")
    window = MainWindow(store, AppConfig(archive_path=str(store.path)))
    window.show()
    window._navigate(1)
    qapp.processEvents()
    page = window.import_page
    try:
        source = sample_dir / "Referto_Emocromo_Rossi_scansionato.pdf"
        page._add_paths([str(source)])
        qapp.processEvents()
        assert page.file_list.count() == 1
        assert page.start_btn.isEnabled()
        page._start_import()
        qapp.processEvents()
        # Durante l'importazione i controlli di modifica coda sono disabilitati.
        assert page.is_importing
        assert not page.select_btn.isEnabled()
        assert page.cancel_btn.isEnabled()
        assert _wait_until(
            qapp,
            lambda: (not page.is_importing) and page.worker is None and page._summary is not None,
            timeout=120.0,
        ), "Importazione OCR non terminata entro il tempo massimo"
        summary = page._summary
        assert summary["importati"] == 1
        assert summary["duplicati"] == 0
        assert summary["errori"] == 0
        assert summary["ultimo_documento"]
        assert "Importazione completata" in page.progress_label.text()
        assert page.review_btn.isVisible()
        assert "IMPORTATO" in page.log.toPlainText()
        assert page.file_list.count() == 0
        assert page.start_btn.isEnabled() is False
        qapp.processEvents()

        snapshot = store.load_snapshot()
        assert len(snapshot.documenti) == 1
        assert len(snapshot.risultati) == 17
        assert snapshot.documenti[0].data_documento == "2026-03-15"
        assert window.archive_page.table.rowCount() == 17
        assert window.review_page.doc_combo.count() == 1
        assert window.review_page.viewer.page_count == 2
        backups_after_first = len(store.list_backups())

        # Apertura del documento importato dalla schermata di verifica.
        page.review_btn.click()
        qapp.processEvents()
        assert window.stack.currentIndex() == 2
        assert window.review_page.results_table.rowCount() == 17
        window._navigate(1)
        qapp.processEvents()

        # Lo stesso PDF viene riconosciuto come duplicato senza nuova OCR.
        page._add_paths([str(source)])
        qapp.processEvents()
        page._start_import()
        qapp.processEvents()
        assert _wait_until(
            qapp,
            lambda: (not page.is_importing) and page.worker is None and page._summary is not None,
            timeout=30.0,
        )
        duplicate_summary = page._summary
        assert duplicate_summary["importati"] == 0
        assert duplicate_summary["duplicati"] == 1
        assert duplicate_summary["errori"] == 0
        assert "DUPLICATO" in page.log.toPlainText()
        assert len(store.load_snapshot().documenti) == 1
        assert len(store.load_snapshot().risultati) == 17
        assert len(store.list_backups()) == backups_after_first
        assert page.file_list.count() == 0
    finally:
        _close_window(qapp, window)


def test_gui_backup_page_actions(qapp, seeded):
    from medical_ocr.ui.main_window import MainWindow

    store, _ = seeded
    window = MainWindow(store, AppConfig(archive_path=str(store.path)))
    window.show()
    window._navigate(3)
    qapp.processEvents()
    page = window.backup_page
    try:
        before = len(store.list_backups())
        page._create_backup()
        qapp.processEvents()
        assert len(store.list_backups()) == before + 1
        assert "Backup manuale creato" in page.action_status.text()
        assert page.stat_backups.text() == str(before + 1)
        page._verify_integrity()
        qapp.processEvents()
        assert page.integrity_log.isVisible()
        assert "ARCHIVIO INTEGRO" in page.integrity_log.toPlainText()
        assert "superato" in page.action_status.text()
    finally:
        _close_window(qapp, window)


def test_manual_result_dialog_validates_and_normalizes_date(qapp):
    from medical_ocr.ui.dialogs import ManualResultDialog

    dialog = ManualResultDialog(pagina=2, numero_pagine=2, data="2026-03-15")
    dialog.esame_edit.setText("Esame manuale")
    dialog.valore_edit.setText("10")
    dialog.unita_edit.setText("U/L")
    dialog.intervallo_edit.setText("< 40")
    dialog.data_edit.setText("16/03/2026")
    dialog.note_edit.setText("trascritto a mano")
    dialog._on_add()
    values = dialog.values()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert values == {
        "esame": "Esame manuale",
        "valore": "10",
        "unita": "U/L",
        "intervallo": "< 40",
        "data": "2026-03-16",
        "pagina": 2,
        "stato_verifica": "Da verificare",
        "note": "trascritto a mano",
    }
    dialog.deleteLater()
    qapp.processEvents()


def test_setup_dialog_first_run_creates_and_reopens_archive(qapp, tmp_path, monkeypatch):
    from medical_ocr.config import load_config
    from medical_ocr.ui.setup_dialog import SetupDialog

    monkeypatch.setenv("MEDICAL_OCR_CONFIG_DIR", str(tmp_path / "config_primo_avvio"))
    assert load_config() is None

    dialog = SetupDialog()
    folder = tmp_path / "nuovo_archivio"
    dialog.folder_edit.setText(str(folder))
    dialog._create_archive()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert dialog.store is not None and dialog.config is not None
    assert dialog.store.path == (folder / "MedicalOCR_Archivio.xlsx").resolve()
    assert dialog.store.path.is_file()
    saved = load_config()
    assert saved is not None
    assert saved.archive_path == str(dialog.store.path)
    assert (dialog.store.pdf_dir).is_dir() and (dialog.store.backup_dir).is_dir()
    created_path = dialog.store.path
    dialog.deleteLater()

    # Una finestra successiva riapre lo stesso file, senza crearne un altro.
    reopen = SetupDialog(
        "Archivio configurato non trovato (test).",
        suggested_archive_path=created_path,
    )
    assert reopen.file_edit.text() == str(created_path)
    reopen._open_archive()
    assert reopen.result() == reopen.DialogCode.Accepted
    assert reopen.store is not None and reopen.store.path == created_path
    assert load_config().archive_path == str(created_path)
    reopen.deleteLater()
    qapp.processEvents()


def test_review_dirty_guard_does_not_lose_or_silently_discard_edits(qapp, seeded):
    from medical_ocr.ui.main_window import MainWindow

    store, _ = seeded
    window = MainWindow(store, AppConfig(archive_path=str(store.path)))
    window.show()
    window._navigate(2)
    qapp.processEvents()
    review = window.review_page
    try:
        original_id = review._current_result_id
        assert original_id
        review.valore_edit.setText("99,9")
        qapp.processEvents()
        assert review.is_dirty

        # L'utente rifiuta di perdere le modifiche: selezione e testo restano.
        review._confirm_discard = lambda _action: False
        review.results_table.selectRow(1)
        qapp.processEvents()
        assert review._current_result_id == original_id
        assert review.valore_edit.text() == "99,9"
        selected = review.results_table.selectionModel().selectedRows()
        assert selected and selected[0].row() == 0
        assert review.is_dirty

        # L'utente accetta di scartarle: si passa al risultato successivo.
        review._confirm_discard = lambda _action: True
        review.results_table.selectRow(1)
        qapp.processEvents()
        assert review._current_result_id != original_id
        assert review.valore_edit.text() == "4,85"
        assert not review.is_dirty
        assert store.load_snapshot().risultati[0].valore == "14,2"
    finally:
        review._confirm_discard = lambda _action: True
        _close_window(qapp, window)
