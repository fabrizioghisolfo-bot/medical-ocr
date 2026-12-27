"""Tema visivo e utilità grafiche condivise."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QTableWidget

from ..constants import (
    STATO_DA_CONTROLLARE,
    STATO_DA_VERIFICARE,
    STATO_VERIFICATO,
)

PRIMARY = "#0F766E"
PRIMARY_HOVER = "#0D9488"
PRIMARY_PRESSED = "#115E59"

STATUS_BACKGROUNDS = {
    STATO_DA_VERIFICARE: QColor("#FEF3C7"),
    STATO_DA_CONTROLLARE: QColor("#FEE2E2"),
    STATO_VERIFICATO: QColor("#DCFCE7"),
}
STATUS_FOREGROUNDS = {
    STATO_DA_VERIFICARE: QColor("#92400E"),
    STATO_DA_CONTROLLARE: QColor("#991B1B"),
    STATO_VERIFICATO: QColor("#166534"),
}

REASON_LABELS = {
    "manuale": "Manuale",
    "import": "Prima di importazione",
    "correzione": "Prima di correzione",
    "nota": "Prima di nota manoscritta",
    "risultato_manuale": "Prima di risultato manuale",
    "pre-ripristino": "Prima di ripristino",
}


def resource_path(name: str) -> Path:
    return Path(__file__).resolve().parent.parent / "resources" / name


def app_icon() -> QIcon:
    icon = QIcon(str(resource_path("app.png")))
    if icon.isNull():
        icon = QIcon(str(resource_path("app.ico")))
    return icon


def status_background(status: str) -> QColor:
    return STATUS_BACKGROUNDS.get(status, QColor("#F1F5F9"))


def reason_label(reason: str) -> str:
    base = reason
    # I backup automatici possono avere un suffisso _1, _2... per collisioni.
    while base and base[-1].isdigit() and "_" in base and base.rsplit("_", 1)[0] in REASON_LABELS:
        base = base.rsplit("_", 1)[0]
    return REASON_LABELS.get(base, reason.replace("_", " ").capitalize())


def make_table(table: QTableWidget) -> None:
    table.setAlternatingRowColors(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setShowGrid(False)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(34)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setStretchLastSection(False)
    table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


QSS = """
QMainWindow, QDialog { background: #F1F5F9; }
QWidget { color: #0F172A; font-size: 10pt; }
QToolTip { background: #0F172A; color: #F8FAFC; border: 1px solid #334155; padding: 6px; }

QWidget#sidebar { background: #0F172A; }
QLabel#appTitle { color: #F8FAFC; font-size: 19pt; font-weight: 700; }
QLabel#appSubtitle { color: #94A3B8; font-size: 9pt; }
QLabel#sidebarSection { color: #64748B; font-size: 8pt; font-weight: 700; letter-spacing: 1px; }
QLabel#sidebarArchiveName { color: #E2E8F0; font-size: 10pt; font-weight: 600; }
QLabel#sidebarPath { color: #94A3B8; font-size: 8.5pt; }
QLabel#offlineBadge {
    color: #A7F3D0; background: #123B37; border: 1px solid #115E59;
    border-radius: 9px; padding: 6px 9px; font-size: 8.5pt; font-weight: 600;
}
QFrame#sidebarCard {
    background: #1E293B; border: 1px solid #334155; border-radius: 10px;
}
QLabel#sidebarVersion { color: #64748B; font-size: 8pt; }
QPushButton#navButton {
    background: transparent; color: #CBD5E1; border: none; border-radius: 9px;
    text-align: left; padding: 11px 14px; font-size: 10pt; font-weight: 600;
}
QPushButton#navButton:hover { background: #1E293B; color: #FFFFFF; }
QPushButton#navButton:checked { background: #0F766E; color: #FFFFFF; }

QWidget#page { background: #F1F5F9; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QLabel#pageTitle { font-size: 21pt; font-weight: 700; color: #0F172A; }
QLabel#pageSubtitle { color: #64748B; font-size: 10pt; }
QLabel#sectionTitle { font-size: 11pt; font-weight: 700; color: #0F172A; }
QLabel#muted { color: #64748B; }
QLabel#smallMuted { color: #64748B; font-size: 8.5pt; }
QLabel#statValue { color: #0F766E; font-size: 23pt; font-weight: 700; }
QLabel#statValueSmall { color: #0F766E; font-size: 15pt; font-weight: 700; }
QLabel#statLabel { color: #64748B; font-size: 9pt; }
QLabel#archivePath { color: #0F172A; font-size: 10pt; font-weight: 600; }
QLabel#errorText { color: #B91C1C; font-weight: 600; }
QLabel#successText { color: #166534; font-weight: 600; }
QLabel#warningText { color: #92400E; }
QLabel#infoBanner {
    background: #FEF3C7; color: #78350F; border: 1px solid #FDE68A;
    border-radius: 9px; padding: 10px 12px;
}
QLabel#privacyBanner {
    background: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0;
    border-radius: 9px; padding: 10px 12px;
}
QLabel#dropTitle { font-size: 12pt; font-weight: 700; color: #0F172A; }
QLabel#dropHint { color: #64748B; }
QLabel#emptyTitle { font-size: 12pt; font-weight: 700; color: #334155; }

QFrame#card {
    background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px;
}
QFrame#cardFlat {
    background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px;
}
QFrame#dropZone {
    background: #F8FAFC; border: 2px dashed #94A3B8; border-radius: 12px;
}

QLineEdit, QComboBox, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox {
    background: #FFFFFF; color: #0F172A; border: 1px solid #CBD5E1;
    border-radius: 8px; padding: 7px 9px;
    selection-background-color: #99F6E4; selection-color: #0F172A;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus {
    border: 1px solid #0F766E;
}
QLineEdit:disabled, QComboBox:disabled, QPlainTextEdit:disabled {
    background: #F1F5F9; color: #94A3B8;
}
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    background: #FFFFFF; color: #0F172A; border: 1px solid #CBD5E1;
    selection-background-color: #CCFBF1; selection-color: #0F172A; outline: 0;
}

QPushButton {
    background: #E2E8F0; color: #0F172A; border: none; border-radius: 8px;
    padding: 8px 14px; font-weight: 600;
}
QPushButton:hover { background: #CBD5E1; }
QPushButton:pressed { background: #94A3B8; }
QPushButton:disabled { background: #F1F5F9; color: #94A3B8; }
QPushButton#primaryButton { background: #0F766E; color: #FFFFFF; }
QPushButton#primaryButton:hover { background: #0D9488; }
QPushButton#primaryButton:pressed { background: #115E59; }
QPushButton#primaryButton:disabled { background: #99D5CE; color: #F0FDFA; }
QPushButton#secondaryButton {
    background: #FFFFFF; color: #0F172A; border: 1px solid #CBD5E1;
}
QPushButton#secondaryButton:hover { background: #F1F5F9; border-color: #94A3B8; }
QPushButton#secondaryButton:disabled { background: #F8FAFC; color: #94A3B8; border-color: #E2E8F0; }
QPushButton#dangerButton {
    background: #FFFFFF; color: #B91C1C; border: 1px solid #FCA5A5;
}
QPushButton#dangerButton:hover { background: #FEF2F2; border-color: #F87171; }
QPushButton#dangerButton:disabled { color: #FCA5A5; border-color: #FEE2E2; background: #FFF5F5; }
QPushButton#linkButton {
    background: transparent; color: #0F766E; border: none; padding: 4px 6px;
    font-weight: 600; text-align: left;
}
QPushButton#linkButton:hover { color: #0D9488; text-decoration: underline; }
QPushButton#smallButton { padding: 6px 10px; font-size: 9pt; }
QPushButton#pdfToolButton {
    background: #FFFFFF; color: #334155; border: 1px solid #CBD5E1;
    border-radius: 6px; padding: 4px 9px; font-size: 9pt;
}
QPushButton#pdfToolButton:hover { background: #F1F5F9; }
QPushButton#pdfToolButton:disabled { color: #94A3B8; background: #F8FAFC; }

QTableWidget, QListWidget {
    background: #FFFFFF; alternate-background-color: #F8FAFC;
    gridline-color: #E2E8F0; border: 1px solid #E2E8F0; border-radius: 8px;
    selection-background-color: #CCFBF1; selection-color: #0F172A; outline: 0;
}
QTableWidget::item { padding: 5px 6px; }
QListWidget::item { padding: 8px 9px; border-bottom: 1px solid #F1F5F9; }
QListWidget::item:selected { background: #CCFBF1; color: #0F172A; }
QHeaderView::section {
    background: #F1F5F9; color: #475569; padding: 8px 6px; border: none;
    border-bottom: 1px solid #CBD5E1; font-weight: 700; font-size: 9pt;
}
QTableCornerButton::section { background: #F1F5F9; border: none; }

QTabWidget::pane {
    border: 1px solid #E2E8F0; border-radius: 9px; background: #FFFFFF; top: -1px;
}
QTabBar::tab {
    background: #E2E8F0; color: #475569; padding: 8px 14px;
    border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 3px;
    font-weight: 600;
}
QTabBar::tab:selected { background: #FFFFFF; color: #0F766E; }

QGroupBox {
    border: 1px solid #E2E8F0; border-radius: 10px; margin-top: 13px;
    padding-top: 12px; font-weight: 600; background: #FFFFFF;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #0F766E;
}

QProgressBar {
    background: #E2E8F0; border: none; border-radius: 6px; height: 10px;
    text-align: center; color: transparent;
}
QProgressBar::chunk { background: #0F766E; border-radius: 6px; }

QScrollBar:vertical { background: transparent; width: 11px; margin: 2px; }
QScrollBar::handle:vertical { background: #CBD5E1; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #94A3B8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 2px; }
QScrollBar::handle:horizontal { background: #CBD5E1; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QSplitter::handle { background: #E2E8F0; width: 6px; }
QStatusBar { background: #FFFFFF; color: #64748B; border-top: 1px solid #E2E8F0; }
QStatusBar::item { border: none; }
QMenu { background: #FFFFFF; border: 1px solid #CBD5E1; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 4px; }
QMenu::item:selected { background: #CCFBF1; color: #0F172A; }
"""


def apply_theme(app: QApplication) -> None:
    if sys.platform == "win32":
        font = QFont("Segoe UI", 10)
    else:
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        if font.pointSize() > 0:
            font.setPointSize(11)
    app.setFont(font)
    app.setStyleSheet(QSS)
