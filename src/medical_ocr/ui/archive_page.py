"""Archivio storico: ricerca, filtri e consultazione dei risultati."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..constants import STATO_DA_CONTROLLARE, STATO_DA_VERIFICARE, STATO_VERIFICATO
from ..excel_store import ArchiveStore
from ..models import ArchiveSnapshot, ResultRecord
from .theme import STATUS_FOREGROUNDS, make_table, status_background
from .utils import display, fold_text, format_confidence


class ArchivePage(QWidget):
    open_requested = Signal(str)  # ID risultato

    HEADERS = [
        "Stato",
        "Esame",
        "Valore",
        "Unità",
        "Intervallo",
        "Data",
        "Documento",
        "Pag.",
        "Conf.",
    ]

    def __init__(self, store: ArchiveStore, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self._snapshot: ArchiveSnapshot | None = None
        self._results_by_id: dict[str, ResultRecord] = {}
        self._docs_by_id = {}
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(14)

        title = QLabel("Archivio storico")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Cerca e consulta tutti i risultati salvati nell'Excel permanente. "
            "Fai doppio clic su una riga per aprire il PDF e correggere i dati."
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        filter_card = QFrame()
        filter_card.setObjectName("card")
        filter_layout = QVBoxLayout(filter_card)
        filter_layout.setContentsMargins(14, 12, 14, 12)
        filter_layout.setSpacing(9)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Cerca esame, valore, unità, documento, note…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filters)
        controls.addWidget(self.search_edit, 2)

        self.status_combo = QComboBox()
        self.status_combo.addItem("Tutti gli stati", None)
        for status in (STATO_DA_VERIFICARE, STATO_DA_CONTROLLARE, STATO_VERIFICATO):
            self.status_combo.addItem(status, status)
        self.status_combo.currentIndexChanged.connect(self._apply_filters)
        controls.addWidget(self.status_combo, 0)

        self.doc_combo = QComboBox()
        self.doc_combo.setMinimumWidth(210)
        self.doc_combo.currentIndexChanged.connect(self._apply_filters)
        controls.addWidget(self.doc_combo, 1)

        reset_btn = QPushButton("Azzera filtri")
        reset_btn.setObjectName("secondaryButton")
        reset_btn.clicked.connect(self._reset_filters)
        controls.addWidget(reset_btn)
        filter_layout.addLayout(controls)

        info_row = QHBoxLayout()
        self.count_label = QLabel("0 risultati")
        self.count_label.setObjectName("sectionTitle")
        info_row.addWidget(self.count_label)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("smallMuted")
        info_row.addWidget(self.summary_label)
        info_row.addStretch(1)
        self.open_btn = QPushButton("Apri e correggi")
        self.open_btn.setObjectName("primaryButton")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_selected)
        info_row.addWidget(self.open_btn)
        filter_layout.addLayout(info_row)
        root.addWidget(filter_card)

        self.stack = QStackedWidget()
        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        make_table(self.table)
        self.table.setObjectName("archiveTable")
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(42)
        widths = {0: 124, 2: 88, 3: 78, 5: 92, 6: 190, 7: 48, 8: 66}
        for col, width in widths.items():
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(col, width)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(lambda _item: self._open_selected())
        self.stack.addWidget(self.table)

        empty = QFrame()
        empty.setObjectName("card")
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(30, 40, 30, 40)
        empty_layout.addStretch(1)
        self.empty_title = QLabel("L'archivio è vuoto")
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_text = QLabel("")
        self.empty_text.setObjectName("muted")
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_text.setWordWrap(True)
        empty_layout.addWidget(self.empty_text)
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)
        root.addWidget(self.stack, 1)

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        try:
            snapshot = self.store.load_snapshot()
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        self._snapshot = snapshot
        self._results_by_id = {r.id_risultato: r for r in snapshot.risultati}
        self._docs_by_id = snapshot.documenti_per_id()
        self._populate_document_filter()

        docs_sorted = sorted(
            snapshot.documenti,
            key=lambda d: (d.data_importazione or "", d.id_documento),
            reverse=True,
        )
        doc_order = {doc.id_documento: idx for idx, doc in enumerate(docs_sorted)}
        indexed = list(enumerate(snapshot.risultati))
        indexed.sort(
            key=lambda pair: (
                doc_order.get(pair[1].id_documento, 10**9),
                pair[0],
            )
        )
        ordered = [result for _, result in indexed]
        self._fill_table(ordered)
        self._apply_filters()

    def _populate_document_filter(self) -> None:
        current = self.doc_combo.currentData()
        snapshot = self._snapshot
        blocker = QSignalBlocker(self.doc_combo)
        self.doc_combo.clear()
        self.doc_combo.addItem("Tutti i documenti", None)
        if snapshot is not None:
            docs = sorted(
                snapshot.documenti,
                key=lambda d: (d.data_importazione or "", d.id_documento),
                reverse=True,
            )
            for doc in docs:
                count = sum(1 for r in snapshot.risultati if r.id_documento == doc.id_documento)
                label = f"{doc.nome_file} • {doc.data_documento or 'data n.d.'} • {count} ris."
                self.doc_combo.addItem(label, doc.id_documento)
        idx = self.doc_combo.findData(current)
        self.doc_combo.setCurrentIndex(idx if idx >= 0 else 0)
        del blocker

    def _fill_table(self, results: list[ResultRecord]) -> None:
        self.table.setUpdatesEnabled(False)
        self.table.clearContents()
        self.table.setRowCount(len(results))
        bold = QFont()
        bold.setBold(True)
        for row, result in enumerate(results):
            values = [
                result.stato_verifica,
                display(result.esame),
                display(result.valore),
                display(result.unita),
                display(result.intervallo),
                display(result.data),
                display(result.documento),
                str(result.pagina),
                format_confidence(result.confidenza_ocr),
            ]
            bg = status_background(result.stato_verifica)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setBackground(bg)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, result.id_risultato)
                    item.setForeground(STATUS_FOREGROUNDS.get(result.stato_verifica, item.foreground()))
                    item.setFont(bold)
                    item.setToolTip(
                        f"ID risultato: {result.id_risultato}\n"
                        f"Origine: {result.origine or 'n.d.'}\n"
                        f"Corretto manualmente: {result.corretto_manualmente}\n"
                        f"Riga OCR: {result.riga_ocr or '—'}"
                    )
                self.table.setItem(row, col, item)
            self.table.setRowHeight(row, 34)
        self.table.setUpdatesEnabled(True)
        self.open_btn.setEnabled(False)

    def _visible_results(self, result: ResultRecord) -> bool:
        status = self.status_combo.currentData()
        if status is not None and result.stato_verifica != status:
            return False
        doc_id = self.doc_combo.currentData()
        if doc_id is not None and result.id_documento != doc_id:
            return False
        query = fold_text(self.search_edit.text().strip())
        if not query:
            return True
        haystack = fold_text(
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
                    result.origine or "",
                ]
            )
        )
        return all(token in haystack for token in query.split())

    def _apply_filters(self, *_args) -> None:
        # Evita che una riga nascosta dai filtri resti selezionata e apribile.
        self.table.clearSelection()
        visible = 0
        visible_records: list[ResultRecord] = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is None:
                continue
            result = self._results_by_id.get(str(item.data(Qt.ItemDataRole.UserRole)))
            show = result is not None and self._visible_results(result)
            self.table.setRowHidden(row, not show)
            if show and result is not None:
                visible += 1
                visible_records.append(result)
        total = len(self._results_by_id)
        self.count_label.setText(
            f"{visible} risultat{'o' if visible == 1 else 'i'}"
            + (f" su {total}" if visible != total else "")
        )
        verified = sum(1 for r in visible_records if r.stato_verifica == STATO_VERIFICATO)
        raw = len(visible_records) - verified
        self.summary_label.setText(
            f"•  {verified} verificati  •  {raw} da verificare o controllare" if visible else ""
        )
        if total == 0:
            self.empty_title.setText("L'archivio è vuoto")
            self.empty_text.setText(
                "Vai nella sezione «Importa PDF» per aggiungere il primo referto. "
                "I risultati estratti compariranno qui e resteranno salvati nell'Excel."
            )
            self.stack.setCurrentIndex(1)
        elif visible == 0:
            self.empty_title.setText("Nessun risultato con questi filtri")
            self.empty_text.setText(
                "Modifica la ricerca o premi «Azzera filtri» per vedere tutti i risultati archiviati."
            )
            self.stack.setCurrentIndex(1)
        else:
            self.stack.setCurrentIndex(0)
        self._on_selection_changed()

    def _reset_filters(self) -> None:
        with QSignalBlocker(self.search_edit), QSignalBlocker(self.status_combo), QSignalBlocker(self.doc_combo):
            self.search_edit.clear()
            self.status_combo.setCurrentIndex(0)
            self.doc_combo.setCurrentIndex(0)
        self._apply_filters()

    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _on_selection_changed(self) -> None:
        has_selection = bool(self.table.selectionModel().selectedRows()) if self.table.selectionModel() else False
        self.open_btn.setEnabled(has_selection)

    def _open_selected(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        item = self.table.item(row, 0)
        if item is None:
            return
        result_id = item.data(Qt.ItemDataRole.UserRole)
        if result_id:
            self.open_requested.emit(str(result_id))

    def _show_error(self, message: str) -> None:
        self._results_by_id = {}
        self.table.setRowCount(0)
        self.count_label.setText("0 risultati")
        self.summary_label.setText("")
        self.empty_title.setText("Impossibile leggere l'archivio")
        self.empty_text.setText(message)
        self.stack.setCurrentIndex(1)
        self.open_btn.setEnabled(False)
