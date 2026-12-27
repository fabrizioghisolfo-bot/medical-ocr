"""Entry point per PyInstaller.

PyInstaller esegue lo script di ingresso come modulo top-level: importare
``medical_ocr.__main__`` come pacchetto evita l'errore di import relativo.
"""

from medical_ocr.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())

