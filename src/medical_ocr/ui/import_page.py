"""Importazione multipla di PDF con OCR in background."""

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..excel_store import ArchiveStore
from ..extraction.pdf_extractor import MedicalOcrPipeline
from ..path_utils import human_size, sha256_file
from .utils import fold_text


class ImportCancelled(Exception):
    pass


class ImportWorker(QThread):
    """Esegue hash, OCR e salvataggio senza bloccare l'interfaccia."""

    progress = Signal(int, int, str)
    file_done = Signal(object)
    done = Signal(object)

    def __init__(self, archive_path: Path, pipeline: MedicalOcrPipeline, files: list[Path], parent=None):
        super().__init__(parent)
        self.archive_path = Path(archive_path)
        self.pipeline = pipeline
        self.files = [Path(f) for f in files]

    def run(self) -> None:  # noqa: D401 - metodo Qt
        summary: dict = {
            "importati": 0,
            "duplicati": 0,
            "errori": 0,
            "annullato": False,
            "totale_file": len(self.files),
            "ultimo_documento": "",
            "ultimo_risultato": 0,
        }
        store = ArchiveStore(self.archive_path)
        total = len(self.files)
        for idx, file_path in enumerate(self.files, start=1):
            if self.isInterruptionRequested():
                summary["annullato"] = True
                break
            name = file_path.name
            self.progress.emit(idx, total, f"Analisi di {name}…")
            try:
                digest = sha256_file(file_path)
                existing = store.find_document_by_hash(digest)
                if existing is not None:
                    summary["duplicati"] += 1
                    self.file_done.emit(
                        {
                            "esito": "duplicato",
                            "file": name,
                            "path": str(file_path),
                            "id_documento": existing.id_documento,
                            "risultati": 0,
                            "messaggio": (
                                f"già importato come '{existing.nome_file}' "
                                f"(documento {existing.id_documento}). Nessuna duplicazione."
                            ),
                        }
                    )
                    continue

                def on_progress(page: int, total_pages: int, stage: str) -> None:
                    if self.isInterruptionRequested():
                        raise ImportCancelled()
                    self.progress.emit(
                        idx,
                        total,
                        f"{name}: pagina {page}/{total_pages} · {stage}",
                    )

                extraction = self.pipeline.extract(file_path, progress_callback=on_progress)
                if self.isInterruptionRequested():
                    raise ImportCancelled()
                outcome = store.add_document(file_path, extraction)
                if outcome.esito == "duplicato":
                    summary["duplicati"] += 1
                    self.file_done.emit(
                        {
                            "esito": "duplicato",
                            "file": name,
                            "path": str(file_path),
                            "id_documento": outcome.id_documento,
                            "risultati": 0,
                            "messaggio": outcome.messaggio,
                        }
                    )
                else:
                    summary["importati"] += 1
                    summary["ultimo_documento"] = outcome.id_documento
                    summary["ultimo_risultato"] = outcome.numero_risultati
                    self.file_done.emit(
                        {
                            "esito": "importato",
                            "file": name,
                            "path": str(file_path),
                            "id_documento": outcome.id_documento,
                            "risultati": outcome.numero_risultati,
                            "messaggio": outcome.messaggio,
                        }
                    )
            except ImportCancelled:
                summary["annullato"] = True
                self.file_done.emit(
                    {
                        "esito": "annullato",
                        "file": name,
                        "path": str(file_path),
                        "id_documento": "",
                        "risultati": 0,
                        "messaggio": "importazione interrotta prima di salvare il documento.",
                    }
                )
                break
            except Exception as exc:  # noqa: BLE001 - ogni file è indipendente
                summary["errori"] += 1
                message = str(exc).strip() or exc.__class__.__name__
                self.file_done.emit(
                    {
                        "esito": "errore",
                        "file": name,
                        "path": str(file_path),
                        "id_documento": "",
                        "risultati": 0,
                        "messaggio": message,
                    }
                )
        self.done.emit(summary)


class ImportPage(QWidget):
    data_changed = Signal(str)
    review_document_requested = Signal(str)

    def __init__(self, store: ArchiveStore, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.pipeline: MedicalOcrPipeline | None = None
        self.worker: ImportWorker | None = None
        self._active = False
        self._cancel_requested = False
        self._queue_outcomes: dict[str, str] = {}
        self._summary: dict | None = None
        self._last_progress = ""
        self._build_ui()
        self._init_engine()
        self.setAcceptDrops(True)

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(12)

        title = QLabel("Importa PDF")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Aggiungi referti, emocromi e analisi di laboratorio. "
            "L'OCR riconosce testo e numeri, ricostruisce le tabelle e salva i risultati nell'archivio."
        )
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("dropZone")
        drop_layout = QVBoxLayout(self.drop_zone)
        drop_layout.setContentsMargins(20, 16, 20, 16)
        drop_layout.setSpacing(6)
        self.drop_title = QLabel("Trascina qui i tuoi PDF")
        self.drop_title.setObjectName("dropTitle")
        self.drop_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(self.drop_title)
        drop_hint = QLabel(
            "Oppure selezionali dal computer. Puoi aggiungere più documenti e PDF multipagina. "
            "I PDF già importati vengono riconosciuti tramite impronta SHA-256."
        )
        drop_hint.setObjectName("dropHint")
        drop_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_hint.setWordWrap(True)
        drop_layout.addWidget(drop_hint)
        drop_buttons = QHBoxLayout()
        drop_buttons.addStretch(1)
        self.select_btn = QPushButton("Seleziona PDF…")
        self.select_btn.setObjectName("primaryButton")
        self.select_btn.clicked.connect(self._choose_files)
        drop_buttons.addWidget(self.select_btn)
        self.clear_btn = QPushButton("Svuota elenco")
        self.clear_btn.setObjectName("secondaryButton")
        self.clear_btn.clicked.connect(self._clear_queue)
        drop_buttons.addWidget(self.clear_btn)
        drop_buttons.addStretch(1)
        drop_layout.addLayout(drop_buttons)
        drop_layout.addStretch(1)
        root.addWidget(self.drop_zone)

        queue_card = QFrame()
        queue_card.setObjectName("card")
        queue_layout = QVBoxLayout(queue_card)
        queue_layout.setContentsMargins(14, 12, 14, 12)
        queue_layout.setSpacing(8)
        queue_header = QHBoxLayout()
        queue_title = QLabel("PDF in coda")
        queue_title.setObjectName("sectionTitle")
        queue_header.addWidget(queue_title)
        self.queue_count = QLabel("0 file")
        self.queue_count.setObjectName("smallMuted")
        queue_header.addWidget(self.queue_count)
        queue_header.addStretch(1)
        self.remove_btn = QPushButton("Rimuovi selezionati")
        self.remove_btn.setObjectName("secondaryButton")
        self.remove_btn.setEnabled(False)
        self.remove_btn.clicked.connect(self._remove_selected)
        queue_header.addWidget(self.remove_btn)
        queue_layout.addLayout(queue_header)
        self.file_list = QListWidget()
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setMinimumHeight(110)
        self.file_list.itemSelectionChanged.connect(self._update_buttons)
        queue_layout.addWidget(self.file_list)
        root.addWidget(queue_card, 1)

        self.engine_label = QLabel("Verifica del motore OCR locale…")
        self.engine_label.setObjectName("smallMuted")
        self.engine_label.setWordWrap(True)
        self.engine_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.engine_label)

        progress_row = QHBoxLayout()
        self.progress_label = QLabel("Nessuna importazione in corso.")
        self.progress_label.setObjectName("muted")
        self.progress_label.setWordWrap(True)
        progress_row.addWidget(self.progress_label, 1)
        self.cancel_btn = QPushButton("Annulla")
        self.cancel_btn.setObjectName("dangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_import)
        progress_row.addWidget(self.cancel_btn)
        self.start_btn = QPushButton("Avvia importazione")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.setEnabled(False)
        self.start_btn.clicked.connect(self._start_import)
        progress_row.addWidget(self.start_btn)
        root.addLayout(progress_row)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        root.addWidget(self.progress)

        log_card = QFrame()
        log_card.setObjectName("card")
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(14, 12, 14, 12)
        log_layout.setSpacing(8)
        log_header = QHBoxLayout()
        log_title = QLabel("Riepilogo importazione")
        log_title.setObjectName("sectionTitle")
        log_header.addWidget(log_title)
        log_header.addStretch(1)
        self.review_btn = QPushButton("Apri l'ultimo documento importato")
        self.review_btn.setObjectName("secondaryButton")
        self.review_btn.setVisible(False)
        self.review_btn.clicked.connect(self._open_last_imported)
        log_header.addWidget(self.review_btn)
        log_layout.addLayout(log_header)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(120)
        self.log.setMaximumHeight(170)
        self.log.setPlaceholderText(
            "Qui compariranno l'esito di ogni PDF, gli eventuali duplicati e gli errori."
        )
        log_layout.addWidget(self.log)
        root.addWidget(log_card)

    # ------------------------------------------------------------------
    def _init_engine(self) -> None:
        try:
            self.pipeline = MedicalOcrPipeline()
            info = self.pipeline.engine.info
            languages = ", ".join(self.pipeline.engine.languages.split("+"))
            self.engine_label.setObjectName("successText")
            self.engine_label.setText(
                f"OCR locale pronto: {info.display_version} • modelli {languages} inclusi • "
                "nessuna connessione richiesta."
            )
        except Exception as exc:  # noqa: BLE001
            self.pipeline = None
            self.engine_label.setObjectName("errorText")
            self.engine_label.setText(f"OCR non disponibile: {exc}")
        self.engine_label.style().unpolish(self.engine_label)
        self.engine_label.style().polish(self.engine_label)

    @property
    def is_importing(self) -> bool:
        # Il flag copre la breve finestra tra start() e l'avvio effettivo del
        # thread, in cui isRunning() può ancora essere False.
        return self._active or (self.worker is not None and self.worker.isRunning())

    # ------------------------------------------------------------------
    def _queued_paths(self) -> list[Path]:
        return [
            Path(str(self.file_list.item(i).data(Qt.ItemDataRole.UserRole)))
            for i in range(self.file_list.count())
        ]

    def _add_paths(self, paths: list[str | Path]) -> None:
        existing = {fold_text(str(p)) for p in self._queued_paths()}
        added = 0
        ignored = 0
        for raw in paths:
            path = Path(raw).expanduser()
            if not path.is_file() or path.suffix.lower() != ".pdf":
                ignored += 1
                continue
            resolved = path.resolve()
            key = fold_text(str(resolved))
            if key in existing:
                ignored += 1
                continue
            existing.add(key)
            try:
                size = resolved.stat().st_size
            except OSError:
                ignored += 1
                continue
            item = QListWidgetItem(f"{resolved.name}    ·    {human_size(size)}")
            item.setData(Qt.ItemDataRole.UserRole, str(resolved))
            item.setToolTip(str(resolved))
            self.file_list.addItem(item)
            added += 1
        self._update_queue_count()
        if added and ignored:
            self.progress_label.setText(
                f"Aggiunti {added} PDF. {ignored} file ignorati perché non PDF o già in elenco."
            )
        elif added:
            self.progress_label.setText(f"Aggiunti {added} PDF all'elenco.")
        elif ignored:
            self.progress_label.setText("Nessun nuovo PDF aggiunto: file non validi o già in elenco.")
        self._update_buttons()

    def _update_queue_count(self) -> None:
        count = self.file_list.count()
        self.queue_count.setText(f"{count} file" if count != 1 else "1 file")

    def _choose_files(self) -> None:
        start = str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleziona i PDF da importare",
            start,
            "Documenti PDF (*.pdf);;Tutti i file (*)",
        )
        if files:
            self._add_paths(files)

    def _remove_selected(self) -> None:
        if self.is_importing:
            return
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))
        self._update_queue_count()
        self._update_buttons()

    def _clear_queue(self) -> None:
        if self.is_importing:
            return
        self.file_list.clear()
        self._update_queue_count()
        self._update_buttons()

    def _update_buttons(self) -> None:
        importing = self.is_importing
        has_files = self.file_list.count() > 0
        self.select_btn.setEnabled(not importing)
        self.clear_btn.setEnabled(not importing and has_files)
        self.remove_btn.setEnabled(
            not importing and bool(self.file_list.selectedItems())
        )
        self.start_btn.setEnabled(
            not importing and has_files and self.pipeline is not None
        )
        self.cancel_btn.setEnabled(importing and not self._cancel_requested)
        self.file_list.setEnabled(not importing)

    # ------------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._event_has_pdf(event):
            event.acceptProposedAction()
            self._set_drop_active(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._event_has_pdf(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_drop_active(False)
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf")
        ]
        if paths and not self.is_importing:
            self._add_paths(paths)
            event.acceptProposedAction()
        else:
            event.ignore()

    @staticmethod
    def _event_has_pdf(event) -> bool:
        if not event.mimeData().hasUrls():
            return False
        return any(
            url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf")
            for url in event.mimeData().urls()
        )

    def _set_drop_active(self, active: bool) -> None:
        if active:
            self.drop_zone.setStyleSheet(
                "QFrame#dropZone { background:#F0FDFA; border:2px dashed #0F766E; border-radius:12px; }"
            )
        else:
            self.drop_zone.setStyleSheet("")

    # ------------------------------------------------------------------
    def _start_import(self) -> None:
        if self.is_importing or self.pipeline is None:
            return
        files = self._queued_paths()
        if not files:
            return
        self.log.clear()
        self.review_btn.setVisible(False)
        self._queue_outcomes = {}
        self._summary = None
        self._cancel_requested = False
        self._active = True
        self.progress.setRange(0, len(files))
        self.progress.setValue(0)
        self._last_progress = f"Preparazione di {len(files)} PDF…"
        self.progress_label.setText(self._last_progress)
        self.worker = ImportWorker(self.store.path, self.pipeline, files, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.file_done.connect(self._on_file_done)
        self.worker.done.connect(self._on_done)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()
        self._update_buttons()

    def _cancel_import(self) -> None:
        if self.worker is not None and self.is_importing:
            self.worker.requestInterruption()
            self._cancel_requested = True
            self._update_buttons()
            self.progress_label.setText(
                "Annullamento richiesto: attendo la fine della pagina OCR in corso…"
            )

    def _on_progress(self, file_index: int, total_files: int, message: str) -> None:
        self.progress.setRange(0, total_files)
        self.progress.setValue(max(0, file_index - 1))
        self.progress_label.setText(message)

    def _append_log(self, label: str, color: str, file_name: str, message: str) -> None:
        self.log.append(
            f'<span style="color:{color}; font-weight:700;">[{label}]</span> '
            f"<b>{html.escape(file_name)}</b> — {html.escape(message)}"
        )

    def _on_file_done(self, payload: dict) -> None:
        esito = payload.get("esito", "")
        self._queue_outcomes[str(payload.get("path", ""))] = esito
        file_name = str(payload.get("file", ""))
        message = str(payload.get("messaggio", ""))
        if esito == "importato":
            self._append_log(
                "IMPORTATO", "#166534", file_name, f"{payload.get('risultati', 0)} risultati. {message}"
            )
        elif esito == "duplicato":
            self._append_log("DUPLICATO", "#92400E", file_name, message)
        elif esito == "annullato":
            self._append_log("ANNULLATO", "#475569", file_name, message)
        else:
            self._append_log("ERRORE", "#B91C1C", file_name, message)

    def _on_done(self, summary: dict) -> None:
        self._summary = summary
        self.progress.setValue(self.progress.maximum())
        imported = int(summary.get("importati", 0))
        duplicates = int(summary.get("duplicati", 0))
        errors = int(summary.get("errori", 0))
        cancelled = bool(summary.get("annullato", False))
        if cancelled:
            text = (
                "Importazione annullata. I documenti già completati restano salvati; "
                "quelli non elaborati restano in coda."
            )
        elif errors and imported:
            text = f"Importazione completata con errori: {imported} importati, {duplicates} duplicati, {errors} errori."
        elif errors:
            text = f"Importazione non riuscita: {errors} file con errori, {duplicates} duplicati."
        elif duplicates and not imported:
            text = f"Nessun nuovo documento: {duplicates} PDF erano già presenti nell'archivio."
        elif imported == 1:
            text = "Importazione completata: 1 documento aggiunto all'archivio."
        else:
            text = (
                f"Importazione completata: {imported} documenti aggiunti, "
                f"{duplicates} duplicati ignorati."
            )
        self.progress_label.setText(text)
        self.log.append(f"<hr><b>{html.escape(text)}</b>")
        if imported > 0 and summary.get("ultimo_documento"):
            self.review_btn.setVisible(True)
            self.review_btn.setEnabled(True)
        if imported > 0 or duplicates > 0:
            self.data_changed.emit("import")

    def _on_worker_finished(self) -> None:
        # Rimuove dalla coda i file già elaborati (importati o duplicati),
        # lasciando in elenco quelli falliti o non ancora elaborati.
        if self._summary is not None:
            for row in range(self.file_list.count() - 1, -1, -1):
                item = self.file_list.item(row)
                path = str(item.data(Qt.ItemDataRole.UserRole))
                if self._queue_outcomes.get(path) in ("importato", "duplicato"):
                    self.file_list.takeItem(row)
        self._active = False
        self._cancel_requested = False
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        self._update_queue_count()
        self._update_buttons()

    def _open_last_imported(self) -> None:
        if self._summary and self._summary.get("ultimo_documento"):
            self.review_document_requested.emit(str(self._summary["ultimo_documento"]))
