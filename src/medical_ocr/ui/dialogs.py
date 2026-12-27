"""Finestre di dialogo dell'applicazione."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..constants import (
    STATO_DA_CONTROLLARE,
    STATO_DA_VERIFICARE,
    STATO_VERIFICATO,
    VALID_STATI,
)
from ..date_utils import normalize_date_input
from .theme import app_icon


class ManualResultDialog(QDialog):
    """Inserimento manuale di un risultato (es. trascrizione di annotazioni)."""

    def __init__(
        self,
        *,
        pagina: int = 1,
        numero_pagine: int = 1,
        data: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._values: dict | None = None
        self.setWindowTitle("Aggiungi risultato manuale")
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        title = QLabel("Nuovo risultato manuale")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        hint = QLabel(
            "Compila i campi leggendo direttamente il PDF. I valori inseriti vengono "
            "salvati come dato manuale e non vengono alterati dall'applicazione."
        )
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(9)
        self.esame_edit = QLineEdit()
        self.esame_edit.setPlaceholderText("Obbligatorio, es. Emoglobina")
        form.addRow("Esame *", self.esame_edit)
        self.valore_edit = QLineEdit()
        self.valore_edit.setPlaceholderText("Obbligatorio, es. 14,2 oppure Negativo")
        form.addRow("Valore *", self.valore_edit)
        self.unita_edit = QLineEdit()
        self.unita_edit.setPlaceholderText("es. g/dL")
        form.addRow("Unità", self.unita_edit)
        self.intervallo_edit = QLineEdit()
        self.intervallo_edit.setPlaceholderText("es. 13,0 - 17,0")
        form.addRow("Intervallo di riferimento", self.intervallo_edit)
        self.data_edit = QLineEdit()
        self.data_edit.setPlaceholderText("AAAA-MM-GG oppure GG/MM/AAAA")
        self.data_edit.setText(data or "")
        form.addRow("Data", self.data_edit)
        self.pagina_spin = QSpinBox()
        self.pagina_spin.setRange(1, max(1, int(numero_pagine)))
        self.pagina_spin.setValue(max(1, min(int(pagina or 1), max(1, int(numero_pagine)))))
        form.addRow("Pagina", self.pagina_spin)
        self.stato_combo = QComboBox()
        for status in VALID_STATI:
            self.stato_combo.addItem(status, status)
        self.stato_combo.setCurrentIndex(self.stato_combo.findData(STATO_DA_VERIFICARE))
        form.addRow("Stato verifica", self.stato_combo)
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("Facoltativo: note o riferimento alla trascrizione")
        form.addRow("Note", self.note_edit)
        root.addLayout(form)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_btn = QPushButton("Annulla")
        cancel_btn.setObjectName("secondaryButton")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        add_btn = QPushButton("Aggiungi risultato")
        add_btn.setObjectName("primaryButton")
        add_btn.setDefault(True)
        add_btn.clicked.connect(self._on_add)
        buttons.addWidget(add_btn)
        root.addLayout(buttons)
        self.esame_edit.setFocus()

    def _on_add(self) -> None:
        esame = self.esame_edit.text().strip()
        valore = self.valore_edit.text().strip()
        if not esame:
            QMessageBox.warning(self, "Dato mancante", "Inserisci il nome dell'esame.")
            self.esame_edit.setFocus()
            return
        if not valore:
            QMessageBox.warning(self, "Dato mancante", "Inserisci il valore del risultato.")
            self.valore_edit.setFocus()
            return
        try:
            data_value = normalize_date_input(self.data_edit.text())
        except ValueError as exc:
            QMessageBox.warning(self, "Data non valida", str(exc))
            self.data_edit.setFocus()
            return
        self._values = {
            "esame": esame,
            "valore": valore,
            "unita": self.unita_edit.text().strip(),
            "intervallo": self.intervallo_edit.text().strip(),
            "data": data_value,
            "pagina": int(self.pagina_spin.value()),
            "stato_verifica": str(self.stato_combo.currentData() or STATO_DA_VERIFICARE),
            "note": self.note_edit.text().strip(),
        }
        self.accept()

    def values(self) -> dict:
        return dict(self._values or {})

