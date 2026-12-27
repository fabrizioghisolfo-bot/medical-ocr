# Build macOS (.app / .dmg)

> **Stato: procedura eseguita con successo tramite GitHub Actions il 27
> dicembre 2026** sui runner `macos-15` (arm64) e `macos-15-intel` (x86_64):
> 96 test superati su entrambi, `.app` e `.dmg` prodotti e pubblicati nella
> Release `v1.0.0`. Non è stato eseguito un collaudo manuale su un Mac fisico;
> firma Developer ID e notarizzazione non sono configurate.

L'applicazione usa lo stesso codice sorgente della versione Windows
(`src/medical_ocr`), lo stesso spec PyInstaller
(`packaging/medical_ocr.spec`) e gli stessi modelli OCR.

Per costruire il DMG **senza un Mac** è disponibile il workflow
`.github/workflows/build-macos.yml` per GitHub Actions, descritto in
[GITHUB_ACTIONS_MAC.md](GITHUB_ACTIONS_MAC.md). Il workflow usa
micromamba/conda-forge per Tesseract, perché Homebrew non fornisce più
bottiglie precompilate per macOS Intel.

## 1. Requisiti

- **macOS 15 Sequoia o successivo** (Apple Silicon o Intel, in base alla
  macchina di build). I pin correnti richiedono questo minimo: OpenCV 5.1
  fornisce wheel `macosx_15_0` e PySide6 6.12 wheel `macosx_14_0_universal2`.
- Xcode Command Line Tools: `xcode-select --install`.
- Homebrew (per Python) oppure Python 3.13 installato diversamente.
- Python 3.12 o 3.13 (in questa consegna la versione Windows testata è Python
  3.15.3). La build macOS è stata eseguita con Python 3.13.
- Tesseract 5: sul runner CI viene installato con micromamba/conda-forge. In
  locale su Apple Silicon funziona `brew install tesseract`; su Intel usare
  micromamba/conda-forge e `TESSERACT_BIN=/percorso/bin/tesseract`.
- Inno Setup non serve su macOS.

## 2. Preparazione dell'ambiente

```bash
cd /percorso/medical-ocr
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
brew install tesseract
```

Per verificare le dipendenze:

```bash
python -c "import PySide6, pymupdf, cv2, openpyxl, numpy, PyInstaller; print('OK')"
tesseract --version
```

## 3. Tesseract e modelli OCR per il bundle

```bash
bash scripts/prepare_tesseract_macos.sh
```

Lo script:

- copia l'eseguibile `tesseract` in `vendor/tesseract/`;
- copia i modelli `ita`, `eng`, `osd` (o li scarica solo durante la build se
  non sono già presenti);
- raccoglie ricorsivamente le librerie dinamiche non di sistema e le copia in
  `vendor/tesseract/lib/`;
- riscrive i percorsi con `install_name_tool` (`@loader_path/lib/...`),
  rifirma le librerie ad-hoc e fallisce se restano dipendenze assolute
  Homebrew.

È un passaggio di **sviluppo/build**: a runtime l'app usa solo la copia
inclusa e non scarica nulla.

## 4. Build

```bash
bash scripts/build_macos.sh
```

Lo script:

1. controlla le dipendenze Python;
2. richiama `prepare_tesseract_macos.sh`;
3. genera `packaging/MedicalOCR.icns` da `src/medical_ocr/resources/app.png`;
4. esegue `python -m PyInstaller --noconfirm --clean packaging/medical_ocr.spec`;
5. cerca `MedicalOCR.app` in `dist/`;
6. copia la documentazione in `Contents/Resources/Documentazione/`;
7. verifica la CLI inclusa, se presente;
8. firma il bundle (ad-hoc di default, oppure Developer ID);
9. crea `dist/MedicalOCR-1.0.0.dmg` con il collegamento ad Applicazioni.

Variabili utili:

```bash
PYTHON=python3.12 bash scripts/build_macos.sh
CODESIGN_IDENTITY="Developer ID Application: Nome (TEAMID)" bash scripts/build_macos.sh
```

Output attesi:

- `dist/MedicalOCR.app`
- `dist/MedicalOCR-1.0.0.dmg`

Se PyInstaller colloca il bundle in una sottocartella di `dist/`, lo script lo
individua e stampa il percorso effettivo.

## 5. Firma e notarizzazione

La firma ad-hoc (`codesign --sign -`) è sufficiente per l'uso locale, ma un
`.dmg` distribuito ad altri utenti via Internet richiede in genere:

1. certificato **Developer ID Application**;
2. firma con hardened runtime:

   ```bash
   CODESIGN_IDENTITY="Developer ID Application: ..." bash scripts/build_macos.sh
   ```

3. notarizzazione:

   ```bash
   xcrun notarytool submit dist/MedicalOCR-1.0.0.dmg \
     --apple-id "..." --team-id "..." --password "..." --wait
   xcrun stapler staple dist/MedicalOCR-1.0.0.dmg
   spctl --assess --type execute --verbose dist/MedicalOCR.app
   ```

Senza firma/notarizzazione, Gatekeeper può mostrare un avviso o bloccare
l'apertura. Non inserire credenziali Apple nello repository.

## 6. Architetture

Lo spec non imposta `target_arch`: la build produce l'architettura nativa
della macchina su cui viene eseguita (Apple Silicon o Intel). Per distribuire
entrambe le architetture bisogna costruire su ciascuna architettura oppure
adattare lo spec per un bundle universale, verificando che tutte le dipendenze
(Tesseract, Qt, OpenCV, PyMuPDF) siano universali. Questa configurazione non è
stata preparata né testata.

## 7. Collaudo minimo da eseguire su macOS

Solo dopo aver eseguito questi controlli la versione Mac può essere dichiarata
funzionante:

1. `dist/MedicalOCR.app` si apre con doppio clic su macOS 15 o successivo.
2. Al primo avvio viene proposta la creazione di un archivio locale.
3. La sezione Importa PDF mostra «OCR locale pronto» con Tesseract 5 e i
   modelli `ita`/`eng`.
4. Importare un PDF sintetico (`sample_data/Referto_Emocromo_Rossi_scansionato.pdf`)
   e uno digitale; verificare date, risultati e assenza di duplicati.
5. Aprire la schermata di verifica: il PDF è visibile a sinistra e i risultati a
   destra; salvare una correzione e controllare il backup.
6. Chiudere e riaprire l'app: l'archivio configurato viene riaperto.
7. Eseguire `pytest` nell'ambiente macOS.
8. Aprire il `.dmg` su un Mac diverso da quello di build e verificare Gatekeeper
   e la presenza dei modelli OCR (nessun download al primo avvio).

## 8. Limiti noti della procedura

- Lo script di rilocazione delle librerie Tesseract e la parte `BUNDLE` dello
  spec non sono stati eseguiti in questa sede.
- Le wheel dei pin correnti sono state verificate su PyPI per macOS 15 sia
  arm64 sia x86_64 con Python 3.13 (PySide6-Essentials 6.12.1, PyMuPDF 1.28.2,
  openpyxl 3.1.5, opencv-python-headless 5.1.0.95, NumPy 2.5.5). Non è stata
  verificata l'installazione su un Mac reale.
- Non è configurata la notarizzazione automatica né un bundle universale.
- Le icone `.icns` vengono generate da un PNG 256×256; per una distribuzione
  commerciale è consigliabile un set di icone a risoluzione maggiore.
- Se una futura versione di Tesseract/Homebrew usa dipendenze `@rpath` non
  risolvibili, `prepare_tesseract_macos.sh` termina con errore e va adattato
  dopo aver ispezionato `otool -L`.
