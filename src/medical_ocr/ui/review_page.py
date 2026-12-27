"""Schermata di verifica: PDF originale a sinistra, dati OCR e correzioni a destra."""

from __future__ import annotations

import html

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..constants import (
    ORIGINE_MANUALE,
    STATO_DA_VERIFICARE,
    STATO_VERIFICATO,
    VALID_STATI,
)
from ..excel_store import ArchiveError, ArchiveStore
from ..models import ArchiveSnapshot, DocumentRecord, ResultRecord
from .dialogs import ManualResultDialog
from .pdf_viewer import PdfViewer
from .theme import STATUS_FOREGROUNDS, make_table, status_background
from .utils import display, format_confidence


class ReviewPage(QWidget):
    data_changed = Signal(str)

    RESULT_HEADERS = ["Stato", "Esame", "Valore", "Unità", "Intervallo", "Pag."]

    def __init__(self, store: ArchiveStore, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self._snapshot: ArchiveSnapshot | None = None
        self._documents_by_id: dict[str, DocumentRecord] = {}
        self._results_by_id: dict[str, ResultRecord] = {}
        self._current_doc_id = ""
        self._current_result_id = ""
        self._row_by_result: dict[str, int] = {}
        self._form_loading = False
        self._dirty = False
        self._pending_external_refresh = False
        self._build_ui()
        self.reload_documents()

    # ------------------------------------------------------------------
    # Costruzione interfaccia
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(12)

        title = QLabel("Verifica e correzione")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Confronta il PDF originale con i dati estratti, correggi gli errori OCR e "
            "indica lo stato di verifica. Ogni salvataggio crea prima un backup."
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        doc_card = QFrame()
        doc_card.setObjectName("card")
        doc_layout = QHBoxLayout(doc_card)
        doc_layout.setContentsMargins(12, 8, 12, 8)
        doc_layout.setSpacing(9)
        doc_label = QLabel("Documento")
        doc_label.setObjectName("smallMuted")
        doc_layout.addWidget(doc_label)
        self.doc_combo = QComboBox()
        self.doc_combo.setMinimumWidth(300)
        self.doc_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.doc_combo.currentIndexChanged.connect(self._on_doc_combo_changed)
        doc_layout.addWidget(self.doc_combo, 1)
        self.doc_meta = QLabel("")
        self.doc_meta.setObjectName("smallMuted")
        self.doc_meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        doc_layout.addWidget(self.doc_meta)
        refresh_btn = QPushButton("Aggiorna")
        refresh_btn.setObjectName("secondaryButton")
        refresh_btn.setProperty("class", "small")
        refresh_btn.setStyleSheet("padding: 6px 10px; font-size: 9pt;")
        refresh_btn.setToolTip("Ricarica l'archivio e il PDF dal disco")
        refresh_btn.clicked.connect(self._manual_refresh)
        doc_layout.addWidget(refresh_btn)
        root.addWidget(doc_card)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.viewer = PdfViewer()
        self.viewer.page_changed.connect(self._on_pdf_page_changed)
        left_layout.addWidget(self.viewer)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_results_tab(), "Risultati e correzione")
        self.tabs.addTab(self._build_ocr_tab(), "Testo OCR")
        self.tabs.addTab(self._build_notes_tab(), "Nota manoscritta")
        right_layout.addWidget(self.tabs)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        splitter.setSizes([520, 650])
        root.addWidget(splitter, 1)

    def _build_results_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        self.results_table = QTableWidget(0, len(self.RESULT_HEADERS))
        self.results_table.setHorizontalHeaderLabels(self.RESULT_HEADERS)
        make_table(self.results_table)
        self.results_table.setMinimumHeight(130)
        self.results_table.setMaximumHeight(215)
        header = self.results_table.horizontalHeader()
        header.setMinimumSectionSize(38)
        for col, width in {0: 118, 2: 82, 3: 72, 4: 132, 5: 42}.items():
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.results_table.setColumnWidth(col, width)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.results_table.itemSelectionChanged.connect(self._on_result_selection_changed)
        layout.addWidget(self.results_table)

        self.results_hint = QLabel(
            "Nessun risultato strutturato per questo documento. "
            "Puoi aggiungere un risultato manuale leggendo il PDF."
        )
        self.results_hint.setObjectName("muted")
        self.results_hint.setWordWrap(True)
        self.results_hint.setVisible(False)
        layout.addWidget(self.results_hint)

        self.fields_box = QGroupBox("Dettaglio risultato")
        grid = QGridLayout(self.fields_box)
        grid.setContentsMargins(12, 16, 12, 10)
        grid.setHorizontalSpacing(9)
        grid.setVerticalSpacing(7)
        grid.setColumnMinimumWidth(0, 48)
        grid.setColumnMinimumWidth(2, 56)

        self.esame_edit = QLineEdit()
        self.valore_edit = QLineEdit()
        self.unita_edit = QLineEdit()
        self.intervallo_edit = QLineEdit()
        self.data_edit = QLineEdit()
        self.data_edit.setPlaceholderText("AAAA-MM-GG o GG/MM/AAAA")
        self.data_edit.setToolTip("Le date vengono salvate in formato AAAA-MM-GG.")
        self.stato_combo = QComboBox()
        for status in VALID_STATI:
            self.stato_combo.addItem(status, status)
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("Nota facoltativa sul risultato")

        grid.addWidget(QLabel("Esame"), 0, 0)
        grid.addWidget(self.esame_edit, 0, 1, 1, 3)
        grid.addWidget(QLabel("Valore"), 1, 0)
        grid.addWidget(self.valore_edit, 1, 1)
        grid.addWidget(QLabel("Unità"), 1, 2)
        grid.addWidget(self.unita_edit, 1, 3)
        grid.addWidget(QLabel("Intervallo"), 2, 0)
        grid.addWidget(self.intervallo_edit, 2, 1)
        grid.addWidget(QLabel("Data"), 2, 2)
        grid.addWidget(self.data_edit, 2, 3)
        grid.addWidget(QLabel("Stato"), 3, 0)
        grid.addWidget(self.stato_combo, 3, 1)
        grid.addWidget(QLabel("Note"), 3, 2)
        grid.addWidget(self.note_edit, 3, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        self.original_label = QLabel("Seleziona un risultato per vedere i dati OCR originali.")
        self.original_label.setObjectName("smallMuted")
        self.original_label.setWordWrap(True)
        self.original_label.setTextFormat(Qt.TextFormat.RichText)
        self.original_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.addWidget(self.original_label, 4, 0, 1, 4)
        layout.addWidget(self.fields_box)

        for widget in (
            self.esame_edit,
            self.valore_edit,
            self.unita_edit,
            self.intervallo_edit,
            self.data_edit,
            self.note_edit,
        ):
            widget.textChanged.connect(self._on_form_changed)
        self.stato_combo.currentIndexChanged.connect(self._on_form_changed)

        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        self.save_btn = QPushButton("Salva correzione")
        self.save_btn.setObjectName("primaryButton")
        self.save_btn.clicked.connect(self._save_current)
        buttons.addWidget(self.save_btn)
        self.verify_btn = QPushButton("Segna come verificato")
        self.verify_btn.setObjectName("secondaryButton")
        self.verify_btn.clicked.connect(self._mark_verified)
        buttons.addWidget(self.verify_btn)
        self.add_manual_btn = QPushButton("Aggiungi risultato manuale")
        self.add_manual_btn.setObjectName("secondaryButton")
        self.add_manual_btn.clicked.connect(self._add_manual_result)
        buttons.addWidget(self.add_manual_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.form_status = QLabel("")
        self.form_status.setWordWrap(True)
        self.form_status.setStyleSheet("color: #64748B;")
        layout.addWidget(self.form_status)
        layout.addStretch(1)
        return tab

    def _build_ocr_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        intro_row = QHBoxLayout()
        intro = QLabel(
            "Testo OCR originale della pagina, conservato nell'archivio e non modificabile. "
            "Usalo come riferimento durante la correzione."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        intro_row.addWidget(intro, 1)
        self.ocr_page_label = QLabel("")
        self.ocr_page_label.setObjectName("smallMuted")
        intro_row.addWidget(self.ocr_page_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(intro_row)
        self.ocr_text = QPlainTextEdit()
        self.ocr_text.setReadOnly(True)
        self.ocr_text.setPlaceholderText("Nessun testo OCR disponibile per questa pagina.")
        fixed_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed_font.setPointSize(9)
        self.ocr_text.setFont(fixed_font)
        layout.addWidget(self.ocr_text, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.copy_ocr_btn = QPushButton("Copia testo OCR")
        self.copy_ocr_btn.setObjectName("secondaryButton")
        self.copy_ocr_btn.clicked.connect(self._copy_ocr)
        bottom.addWidget(self.copy_ocr_btn)
        layout.addLayout(bottom)
        return tab

    def _build_notes_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        intro = QLabel(
            "Le annotazioni manoscritte possono essere mostrate nel PDF e trascritte qui manualmente. "
            "Il testo viene salvato nel foglio DOCUMENTI dell'archivio, con lo storico delle modifiche."
        )
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText(
            "Trascrivi qui note, commenti o annotazioni manoscritte presenti nel documento…"
        )
        self.notes_edit.textChanged.connect(self._on_form_changed)
        layout.addWidget(self.notes_edit, 1)
        bottom = QHBoxLayout()
        self.notes_status = QLabel("")
        self.notes_status.setWordWrap(True)
        self.notes_status.setStyleSheet("color: #64748B;")
        bottom.addWidget(self.notes_status, 1)
        self.save_note_btn = QPushButton("Salva nota manoscritta")
        self.save_note_btn.setObjectName("primaryButton")
        self.save_note_btn.clicked.connect(self._save_note)
        bottom.addWidget(self.save_note_btn)
        layout.addLayout(bottom)
        return tab

    # ------------------------------------------------------------------
    # Caricamento dati
    # ------------------------------------------------------------------
    @property
    def is_dirty(self) -> bool:
        return self._dirty

    @property
    def current_document(self) -> DocumentRecord | None:
        return self._documents_by_id.get(self._current_doc_id)

    @property
    def current_result(self) -> ResultRecord | None:
        return self._results_by_id.get(self._current_result_id)

    def _set_status(self, label: QLabel, text: str, kind: str = "muted") -> None:
        colors = {
            "muted": "#64748B",
            "success": "#166534",
            "error": "#B91C1C",
            "warning": "#92400E",
        }
        label.setText(text)
        label.setStyleSheet(f"color: {colors.get(kind, colors['muted'])};")

    def _apply_snapshot(self, snapshot: ArchiveSnapshot) -> None:
        self._snapshot = snapshot
        self._documents_by_id = snapshot.documenti_per_id()
        self._results_by_id = {r.id_risultato: r for r in snapshot.risultati}

    def reload_documents(self) -> None:
        """Ricarica l'archivio; se ci sono modifiche non salvate non le perde."""

        if self._dirty:
            self._pending_external_refresh = True
            return
        self._reload_with_selection(self._current_doc_id, self._current_result_id)

    def _manual_refresh(self) -> None:
        if self._dirty and not self._confirm_discard("Ricaricando l'archivio"):
            return
        self._pending_external_refresh = False
        self._reload_with_selection(self._current_doc_id, self._current_result_id)

    def _reload_with_selection(
        self,
        doc_id: str | None,
        result_id: str | None,
        *,
        notice: str = "",
        notice_kind: str = "success",
        notice_where: str = "form",
    ) -> bool:
        try:
            snapshot = self.store.load_snapshot()
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return False
        self._apply_snapshot(snapshot)
        if result_id and result_id in self._results_by_id and doc_id is None:
            doc_id = self._results_by_id[result_id].id_documento
        if doc_id not in self._documents_by_id:
            doc_id = None
        if doc_id is None:
            # Se il documento richiesto non esiste più (es. ripristino backup),
            # si conserva quello corrente se valido, altrimenti si sceglie il
            # documento importato più di recente.
            if self._current_doc_id in self._documents_by_id:
                doc_id = self._current_doc_id
            elif snapshot.documenti:
                newest = max(
                    snapshot.documenti,
                    key=lambda d: (d.data_importazione or "", d.id_documento),
                )
                doc_id = newest.id_documento
        self._populate_doc_combo(doc_id)
        self._pending_external_refresh = False
        if doc_id is None:
            self._clear_view(
                "Nessun documento nell'archivio.\nImporta un PDF dalla sezione «Importa PDF»."
            )
            return True
        self._current_doc_id = doc_id
        self._load_document(doc_id, result_id)
        if notice:
            if notice_where == "notes":
                self._set_status(self.notes_status, notice, notice_kind)
            else:
                self._set_status(self.form_status, notice, notice_kind)
        return True

    def _populate_doc_combo(self, selected_doc_id: str | None) -> None:
        assert self._snapshot is not None
        blocker = QSignalBlocker(self.doc_combo)
        self.doc_combo.clear()
        if not self._snapshot.documenti:
            self.doc_combo.addItem("Nessun documento importato", None)
            self.doc_combo.setEnabled(False)
            del blocker
            return
        self.doc_combo.setEnabled(True)
        docs = sorted(
            self._snapshot.documenti,
            key=lambda d: (d.data_importazione or "", d.id_documento),
            reverse=True,
        )
        for doc in docs:
            count = sum(1 for r in self._snapshot.risultati if r.id_documento == doc.id_documento)
            date_label = doc.data_documento or "data n.d."
            self.doc_combo.addItem(
                f"{doc.nome_file}  •  {date_label}  •  {count} risultati", doc.id_documento
            )
            self.doc_combo.setItemData(
                self.doc_combo.count() - 1,
                f"{doc.nome_file}\nImportato: {doc.data_importazione}\nPercorso: {doc.percorso_pdf_archivio}",
                Qt.ItemDataRole.ToolTipRole,
            )
        idx = self.doc_combo.findData(selected_doc_id)
        self.doc_combo.setCurrentIndex(idx if idx >= 0 else 0)
        del blocker

    def _load_document(self, doc_id: str, result_id: str | None) -> None:
        assert self._snapshot is not None
        doc = self._documents_by_id.get(doc_id)
        if doc is None:
            self._clear_view("Documento non trovato nell'archivio.")
            return
        self._current_doc_id = doc_id
        self._current_result_id = ""
        idx = self.doc_combo.findData(doc_id)
        if idx >= 0:
            with QSignalBlocker(self.doc_combo):
                self.doc_combo.setCurrentIndex(idx)

        documents_results = [r for r in self._snapshot.risultati if r.id_documento == doc_id]
        self._populate_results_table(documents_results)
        verified = sum(1 for r in documents_results if r.stato_verifica == STATO_VERIFICATO)
        meta = (
            f"{doc.numero_pagine} pagin{'a' if doc.numero_pagine == 1 else 'e'}  •  "
            f"{len(documents_results)} risultat{'o' if len(documents_results) == 1 else 'i'}  •  "
            f"{verified} verificat{'o' if verified == 1 else 'i'}"
        )
        self.doc_meta.setText(meta)
        self.doc_meta.setToolTip(
            f"File: {doc.nome_file}\nData documento: {doc.data_documento or 'n.d.'}\n"
            f"Importato: {doc.data_importazione}"
        )

        with QSignalBlocker(self.notes_edit):
            self.notes_edit.setPlainText(doc.note_manoscritte or "")
        self.notes_edit.setEnabled(True)
        self.notes_edit.setPlaceholderText(
            "Trascrivi qui note, commenti o annotazioni manoscritte presenti nel documento…"
        )
        self._set_status(self.notes_status, "")
        self._set_status(self.form_status, "")

        pdf_ok = self.viewer.load_pdf(self.store.pdf_path(doc.percorso_pdf_archivio))
        self.add_manual_btn.setEnabled(True)
        self.results_hint.setVisible(not documents_results)

        chosen: ResultRecord | None = None
        if result_id and result_id in self._results_by_id:
            candidate = self._results_by_id[result_id]
            if candidate.id_documento == doc_id:
                chosen = candidate
        if chosen is None and documents_results:
            chosen = documents_results[0]

        if chosen is not None:
            self._select_row(chosen.id_risultato)
            self._load_form(chosen.id_risultato)
            can_show_page = pdf_ok and self.viewer.go_to_page(chosen.pagina)
            if not can_show_page:
                self._update_ocr_text(chosen.pagina)
        else:
            self._clear_form()
            page = 1 if pdf_ok else 1
            if pdf_ok:
                self.viewer.go_to_page(1)
            self._update_ocr_text(page)
        self._dirty = False
        self._pending_external_refresh = False
        self._update_save_buttons()

    def _populate_results_table(self, results: list[ResultRecord]) -> None:
        self._row_by_result = {}
        table = self.results_table
        table.blockSignals(True)
        table.clearContents()
        table.setRowCount(len(results))
        bold = QFont()
        bold.setBold(True)
        for row, result in enumerate(results):
            values = [
                result.stato_verifica,
                display(result.esame),
                display(result.valore),
                display(result.unita),
                display(result.intervallo),
                str(result.pagina),
            ]
            bg = status_background(result.stato_verifica)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setBackground(bg)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, result.id_risultato)
                    item.setForeground(
                        STATUS_FOREGROUNDS.get(result.stato_verifica, item.foreground())
                    )
                    item.setFont(bold)
                    item.setToolTip(
                        f"ID risultato: {result.id_risultato}\n"
                        f"Origine: {result.origine or 'n.d.'}\n"
                        f"Confidenza OCR: {format_confidence(result.confidenza_ocr)}\n"
                        f"Corretto manualmente: {result.corretto_manualmente}\n"
                        f"Riga OCR: {result.riga_ocr or '—'}"
                    )
                table.setItem(row, col, item)
            table.setRowHeight(row, 32)
            self._row_by_result[result.id_risultato] = row
        table.clearSelection()
        table.blockSignals(False)

    def _select_row(self, result_id: str) -> None:
        row = self._row_by_result.get(result_id)
        if row is None:
            return
        self.results_table.blockSignals(True)
        self.results_table.selectRow(row)
        item = self.results_table.item(row, 0)
        if item is not None:
            self.results_table.scrollToItem(item)
        self.results_table.blockSignals(False)

    def _clear_view(self, message: str) -> None:
        self._current_doc_id = ""
        self._current_result_id = ""
        self._row_by_result = {}
        self._populate_results_table([])
        self.doc_meta.setText("")
        self.results_hint.setVisible(False)
        self.viewer.close_document(show_message=False)
        self.viewer.show_message(message)
        self.ocr_text.clear()
        self.ocr_page_label.setText("")
        with QSignalBlocker(self.notes_edit), QSignalBlocker(self.doc_combo):
            self.notes_edit.clear()
            self.notes_edit.setEnabled(False)
            if self.doc_combo.count() == 0:
                self.doc_combo.addItem("Nessun documento importato", None)
                self.doc_combo.setEnabled(False)
        self._clear_form()
        self.add_manual_btn.setEnabled(False)
        self._dirty = False
        self._update_save_buttons()

    def _show_error(self, message: str) -> None:
        self._snapshot = None
        self._documents_by_id = {}
        self._results_by_id = {}
        with QSignalBlocker(self.doc_combo):
            self.doc_combo.clear()
            self.doc_combo.addItem("Archivio non leggibile", None)
            self.doc_combo.setEnabled(False)
        self._clear_view(f"Impossibile leggere l'archivio:\n{message}")

    # ------------------------------------------------------------------
    # Form risultato
    # ------------------------------------------------------------------
    def _result_field_widgets(self) -> dict[str, QLineEdit]:
        return {
            "esame": self.esame_edit,
            "valore": self.valore_edit,
            "unita": self.unita_edit,
            "intervallo": self.intervallo_edit,
            "data": self.data_edit,
            "note": self.note_edit,
        }

    def _load_form(self, result_id: str) -> None:
        result = self._results_by_id.get(result_id)
        if result is None:
            self._clear_form()
            return
        self._form_loading = True
        try:
            self._current_result_id = result_id
            for field, widget in self._result_field_widgets().items():
                widget.setText(getattr(result, field) or "")
            idx = self.stato_combo.findData(result.stato_verifica)
            self.stato_combo.setCurrentIndex(idx if idx >= 0 else 0)

            if result.origine == ORIGINE_MANUALE or not any(
                [
                    result.esame_ocr,
                    result.valore_ocr,
                    result.unita_ocr,
                    result.intervallo_ocr,
                    result.data_ocr,
                ]
            ):
                originals = (
                    "Risultato inserito manualmente: non esiste un valore OCR originale. "
                    "Il contenuto resta modificabile e tracciato nelle correzioni."
                )
            else:
                parts = [
                    f"Esame: {html.escape(result.esame_ocr or '—')}",
                    f"Valore: {html.escape(result.valore_ocr or '—')}",
                    f"Unità: {html.escape(result.unita_ocr or '—')}",
                    f"Intervallo: {html.escape(result.intervallo_ocr or '—')}",
                    f"Data: {html.escape(result.data_ocr or '—')}",
                ]
                prefix = (
                    "<b>Dati OCR originali</b>"
                    + (" • corretti manualmente" if result.corretto_manualmente == "SI" else "")
                    + "<br>"
                )
                originals = prefix + " · ".join(parts)
                if result.riga_ocr:
                    row_text = result.riga_ocr
                    if len(row_text) > 260:
                        row_text = row_text[:257] + "…"
                    originals += f"<br><i>Riga OCR:</i> {html.escape(row_text)}"
            self.original_label.setText(originals)
            self.original_label.setToolTip(
                f"Confidenza OCR: {format_confidence(result.confidenza_ocr)}\n"
                f"Origine: {result.origine or 'n.d.'}\n"
                f"Riga OCR completa: {result.riga_ocr or '—'}"
            )
            self.fields_box.setEnabled(True)
        finally:
            self._form_loading = False
        self._set_status(self.form_status, "")
        self._update_save_buttons()

    def _clear_form(self) -> None:
        self._form_loading = True
        try:
            self._current_result_id = ""
            for widget in self._result_field_widgets().values():
                widget.clear()
            self.stato_combo.setCurrentIndex(0)
            self.original_label.setText(
                "Seleziona un risultato nella tabella per vedere i dati OCR originali."
            )
            self.original_label.setToolTip("")
            self.fields_box.setEnabled(False)
        finally:
            self._form_loading = False
        self._set_status(self.form_status, "")
        self._update_save_buttons()

    def _form_changes(self) -> dict[str, str]:
        current = self.current_result
        if current is None:
            return {}
        changes: dict[str, str] = {}
        for field, widget in self._result_field_widgets().items():
            new_value = widget.text().strip()
            old_value = (getattr(current, field) or "").strip()
            if new_value != old_value:
                changes[field] = new_value
        new_status = str(self.stato_combo.currentData() or "")
        if new_status and new_status != current.stato_verifica:
            changes["stato_verifica"] = new_status
        return changes

    def _note_changed(self) -> bool:
        doc = self.current_document
        if doc is None:
            return False
        return self.notes_edit.toPlainText().strip() != (doc.note_manoscritte or "").strip()

    def _update_save_buttons(self) -> None:
        current = self.current_result
        doc = self.current_document
        form_dirty = bool(current) and bool(self._form_changes())
        note_dirty = bool(doc) and self._note_changed()
        self._dirty = form_dirty or note_dirty
        self.save_btn.setEnabled(form_dirty)
        self.verify_btn.setEnabled(
            bool(current)
            and (self.stato_combo.currentData() != STATO_VERIFICATO or form_dirty)
        )
        self.save_note_btn.setEnabled(note_dirty)
        self.add_manual_btn.setEnabled(bool(doc))
        self.notes_edit.setEnabled(bool(doc))

    def _on_form_changed(self, *_args) -> None:
        if self._form_loading:
            return
        self._update_save_buttons()
        # Un nuovo input rende obsoleto l'eventuale messaggio precedente.
        if self.form_status.text() and not self.form_status.text().startswith("Salvataggio"):
            self._set_status(self.form_status, "")

    def _confirm_discard(self, action: str) -> bool:
        if not self._dirty:
            return True
        answer = QMessageBox.question(
            self,
            "Modifiche non salvate",
            f"{action}, le modifiche non salvate andranno perse.\n\nVuoi continuare?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._dirty = False
            return True
        return False

    def confirm_discard_for_external_change(self, reason: str) -> bool:
        """Usato prima di un ripristino backup che ricarica l'archivio."""

        return self._confirm_discard(reason)

    # ------------------------------------------------------------------
    # Eventi selezione / navigazione
    # ------------------------------------------------------------------
    def _on_doc_combo_changed(self, *_args) -> None:
        if self._form_loading:
            return
        new_doc_id = self.doc_combo.currentData()
        if not new_doc_id or str(new_doc_id) == self._current_doc_id:
            return
        if self._dirty and not self._confirm_discard("Stai cambiando documento"):
            with QSignalBlocker(self.doc_combo):
                idx = self.doc_combo.findData(self._current_doc_id)
                if idx >= 0:
                    self.doc_combo.setCurrentIndex(idx)
            return
        self._pending_external_refresh = False
        self._reload_with_selection(str(new_doc_id), None)

    def _on_result_selection_changed(self) -> None:
        if self._form_loading:
            return
        rows = self.results_table.selectionModel().selectedRows()
        if not rows:
            return
        item = self.results_table.item(rows[0].row(), 0)
        if item is None:
            return
        new_result_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not new_result_id or new_result_id == self._current_result_id:
            return
        if self._dirty and not self._confirm_discard("Stai passando a un altro risultato"):
            if self._current_result_id:
                self._select_row(self._current_result_id)
            return
        self._load_form(new_result_id)
        result = self.current_result
        if result is not None:
            if not self.viewer.go_to_page(result.pagina):
                self._update_ocr_text(result.pagina)

    def _on_pdf_page_changed(self, page: int) -> None:
        self._update_ocr_text(page)

    def _update_ocr_text(self, page: int) -> None:
        if self._snapshot is None or not self._current_doc_id:
            self.ocr_text.clear()
            self.ocr_page_label.setText("")
            return
        text = self._snapshot.testo_pagina(self._current_doc_id, page)
        self.ocr_page_label.setText(f"Pagina {page}")
        if text:
            self.ocr_text.setPlainText(text)
        else:
            self.ocr_text.setPlainText(
                "Nessun testo OCR salvato per questa pagina.\n"
                "Se il PDF è presente, puoi comunque leggerlo nell'anteprima e inserire "
                "eventuali risultati manualmente."
            )

    def _copy_ocr(self) -> None:
        text = self.ocr_text.toPlainText()
        if text:
            from PySide6.QtWidgets import QApplication

            QApplication.clipboard().setText(text)
            self._set_status(self.form_status, "Testo OCR copiato negli appunti.", "success")

    # ------------------------------------------------------------------
    # Salvataggi
    # ------------------------------------------------------------------
    def _save_current(self) -> None:
        current = self.current_result
        if current is None:
            return
        changes = self._form_changes()
        if not changes:
            self._set_status(self.form_status, "Nessuna modifica da salvare.", "muted")
            return
        doc_id = current.id_documento
        result_id = current.id_risultato
        try:
            self.store.update_result(
                result_id,
                changes,
                nota="Correzione dalla schermata di verifica",
            )
        except ValueError as exc:
            self._set_status(self.form_status, f"Salvataggio non riuscito: {exc}", "error")
            return
        except ArchiveError as exc:
            self._set_status(self.form_status, f"Salvataggio non riuscito: {exc}", "error")
            QMessageBox.warning(self, "Salvataggio non riuscito", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._set_status(
                self.form_status,
                f"Salvataggio non riuscito: {exc}",
                "error",
            )
            return
        self._dirty = False
        self._reload_with_selection(
            doc_id,
            result_id,
            notice="Correzione salvata. Backup creato automaticamente nell'archivio.",
            notice_kind="success",
        )
        self.data_changed.emit("review")

    def _mark_verified(self) -> None:
        current = self.current_result
        if current is None:
            return
        idx = self.stato_combo.findData(STATO_VERIFICATO)
        if idx >= 0 and self.stato_combo.currentIndex() != idx:
            self.stato_combo.setCurrentIndex(idx)
        if not self._form_changes():
            self._set_status(self.form_status, "Il risultato è già verificato.", "muted")
            return
        self._save_current()

    def _add_manual_result(self) -> None:
        doc = self.current_document
        if doc is None:
            return
        dialog = ManualResultDialog(
            pagina=self.viewer.current_page or 1,
            numero_pagine=doc.numero_pagine,
            data=doc.data_documento or "",
            parent=self,
        )
        if dialog.exec() != ManualResultDialog.DialogCode.Accepted:
            return
        try:
            new_record = self.store.add_manual_result(
                doc.id_documento,
                dialog.values(),
                nota="Inserimento manuale dalla schermata di verifica",
            )
        except (ValueError, ArchiveError) as exc:
            QMessageBox.warning(self, "Risultato manuale non aggiunto", str(exc))
            return
        self._dirty = False
        self._reload_with_selection(
            doc.id_documento,
            new_record.id_risultato,
            notice="Risultato manuale aggiunto e salvato nell'archivio.",
            notice_kind="success",
        )
        self.data_changed.emit("review")

    def _save_note(self) -> None:
        doc = self.current_document
        if doc is None:
            return
        if not self._note_changed():
            self._set_status(self.notes_status, "Nessuna modifica alla nota manoscritta.", "muted")
            return
        current_result = self._current_result_id or None
        new_text = self.notes_edit.toPlainText().strip()
        try:
            self.store.update_document_notes(doc.id_documento, new_text)
        except (ValueError, ArchiveError) as exc:
            self._set_status(self.notes_status, f"Salvataggio non riuscito: {exc}", "error")
            if isinstance(exc, ArchiveError):
                QMessageBox.warning(self, "Salvataggio non riuscito", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._set_status(self.notes_status, f"Salvataggio non riuscito: {exc}", "error")
            return
        self._dirty = False
        self._reload_with_selection(
            doc.id_documento,
            current_result,
            notice="Nota manoscritta salvata. Backup creato automaticamente.",
            notice_kind="success",
            notice_where="notes",
        )
        self.data_changed.emit("review")

    # ------------------------------------------------------------------
    # API verso MainWindow
    # ------------------------------------------------------------------
    def select_document(self, doc_id: str) -> bool:
        if self._dirty and not self._confirm_discard("Aprendo un altro documento"):
            return False
        self._pending_external_refresh = False
        return self._reload_with_selection(doc_id, None)

    def show_result(self, result_id: str) -> bool:
        if self._dirty and not self._confirm_discard("Aprendo un altro risultato"):
            return False
        self._pending_external_refresh = False
        return self._reload_with_selection(None, result_id)

    def on_shown(self) -> None:
        if self._pending_external_refresh and not self._dirty:
            self._reload_with_selection(self._current_doc_id, self._current_result_id)
