"""Finestra principale: navigazione, stato dell'archivio e coordinamento delle pagine."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..constants import APP_NAME, APP_VERSION
from ..excel_store import ArchiveStore
from .archive_page import ArchivePage
from .backup_page import BackupPage
from .import_page import ImportPage
from .review_page import ReviewPage
from .theme import app_icon


class MainWindow(QMainWindow):
    def __init__(self, store: ArchiveStore, config: AppConfig, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.config = config
        self.setWindowTitle(f"{APP_NAME} — {store.path.name}")
        self.setWindowIcon(app_icon())
        self.resize(1400, 880)
        self.setMinimumSize(1120, 700)
        self._build_pages()
        self._build_ui()
        self._connect_signals()
        self._build_shortcuts()
        self._navigate(0)
        self.statusBar().showMessage(
            "Pronto • elaborazione locale offline • l'archivio Excel viene salvato solo su questo computer"
        )

    # ------------------------------------------------------------------
    def _build_pages(self) -> None:
        self.archive_page = ArchivePage(self.store)
        self.import_page = ImportPage(self.store)
        self.review_page = ReviewPage(self.store)
        self.backup_page = BackupPage(
            self.store,
            before_restore=self._confirm_discard_before_restore,
        )

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(252)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 22, 18, 18)
        side.setSpacing(7)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(44, 44))
        brand.addWidget(icon)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        app_title = QLabel(APP_NAME)
        app_title.setObjectName("appTitle")
        app_subtitle = QLabel("Referti e analisi offline")
        app_subtitle.setObjectName("appSubtitle")
        brand_text.addWidget(app_title)
        brand_text.addWidget(app_subtitle)
        brand.addLayout(brand_text, 1)
        side.addLayout(brand)
        side.addSpacing(18)

        section = QLabel("SEZIONI")
        section.setObjectName("sidebarSection")
        side.addWidget(section)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: list[QPushButton] = []
        labels = [
            "Archivio storico",
            "Importa PDF",
            "Verifica e correzione",
            "Backup e archivio",
        ]
        for idx, label in enumerate(labels):
            button = QPushButton(label)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Apri {label}  (Ctrl+{idx + 1})")
            button.clicked.connect(lambda _checked=False, i=idx: self._navigate(i))
            self.nav_group.addButton(button)
            self.nav_buttons.append(button)
            side.addWidget(button)
        side.addStretch(1)

        archive_card = QFrame()
        archive_card.setObjectName("sidebarCard")
        card_layout = QVBoxLayout(archive_card)
        card_layout.setContentsMargins(12, 11, 12, 11)
        card_layout.setSpacing(5)
        archive_caption = QLabel("ARCHIVIO ATTIVO")
        archive_caption.setObjectName("sidebarSection")
        card_layout.addWidget(archive_caption)
        self.sidebar_name = QLabel(self.store.path.name)
        self.sidebar_name.setObjectName("sidebarArchiveName")
        self.sidebar_name.setWordWrap(True)
        card_layout.addWidget(self.sidebar_name)
        self.sidebar_path = QLabel(str(self.store.folder))
        self.sidebar_path.setObjectName("sidebarPath")
        self.sidebar_path.setWordWrap(True)
        self.sidebar_path.setToolTip(str(self.store.path))
        card_layout.addWidget(self.sidebar_path)
        badge = QLabel("●  Solo locale • offline")
        badge.setObjectName("offlineBadge")
        card_layout.addWidget(badge)
        side.addWidget(archive_card)
        version = QLabel(f"Medical OCR {APP_VERSION}  •  Excel permanente")
        version.setObjectName("sidebarVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(version)
        layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        self.stack.addWidget(self.archive_page)
        self.stack.addWidget(self.import_page)
        self.stack.addWidget(self.review_page)
        self.stack.addWidget(self.backup_page)
        layout.addWidget(self.stack, 1)

    def _connect_signals(self) -> None:
        self.archive_page.open_requested.connect(self._open_result_in_review)
        self.import_page.review_document_requested.connect(self._open_document_in_review)
        self.import_page.data_changed.connect(self._on_import_changed)
        self.review_page.data_changed.connect(self._on_review_changed)
        self.backup_page.data_changed.connect(self._on_backup_restored)

    def _build_shortcuts(self) -> None:
        for idx in range(4):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{idx + 1}"), self)
            shortcut.activated.connect(lambda i=idx: self._navigate(i))
        search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        search_shortcut.activated.connect(self._focus_search)
        refresh_shortcut = QShortcut(QKeySequence("F5"), self)
        refresh_shortcut.activated.connect(self._refresh_current_page)

    # ------------------------------------------------------------------
    def _navigate(self, index: int) -> None:
        index = max(0, min(index, self.stack.count() - 1))
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self.nav_buttons):
            self.nav_buttons[index].setChecked(True)
        if index == 0:
            self.archive_page.refresh()
        elif index == 1:
            self.import_page._update_buttons()
        elif index == 2:
            self.review_page.on_shown()
        elif index == 3:
            self.backup_page.refresh()

    def _focus_search(self) -> None:
        self._navigate(0)
        self.archive_page.focus_search()

    def _refresh_current_page(self) -> None:
        index = self.stack.currentIndex()
        if index == 0:
            self.archive_page.refresh()
        elif index == 2:
            self.review_page.reload_documents()
        elif index == 3:
            self.backup_page.refresh()

    # ------------------------------------------------------------------
    def _open_result_in_review(self, result_id: str) -> None:
        if self.review_page.show_result(result_id):
            self._navigate(2)
            self.review_page.viewer.setFocus()

    def _open_document_in_review(self, doc_id: str) -> None:
        if self.review_page.select_document(doc_id):
            self._navigate(2)

    def _on_import_changed(self, _source: str) -> None:
        self.archive_page.refresh()
        self.backup_page.refresh()
        # Se l'utente sta modificando un risultato, ReviewPage segnala il
        # refresh come differito e lo applica appena possibile.
        self.review_page.reload_documents()
        self.statusBar().showMessage("Archivio aggiornato con i nuovi PDF importati.", 6000)

    def _on_review_changed(self, _source: str) -> None:
        self.archive_page.refresh()
        self.backup_page.refresh()
        self.statusBar().showMessage("Correzione salvata nell'archivio Excel.", 5000)

    def _on_backup_restored(self, _source: str) -> None:
        self.archive_page.refresh()
        self.backup_page.refresh()
        self.review_page.reload_documents()
        self.statusBar().showMessage("Archivio ripristinato e ricaricato.", 6000)

    def _confirm_discard_before_restore(self) -> bool:
        if not self.review_page.is_dirty:
            return True
        return self.review_page.confirm_discard_for_external_change(
            "Il ripristino del backup ricaricherà l'archivio"
        )

    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802 - API Qt
        if self.import_page.is_importing:
            QMessageBox.warning(
                self,
                "Importazione in corso",
                "Un'importazione OCR è ancora in corso. Attendi che finisca oppure premi "
                "«Annulla» nella sezione Importa PDF prima di chiudere l'applicazione.",
            )
            event.ignore()
            return
        if self.review_page.is_dirty:
            answer = QMessageBox.question(
                self,
                "Modifiche non salvate",
                "Ci sono modifiche non salvate nella schermata di verifica.\n\n"
                "Uscire comunque senza salvarle?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()

