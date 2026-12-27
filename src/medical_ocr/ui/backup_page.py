"""Gestione dell'archivio Excel, dei backup e del ripristino."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..constants import APP_VERSION, STATO_VERIFICATO
from ..excel_store import ArchiveStore
from ..models import ArchiveSnapshot, BackupInfo
from ..path_utils import cloud_provider_for_path, human_size
from .theme import app_icon, make_table, reason_label


class BackupPage(QWidget):
    data_changed = Signal(str)

    BACKUP_HEADERS = ["Data", "Motivo", "Dimensione", "File"]

    def __init__(
        self,
        store: ArchiveStore,
        parent: QWidget | None = None,
        *,
        before_restore: Callable[[], bool] | None = None,
    ):
        super().__init__(parent)
        self.store = store
        self.before_restore = before_restore
        self._backups: list[BackupInfo] = []
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("page")
        root = QVBoxLayout(content)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(12)
        scroll.setWidget(content)

        title = QLabel("Backup e archivio")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Un solo file Excel è il database permanente. Qui controlli integrità, backup e ripristino."
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        self.cloud_banner = QLabel("")
        self.cloud_banner.setObjectName("infoBanner")
        self.cloud_banner.setWordWrap(True)
        self.cloud_banner.setVisible(False)
        root.addWidget(self.cloud_banner)

        archive_card = QFrame()
        archive_card.setObjectName("card")
        archive_layout = QVBoxLayout(archive_card)
        archive_layout.setContentsMargins(16, 13, 16, 13)
        archive_layout.setSpacing(6)
        top_row = QHBoxLayout()
        archive_text = QVBoxLayout()
        archive_text.setSpacing(3)
        caption = QLabel("FILE EXCEL PERMANENTE")
        caption.setObjectName("smallMuted")
        archive_text.addWidget(caption)
        self.path_label = QLabel(str(self.store.path))
        self.path_label.setObjectName("archivePath")
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        archive_text.addWidget(self.path_label)
        self.archive_meta = QLabel("")
        self.archive_meta.setObjectName("smallMuted")
        self.archive_meta.setWordWrap(True)
        archive_text.addWidget(self.archive_meta)
        top_row.addLayout(archive_text, 1)
        open_excel_btn = QPushButton("Apri Excel")
        open_excel_btn.setObjectName("secondaryButton")
        open_excel_btn.clicked.connect(self._open_excel)
        top_row.addWidget(open_excel_btn)
        open_folder_btn = QPushButton("Apri cartella archivio")
        open_folder_btn.setObjectName("secondaryButton")
        open_folder_btn.clicked.connect(self._open_archive_folder)
        top_row.addWidget(open_folder_btn)
        archive_layout.addLayout(top_row)
        root.addWidget(archive_card)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.stat_docs = self._stat_card(stats_row, "Documenti")
        self.stat_results = self._stat_card(stats_row, "Risultati")
        self.stat_pending = self._stat_card(stats_row, "Da verificare")
        self.stat_backups = self._stat_card(stats_row, "Backup disponibili")
        root.addLayout(stats_row)

        actions_card = QFrame()
        actions_card.setObjectName("card")
        actions_layout = QVBoxLayout(actions_card)
        actions_layout.setContentsMargins(16, 13, 16, 13)
        actions_layout.setSpacing(8)
        actions_title = QLabel("Sicurezza dei dati")
        actions_title.setObjectName("sectionTitle")
        actions_layout.addWidget(actions_title)
        actions_desc = QLabel(
            "Prima di ogni importazione, correzione o nota l'app crea e verifica un backup "
            "nella cartella «backup». Vengono conservati gli ultimi 40 backup automatici; "
            "i backup manuali non vengono eliminati."
        )
        actions_desc.setObjectName("smallMuted")
        actions_desc.setWordWrap(True)
        actions_layout.addWidget(actions_desc)
        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.backup_btn = QPushButton("Crea backup adesso")
        self.backup_btn.setObjectName("primaryButton")
        self.backup_btn.clicked.connect(self._create_backup)
        actions_row.addWidget(self.backup_btn)
        verify_btn = QPushButton("Verifica integrità")
        verify_btn.setObjectName("secondaryButton")
        verify_btn.clicked.connect(self._verify_integrity)
        actions_row.addWidget(verify_btn)
        open_backups_btn = QPushButton("Apri cartella backup")
        open_backups_btn.setObjectName("secondaryButton")
        open_backups_btn.clicked.connect(self._open_backup_folder)
        actions_row.addWidget(open_backups_btn)
        actions_row.addStretch(1)
        actions_layout.addLayout(actions_row)
        self.action_status = QLabel("")
        self.action_status.setWordWrap(True)
        self.action_status.setStyleSheet("color: #64748B;")
        actions_layout.addWidget(self.action_status)
        root.addWidget(actions_card)

        self.integrity_log = QPlainTextEdit()
        self.integrity_log.setReadOnly(True)
        self.integrity_log.setVisible(False)
        self.integrity_log.setMinimumHeight(110)
        self.integrity_log.setMaximumHeight(170)
        self.integrity_log.setPlaceholderText("L'esito del controllo di integrità comparirà qui.")
        root.addWidget(self.integrity_log)

        backups_card = QFrame()
        backups_card.setObjectName("card")
        backups_layout = QVBoxLayout(backups_card)
        backups_layout.setContentsMargins(16, 13, 16, 13)
        backups_layout.setSpacing(8)
        backups_header = QHBoxLayout()
        backups_title = QLabel("Backup disponibili")
        backups_title.setObjectName("sectionTitle")
        backups_header.addWidget(backups_title)
        backups_hint = QLabel("I backup sono copie complete dell'Excel, verificate prima dell'uso.")
        backups_hint.setObjectName("smallMuted")
        backups_header.addWidget(backups_hint)
        backups_header.addStretch(1)
        backups_layout.addLayout(backups_header)
        self.backup_table = QTableWidget(0, len(self.BACKUP_HEADERS))
        self.backup_table.setHorizontalHeaderLabels(self.BACKUP_HEADERS)
        make_table(self.backup_table)
        self.backup_table.setMinimumHeight(170)
        header = self.backup_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.backup_table.setColumnWidth(0, 155)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.backup_table.setColumnWidth(1, 190)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.backup_table.setColumnWidth(2, 95)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.backup_table.itemSelectionChanged.connect(self._on_backup_selection_changed)
        backups_layout.addWidget(self.backup_table)
        restore_row = QHBoxLayout()
        restore_hint = QLabel(
            "Il ripristino sostituisce l'archivio attuale, ma prima ne crea una copia automatica."
        )
        restore_hint.setObjectName("smallMuted")
        restore_hint.setWordWrap(True)
        restore_row.addWidget(restore_hint, 1)
        self.restore_btn = QPushButton("Ripristina selezionato")
        self.restore_btn.setObjectName("dangerButton")
        self.restore_btn.setEnabled(False)
        self.restore_btn.clicked.connect(self._restore_selected)
        restore_row.addWidget(self.restore_btn)
        backups_layout.addLayout(restore_row)
        root.addWidget(backups_card)
        root.addStretch(1)

    def _stat_card(self, row: QHBoxLayout, label_text: str) -> QLabel:
        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 11, 16, 10)
        card_layout.setSpacing(1)
        value = QLabel("0")
        value.setObjectName("statValue")
        caption = QLabel(label_text)
        caption.setObjectName("statLabel")
        card_layout.addWidget(value)
        card_layout.addWidget(caption)
        row.addWidget(card, 1)
        return value

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        try:
            snapshot: ArchiveSnapshot = self.store.load_snapshot()
            self._backups = self.store.list_backups()
        except Exception as exc:  # noqa: BLE001
            self._snapshot_error(str(exc))
            return
        pending = sum(1 for r in snapshot.risultati if r.stato_verifica != STATO_VERIFICATO)
        self.stat_docs.setText(str(len(snapshot.documenti)))
        self.stat_results.setText(str(len(snapshot.risultati)))
        self.stat_pending.setText(str(pending))
        self.stat_backups.setText(str(len(self._backups)))
        schema = snapshot.impostazioni.get("versione_struttura", "?")
        created = snapshot.impostazioni.get("data_creazione", "")
        parts = [
            f"Struttura archivio v{schema}",
            f"app v{APP_VERSION}",
        ]
        if created:
            parts.append(f"creato il {self._format_datetime(created)}")
        parts.append(f"cartella PDF: {self.store.pdf_dir}")
        self.archive_meta.setText("  •  ".join(parts))
        self.path_label.setText(str(self.store.path))
        provider = cloud_provider_for_path(self.store.folder)
        if provider:
            self.cloud_banner.setText(
                f"Attenzione: l'archivio si trova in una cartella sincronizzata con {provider}. "
                "Per la privacy dei dati sanitari, sposta archivio, PDF e backup in una cartella locale "
                "non sincronizzata."
            )
            self.cloud_banner.setVisible(True)
        else:
            self.cloud_banner.setVisible(False)
        self._fill_backup_table()

    def _snapshot_error(self, message: str) -> None:
        self.stat_docs.setText("—")
        self.stat_results.setText("—")
        self.stat_pending.setText("—")
        self.stat_backups.setText("—")
        self.archive_meta.setText("Archivio non leggibile: " + message)
        self.backup_table.setRowCount(0)
        self._set_action_status("Impossibile leggere l'archivio: " + message, "error")

    @staticmethod
    def _format_datetime(value: str) -> str:
        if not value:
            return "n.d."
        try:
            return datetime.fromisoformat(value).strftime("%d/%m/%Y %H:%M:%S")
        except ValueError:
            return value.replace("T", " ")[:19]

    def _fill_backup_table(self) -> None:
        table = self.backup_table
        table.blockSignals(True)
        table.clearContents()
        table.setRowCount(len(self._backups))
        for row, backup in enumerate(self._backups):
            values = [
                self._format_datetime(backup.created_at),
                reason_label(backup.reason),
                human_size(backup.size_bytes),
                backup.path.name,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, str(backup.path))
                if col == 3:
                    item.setToolTip(str(backup.path))
                table.setItem(row, col, item)
            table.setRowHeight(row, 32)
        table.clearSelection()
        table.blockSignals(False)
        self.restore_btn.setEnabled(False)

    def _on_backup_selection_changed(self) -> None:
        rows = self.backup_table.selectionModel().selectedRows()
        self.restore_btn.setEnabled(bool(rows))

    def _selected_backup_path(self) -> Path | None:
        rows = self.backup_table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.backup_table.item(rows[0].row(), 0)
        if item is None:
            return None
        path = item.data(Qt.ItemDataRole.UserRole)
        return Path(str(path)) if path else None

    def _set_action_status(self, text: str, kind: str = "muted") -> None:
        colors = {
            "muted": "#64748B",
            "success": "#166534",
            "error": "#B91C1C",
            "warning": "#92400E",
        }
        self.action_status.setText(text)
        self.action_status.setStyleSheet(f"color: {colors.get(kind, colors['muted'])};")

    # ------------------------------------------------------------------
    def _create_backup(self) -> None:
        try:
            backup = self.store.create_backup("manuale")
        except Exception as exc:  # noqa: BLE001
            self._set_action_status(f"Backup non riuscito: {exc}", "error")
            QMessageBox.warning(self, "Backup non riuscito", str(exc))
            return
        self.refresh()
        self._set_action_status(f"Backup manuale creato e verificato: {backup.name}", "success")

    def _verify_integrity(self) -> None:
        try:
            report = self.store.validate_integrity()
        except Exception as exc:  # noqa: BLE001
            self._set_action_status(f"Verifica non riuscita: {exc}", "error")
            return
        self.integrity_log.setPlainText(report.as_text())
        self.integrity_log.setVisible(True)
        if report.ok:
            self._set_action_status("Controllo di integrità superato.", "success")
        else:
            self._set_action_status(
                f"Controllo di integrità: {len(report.errors)} errori, {len(report.warnings)} avvisi.",
                "error",
            )

    def _restore_selected(self) -> None:
        backup_path = self._selected_backup_path()
        if backup_path is None:
            return
        answer = QMessageBox.warning(
            self,
            "Ripristinare il backup?",
            f"Verrà ripristinato:\n{backup_path.name}\n\n"
            "L'archivio Excel attuale verrà sostituito. Prima della sostituzione l'app crea "
            "automaticamente un backup «pre-ripristino». PDF e note non vengono eliminati.\n\n"
            "Vuoi continuare?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.before_restore is not None and not self.before_restore():
            return
        try:
            self.store.restore_backup(backup_path)
        except Exception as exc:  # noqa: BLE001
            self._set_action_status(f"Ripristino non riuscito: {exc}", "error")
            QMessageBox.critical(
                self,
                "Ripristino non riuscito",
                f"{exc}\n\nL'archivio precedente non è stato modificato.",
            )
            return
        self.integrity_log.setVisible(False)
        self.refresh()
        self._set_action_status(
            f"Ripristino completato da: {backup_path.name}. Backup pre-ripristino creato.", "success"
        )
        self.data_changed.emit("backup")
        QMessageBox.information(
            self,
            "Ripristino completato",
            "L'archivio è stato ripristinato e ricaricato. È stata creata anche una copia "
            "dell'archivio precedente nella cartella backup.",
        )

    # ------------------------------------------------------------------
    def _open_path(self, path: Path) -> None:
        if not path.exists():
            QMessageBox.warning(self, "Percorso non trovato", f"Il percorso non esiste più:\n{path}")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(
                self,
                "Apertura non riuscita",
                f"Nessun programma associato ha aperto:\n{path}",
            )

    def _open_excel(self) -> None:
        self._open_path(self.store.path)

    def _open_archive_folder(self) -> None:
        folder = self.store.folder
        folder.mkdir(parents=True, exist_ok=True)
        self._open_path(folder)

    def _open_backup_folder(self) -> None:
        folder = self.store.backup_dir
        folder.mkdir(parents=True, exist_ok=True)
        self._open_path(folder)

