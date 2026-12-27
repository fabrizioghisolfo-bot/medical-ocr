"""Visualizzatore PDF integrato, basato su PyMuPDF e QPixmap."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz


class PdfViewer(QWidget):
    """Mostra il PDF originale con navigazione pagina e zoom, senza modificarlo."""

    page_changed = Signal(int)  # pagina 1-based

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._doc = None
        self._path: Path | None = None
        self._page_index = 0
        self._zoom = 1.0
        self._fit_width = True
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(90)
        self._resize_timer.timeout.connect(self._render)
        self._build_ui()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(5)
        title = QLabel("PDF originale")
        title.setObjectName("smallMuted")
        toolbar.addWidget(title)
        toolbar.addStretch(1)

        self.prev_btn = QPushButton("Prec.")
        self.prev_btn.setObjectName("pdfToolButton")
        self.prev_btn.setToolTip("Pagina precedente")
        self.prev_btn.clicked.connect(self.previous_page)
        toolbar.addWidget(self.prev_btn)

        self.page_label = QLabel("— / —")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_label.setMinimumWidth(88)
        toolbar.addWidget(self.page_label)

        self.next_btn = QPushButton("Succ.")
        self.next_btn.setObjectName("pdfToolButton")
        self.next_btn.setToolTip("Pagina successiva")
        self.next_btn.clicked.connect(self.next_page)
        toolbar.addWidget(self.next_btn)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("smallMuted")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setMinimumWidth(44)
        toolbar.addWidget(self.zoom_label)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setObjectName("pdfToolButton")
        self.zoom_out_btn.setToolTip("Riduci zoom")
        self.zoom_out_btn.clicked.connect(self.zoom_out)
        toolbar.addWidget(self.zoom_out_btn)

        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setObjectName("pdfToolButton")
        self.zoom_in_btn.setToolTip("Aumenta zoom")
        self.zoom_in_btn.clicked.connect(self.zoom_in)
        toolbar.addWidget(self.zoom_in_btn)

        self.fit_btn = QPushButton("Adatta")
        self.fit_btn.setObjectName("pdfToolButton")
        self.fit_btn.setToolTip("Adatta la pagina alla larghezza disponibile")
        self.fit_btn.clicked.connect(self.fit_to_width)
        toolbar.addWidget(self.fit_btn)
        layout.addLayout(toolbar)

        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: #E2E8F0; border-radius: 10px; }")
        self.canvas = QLabel()
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas.setStyleSheet("background: #E2E8F0;")
        self.scroll.setWidget(self.canvas)
        self.stack.addWidget(self.scroll)

        self.message_label = QLabel("Nessun documento aperto.")
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet(
            "background: #E2E8F0; color: #475569; border-radius: 10px; padding: 30px;"
        )
        self.stack.addWidget(self.message_label)
        layout.addWidget(self.stack, 1)
        self._set_controls_enabled(False)

    def _set_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.prev_btn,
            self.next_btn,
            self.zoom_in_btn,
            self.zoom_out_btn,
            self.fit_btn,
        ):
            widget.setEnabled(enabled)

    # ------------------------------------------------------------------
    @property
    def page_count(self) -> int:
        return int(self._doc.page_count) if self._doc is not None else 0

    @property
    def current_page(self) -> int:
        return self._page_index + 1 if self._doc is not None else 0

    def load_pdf(self, path: str | Path) -> bool:
        self.close_document(show_message=False)
        pdf_path = Path(path)
        if not pdf_path.is_file():
            self.show_message(
                "Copia PDF non trovata nell'archivio.\n"
                "I dati Excel restano comunque disponibili e modificabili."
            )
            return False
        try:
            doc = fitz.open(pdf_path)
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"Impossibile aprire l'anteprima PDF:\n{exc}")
            return False
        if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
            doc.close()
            self.show_message("Il PDF è protetto da password: anteprima non disponibile.")
            return False
        if int(doc.page_count) <= 0:
            doc.close()
            self.show_message("Il PDF non contiene pagine.")
            return False
        self._doc = doc
        self._path = pdf_path
        self._page_index = 0
        self._fit_width = True
        self._zoom = 1.0
        self._set_controls_enabled(True)
        self.stack.setCurrentWidget(self.scroll)
        self._render()
        self.page_changed.emit(1)
        return True

    def close_document(self, show_message: bool = True) -> None:
        self._resize_timer.stop()
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:  # noqa: BLE001
                pass
        self._doc = None
        self._path = None
        self._page_index = 0
        self.canvas.clear()
        self.page_label.setText("— / —")
        self.zoom_label.setText("100%")
        self._set_controls_enabled(False)
        if show_message:
            self.show_message("Nessun documento aperto.")

    def show_message(self, text: str) -> None:
        self.message_label.setText(text)
        self.stack.setCurrentWidget(self.message_label)
        self._set_controls_enabled(False)

    # ------------------------------------------------------------------
    def go_to_page(self, page_no: int) -> bool:
        if self._doc is None:
            return False
        target = max(1, min(int(page_no), int(self._doc.page_count)))
        index = target - 1
        changed = index != self._page_index
        self._page_index = index
        self.stack.setCurrentWidget(self.scroll)
        self._render()
        self.scroll.verticalScrollBar().setValue(0)
        if changed:
            self.page_changed.emit(target)
        return True

    def previous_page(self) -> None:
        if self._page_index > 0:
            self.go_to_page(self._page_index)

    def next_page(self) -> None:
        if self._doc is not None and self._page_index + 1 < int(self._doc.page_count):
            self.go_to_page(self._page_index + 2)

    def zoom_in(self) -> None:
        if self._doc is None:
            return
        self._fit_width = False
        self._zoom = max(0.2, min(4.0, self._zoom * 1.25))
        self._render()

    def zoom_out(self) -> None:
        if self._doc is None:
            return
        self._fit_width = False
        self._zoom = max(0.2, min(4.0, self._zoom / 1.25))
        self._render()

    def fit_to_width(self) -> None:
        if self._doc is None:
            return
        self._fit_width = True
        self._render()

    def resizeEvent(self, event) -> None:  # noqa: N802 - API Qt
        super().resizeEvent(event)
        if self._doc is not None and self._fit_width:
            self._resize_timer.start()

    def _render(self) -> None:
        if self._doc is None:
            return
        try:
            page = self._doc.load_page(self._page_index)
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"Impossibile visualizzare la pagina:\n{exc}")
            return
        if self._fit_width:
            available = self.scroll.viewport().width() - 26
            if available < 120:
                available = 820
            effective = max(0.15, min(4.0, available / float(page.rect.width)))
        else:
            effective = max(0.2, min(4.0, self._zoom))
        self._zoom = effective
        try:
            pix = page.get_pixmap(matrix=fitz.Matrix(effective, effective), alpha=False)
            pixmap = QPixmap()
            if not pixmap.loadFromData(pix.tobytes("png"), "PNG"):
                raise RuntimeError("immagine non decodificabile")
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"Impossibile visualizzare la pagina:\n{exc}")
            return
        self.canvas.setPixmap(pixmap)
        self.canvas.resize(pixmap.size())
        self.page_label.setText(f"{self._page_index + 1} / {int(self._doc.page_count)}")
        self.zoom_label.setText(f"{int(round(effective * 100))}%")
        self.prev_btn.setEnabled(self._page_index > 0)
        self.next_btn.setEnabled(self._page_index + 1 < int(self._doc.page_count))

