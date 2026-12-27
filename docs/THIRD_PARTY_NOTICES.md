# Componenti di terze parti e licenze

Medical OCR è distribuito con i componenti elencati di seguito. Le versioni
sono quelle usate per la build Windows 1.0.0. Le licenze complete sono
disponibili presso i rispettivi progetti; i file di licenza inclusi nella
distribuzione si trovano nella cartella `Documentazione`.

| Componente | Versione | Licenza | Progetto |
|---|---|---|---|
| Tesseract OCR | 5.4.0.20240606 | Apache License 2.0 | https://github.com/tesseract-ocr/tesseract |
| Modelli OCR `tessdata_best` (`ita`, `eng`) e `osd` | revisione corrente al 2026-12-27 | Apache License 2.0 | https://github.com/tesseract-ocr/tessdata_best |
| Qt / PySide6 Essentials | 6.12.1 | LGPL-3.0 (oppure GPL-3.0 / licenza commerciale Qt) | https://www.qt.io/qt-6/licensing |
| PyMuPDF | 1.28.2 | AGPL-3.0 oppure licenza commerciale Artifex | https://pymupdf.readthedocs.io/en/latest/about.html |
| OpenCV (opencv-python-headless) | 5.1.0.95 | Apache License 2.0 | https://opencv.org/license/ |
| NumPy | 2.5.5 | BSD-3-Clause | https://numpy.org/ |
| openpyxl | 3.1.5 | MIT | https://openpyxl.readthedocs.io/ |
| PyInstaller (strumento di build) | 6.22.3 | GPL-2.0-or-later con eccezione per il bootloader | https://pyinstaller.org/en/stable/license.html |
| Inno Setup (strumento di build) | 6.7.3 | Inno Setup License | https://jrsoftware.org/isinfo.php |
| pytest (solo sviluppo/test) | 9.0.2 | MIT | https://pytest.org/ |
| ReportLab (solo generazione PDF sintetici di test) | 4.4.10 | BSD | https://www.reportlab.com/ |
| Pillow (solo sviluppo/test e icona) | 13.0.0 | MIT-CMU (HPND) | https://python-pillow.org/ |

## Note importanti per la distribuzione

### PyMuPDF è AGPL-3.0

PyMuPDF è distribuito sotto GNU Affero General Public License v3 (AGPL-3.0)
oppure, in alternativa, sotto licenza commerciale Artifex. L'uso interno non
comporta distribuzione a terzi; **se Medical OCR viene distribuito a terzi**,
occorre rispettare la AGPL-3.0 (inclusa la messa a disposizione del codice
sorgente corrispondente) oppure acquistare una licenza commerciale Artifex.
Questa nota non è un parere legale: valutare la licenza prima di distribuire
l'applicazione.

### Qt / PySide6 è LGPL-3.0

La distribuzione include le librerie Qt caricate dinamicamente. In caso di
distribuzione a terzi valgono gli obblighi LGPL-3.0 (avvisi, licenza, possibilità
di sostituire le librerie). Per un prodotto commerciale valutare anche una
licenza Qt commerciale.

### Tesseract e modelli OCR

Tesseract OCR e i modelli `tessdata_best` sono distribuiti con Apache License
2.0. Il testo della licenza è incluso in `vendor/tesseract/LICENSE-tesseract.txt`
e viene copiato in `Documentazione/LICENSE-Tesseract.txt` dalla build Windows.

### Marchi

I nomi dei prodotti e dei progetti citati sono marchi dei rispettivi
proprietari. Medical OCR non è affiliato a Tesseract, Qt, Artifex, OpenCV,
Microsoft o Apple.

