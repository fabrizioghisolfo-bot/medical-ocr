"""Avvio dell'applicazione desktop Medical OCR."""

from __future__ import annotations

import sys
import traceback
import os
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from .config import AppConfig, ConfigError, load_config, mark_archive_opened
from .constants import APP_ID, APP_NAME, APP_VERSION
from .excel_store import ArchiveStore
from .path_utils import config_dir, configure_platform_app_identity, now_iso
from .ui.main_window import MainWindow
from .ui.setup_dialog import SetupDialog
from .ui.theme import app_icon, apply_theme


def _reserve_crash_log(text: str) -> Path | None:
    try:
        log_dir = config_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        target = log_dir / "crash.log"
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(f"\n===== {now_iso()} =====\n{text}\n")
        return target
    except Exception:  # noqa: BLE001
        return None


def _install_exception_hook() -> None:
    """Registra errori imprevisti senza chiudere silenziosamente l'app."""

    if getattr(sys, "frozen", False) is False and getattr(_install_exception_hook, "_installed", False):
        return

    def hook(exc_type, exc, tb) -> None:  # type: ignore[no-untyped-def]
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log_path = _reserve_crash_log(text)
        print(text, file=sys.stderr)
        try:
            detail = f"{exc_type.__name__}: {exc}"
            if len(detail) > 600:
                detail = detail[:600] + "…"
            where = f"\nDettagli tecnici salvati in: {log_path}" if log_path else ""
            QMessageBox.critical(
                None,
                "Errore imprevisto",
                "Si è verificato un errore imprevisto. L'applicazione tenterà di restare aperta.\n"
                "I dati già salvati nell'archivio Excel non vengono modificati se non compare "
                "un messaggio di salvataggio riuscito.\n\n"
                f"{detail}{where}",
            )
        except Exception:  # noqa: BLE001
            pass

    sys.excepthook = hook
    _install_exception_hook._installed = True  # type: ignore[attr-defined]


def _resolve_archive() -> tuple[ArchiveStore | None, AppConfig | None]:
    """Riapre l'archivio configurato o chiede all'utente cosa fare.

    Non crea mai automaticamente un nuovo archivio se quello configurato manca
    o non è leggibile; in tal caso l'utente deve scegliere esplicitamente.
    """

    reason = ""
    previous_path: Path | None = None
    try:
        config = load_config()
    except ConfigError as exc:
        config = None
        reason = (
            f"La configurazione locale non è leggibile ({exc}).\n\n"
            "Nessun nuovo archivio è stato creato automaticamente. Scegli un archivio "
            "esistente con «Apri archivio» oppure creane esplicitamente uno nuovo."
        )
    if config is not None:
        archive_path = config.archive_file
        if not archive_path.exists():
            previous_path = archive_path
            reason = (
                f"L'archivio configurato non è stato trovato:\n{archive_path}\n\n"
                "Nessun nuovo archivio è stato creato automaticamente. Scegli se aprirlo "
                "da un'altra posizione (o da un backup) oppure se creare esplicitamente "
                "un nuovo archivio."
            )
        else:
            try:
                store = ArchiveStore.open_archive(archive_path)
                return store, config
            except Exception as exc:  # noqa: BLE001
                previous_path = archive_path
                reason = (
                    f"L'archivio configurato non è apribile:\n{archive_path}\n\n{exc}\n\n"
                    "Nessun nuovo archivio è stato creato automaticamente e nessun dato è "
                    "stato modificato. Puoi aprire un backup o un altro archivio dalla "
                    "finestra seguente."
                )

    dialog = SetupDialog(reason, suggested_archive_path=previous_path)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None, None
    if dialog.store is None or dialog.config is None:
        return None, None
    try:
        mark_archive_opened(dialog.config)
    except Exception:  # noqa: BLE001
        pass
    return dialog.store, dialog.config


def main(argv: list[str] | None = None) -> int:
    configure_platform_app_identity()
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(sys.argv if argv is None else argv))
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_ID)
    app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(app_icon())
    apply_theme(app)
    _install_exception_hook()

    store, config = _resolve_archive()
    if store is None or config is None:
        return 0
    window = MainWindow(store, config)
    window.show()
    # Modalità di verifica automatica usata dai test di packaging: apre la
    # finestra reale, lascia elaborare gli eventi e chiude con codice 0.
    if os.environ.get("MEDICAL_OCR_SMOKE_TEST") == "1":
        QTimer.singleShot(1800, app.quit)
    return int(app.exec())


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
