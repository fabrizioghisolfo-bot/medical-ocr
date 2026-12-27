"""Finestra di primo avvio / scelta dell'archivio Excel permanente."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig, save_config
from ..constants import APP_NAME, APP_VERSION, ARCHIVE_FILENAME
from ..excel_store import ArchiveError, ArchiveStore
from ..path_utils import default_archive_dir, validate_local_path
from .theme import app_icon


class SetupDialog(QDialog):
    """Permette di creare un nuovo archivio o aprire un archivio esistente.

    Non crea mai un nuovo archivio al posto di uno esistente: se il percorso
    configurato non è disponibile, l'utente deve scegliere esplicitamente.
    """

    def __init__(
        self,
        reason: str = "",
        parent: QWidget | None = None,
        suggested_archive_path: str | Path | None = None,
    ):
        super().__init__(parent)
        self.store: ArchiveStore | None = None
        self.config: AppConfig | None = None
        self._suggested_archive_path = (
            Path(suggested_archive_path).expanduser() if suggested_archive_path else None
        )
        self.setWindowTitle(f"{APP_NAME} - Configurazione archivio")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.resize(800, 720)
        self.setMinimumWidth(720)
        self._build_ui(reason)

    def _build_ui(self, reason: str) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 26, 30, 22)
        root.setSpacing(14)

        header = QHBoxLayout()
        icon_label = QLabel()
        icon_label.setPixmap(app_icon().pixmap(58, 58))
        header.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignTop)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        title = QLabel(APP_NAME)
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Referti e analisi trascritti sul tuo computer, in un unico archivio Excel permanente."
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        root.addLayout(header)

        if reason:
            banner = QLabel(reason)
            banner.setObjectName("infoBanner")
            banner.setWordWrap(True)
            banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            root.addWidget(banner)

        privacy = QLabel(
            "Funzionamento offline: nessun cloud, nessuna API, nessuna telemetria. "
            "PDF, Excel e backup restano in cartelle locali scelte da te. "
            "Scegli una cartella non sincronizzata con OneDrive, Dropbox, iCloud o Google Drive."
        )
        privacy.setObjectName("privacyBanner")
        privacy.setWordWrap(True)
        root.addWidget(privacy)

        new_group = QGroupBox("Crea un nuovo archivio")
        new_layout = QVBoxLayout(new_group)
        new_layout.setContentsMargins(16, 20, 16, 16)
        new_layout.setSpacing(9)
        new_desc = QLabel(
            f"Viene creato {ARCHIVE_FILENAME} nella cartella scelta, insieme alle cartelle "
            "PDF e backup. Se l'archivio esiste già non viene sovrascritto."
        )
        new_desc.setWordWrap(True)
        new_desc.setObjectName("muted")
        new_layout.addWidget(new_desc)
        new_row = QHBoxLayout()
        suggested_folder = default_archive_dir()
        if self._suggested_archive_path is not None and self._suggested_archive_path.parent.is_dir():
            suggested_folder = self._suggested_archive_path.parent
        self.folder_edit = QLineEdit(str(suggested_folder))
        self.folder_edit.setPlaceholderText("Cartella locale per l'archivio…")
        self.folder_edit.setClearButtonEnabled(True)
        new_row.addWidget(self.folder_edit, 1)
        browse_folder = QPushButton("Scegli cartella…")
        browse_folder.setObjectName("secondaryButton")
        browse_folder.clicked.connect(self._choose_folder)
        new_row.addWidget(browse_folder)
        new_layout.addLayout(new_row)
        create_row = QHBoxLayout()
        create_hint = QLabel("Consigliato: una cartella locale dedicata, ad esempio MedicalOCR_Archivio.")
        create_hint.setObjectName("smallMuted")
        create_hint.setWordWrap(True)
        create_row.addWidget(create_hint, 1)
        self.create_btn = QPushButton("Crea nuovo archivio")
        self.create_btn.setObjectName("primaryButton")
        self.create_btn.clicked.connect(self._create_archive)
        create_row.addWidget(self.create_btn)
        new_layout.addLayout(create_row)
        root.addWidget(new_group)

        open_group = QGroupBox("Oppure apri un archivio esistente")
        open_layout = QVBoxLayout(open_group)
        open_layout.setContentsMargins(16, 20, 16, 16)
        open_layout.setSpacing(9)
        open_desc = QLabel(
            "Seleziona un file MedicalOCR_Archivio.xlsx creato in precedenza (o un suo backup). "
            "L'applicazione riaprirà sempre questo file nelle sessioni successive."
        )
        open_desc.setWordWrap(True)
        open_desc.setObjectName("muted")
        open_layout.addWidget(open_desc)
        open_row = QHBoxLayout()
        self.file_edit = QLineEdit()
        if self._suggested_archive_path is not None:
            self.file_edit.setText(str(self._suggested_archive_path))
        self.file_edit.setPlaceholderText("Percorso del file .xlsx…")
        self.file_edit.setClearButtonEnabled(True)
        open_row.addWidget(self.file_edit, 1)
        browse_file = QPushButton("Scegli file…")
        browse_file.setObjectName("secondaryButton")
        browse_file.clicked.connect(self._choose_file)
        open_row.addWidget(browse_file)
        self.open_btn = QPushButton("Apri archivio")
        self.open_btn.setObjectName("secondaryButton")
        self.open_btn.clicked.connect(self._open_archive)
        open_row.addWidget(self.open_btn)
        open_layout.addLayout(open_row)
        root.addWidget(open_group)
        root.addStretch(1)

        footer = QHBoxLayout()
        version = QLabel(f"Versione {APP_VERSION} • Windows / macOS • solo elaborazione locale")
        version.setObjectName("smallMuted")
        footer.addWidget(version, 1)
        exit_btn = QPushButton("Esci")
        exit_btn.setObjectName("secondaryButton")
        exit_btn.clicked.connect(self.reject)
        footer.addWidget(exit_btn)
        root.addLayout(footer)

    # ------------------------------------------------------------------
    def _choose_folder(self) -> None:
        start = self.folder_edit.text().strip() or str(default_archive_dir())
        chosen = QFileDialog.getExistingDirectory(self, "Scegli la cartella dell'archivio", start)
        if chosen:
            self.folder_edit.setText(chosen)

    def _choose_file(self) -> None:
        start = self.file_edit.text().strip() or str(default_archive_dir())
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Apri archivio Medical OCR",
            start,
            "Archivio Excel (*.xlsx);;Tutti i file (*)",
        )
        if chosen:
            self.file_edit.setText(chosen)

    def _create_archive(self) -> None:
        folder_text = self.folder_edit.text().strip()
        if not folder_text:
            QMessageBox.warning(self, "Cartella mancante", "Scegli una cartella locale per l'archivio.")
            return
        folder = Path(folder_text).expanduser()
        try:
            validate_local_path(folder)
        except ValueError as exc:
            QMessageBox.warning(self, "Cartella non consentita", str(exc))
            return
        target = folder / ARCHIVE_FILENAME
        if target.exists():
            answer = QMessageBox.question(
                self,
                "Archivio già presente",
                f"Nella cartella esiste già:\n{target}\n\n"
                "Non verrà sovrascritto. Vuoi aprirlo?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._open_path(target)
            return
        try:
            self.create_btn.setEnabled(False)
            self.setCursor(Qt.CursorShape.WaitCursor)
            store = ArchiveStore.create_archive(folder)
            self._complete(store)
        except (ArchiveError, ValueError, OSError) as exc:
            QMessageBox.critical(
                self,
                "Creazione archivio non riuscita",
                f"Non è stato possibile creare l'archivio:\n{exc}\n\nNessun dato è stato modificato.",
            )
        finally:
            self.unsetCursor()
            self.create_btn.setEnabled(True)

    def _open_archive(self) -> None:
        file_text = self.file_edit.text().strip()
        if not file_text:
            QMessageBox.warning(self, "File mancante", "Seleziona il file Excel dell'archivio da aprire.")
            return
        self._open_path(Path(file_text).expanduser())

    def _open_path(self, path: Path) -> None:
        try:
            self.open_btn.setEnabled(False)
            self.setCursor(Qt.CursorShape.WaitCursor)
            store = ArchiveStore.open_archive(path)
            self._complete(store)
        except (ArchiveError, OSError) as exc:
            QMessageBox.critical(
                self,
                "Archivio non apribile",
                f"Non è stato possibile aprire l'archivio selezionato:\n{exc}\n\n"
                "Nessun nuovo archivio è stato creato. Puoi scegliere un backup o un altro file.",
            )
        finally:
            self.unsetCursor()
            self.open_btn.setEnabled(True)

    def _complete(self, store: ArchiveStore) -> None:
        config = AppConfig(archive_path=str(store.path))
        try:
            save_config(config)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                "Configurazione non salvata",
                f"L'archivio è stato aperto ma non è stato possibile memorizzare la scelta:\n{exc}",
            )
            return
        self.store = store
        self.config = config
        self.accept()
