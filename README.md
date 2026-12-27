# Medical OCR

Applicazione desktop **offline** per leggere referti e analisi di laboratorio in
PDF, riconoscere testo e numeri con OCR locale, ricostruire le tabelle e
conservare tutti i risultati in **un unico file Excel permanente**.

Un solo codice sorgente Python per Windows e macOS: PySide6, Tesseract OCR 5,
OpenCV, PyMuPDF e OpenPyXL. Nessuna API esterna, nessun cloud, nessuna
telemetria, nessuna connessione a Internet durante l'uso.

![Archivio storico di Medical OCR](sample_data/screenshots/01_archivio.png)

## Stato della consegna

| Ambito | Stato |
|---|---|
| **Windows 10 Pro** (macchina di sviluppo) | Implementata, testata, eseguibili e installer `.exe` costruiti e verificati |
| **macOS 15+** `.app` / `.dmg` | DMG **arm64** e **x86_64** costruiti con GitHub Actions, 96 test superati su entrambi i runner e Release `v1.0.0` pubblicata. Collaudo manuale su un Mac fisico non eseguito |
| **PDF sanitari reali** | Non ancora forniti. Precisione misurata solo su referti **sintetici**; strumento di benchmark pronto per i PDF reali |
| **Offline / privacy** | Bundle con Tesseract e modelli `ita`/`eng`/`osd`; test statico che vieta import di librerie di rete o telemetria |

Non viene dichiarato testato ciò che non lo è: vedi
[docs/TEST_REPORT.md](docs/TEST_REPORT.md) per l'elenco puntuale di test,
verifiche e limiti.

## Funzionalità

- Importazione di più PDF, anche multipagina, con trascinamento o selezione.
- Riconoscimento automatico di pagine digitali (livello testo) e scansioni (OCR
  Tesseract 5, 300 DPI, modelli `tessdata_best` italiano e inglese).
- Ricostruzione tabelle con tre strategie: tabelle native PyMuPDF, griglia
  OpenCV, colonne da intestazioni/spaziatura.
- Estrazione di esame, valore, unità, intervallo di riferimento e data.
- Data documento con priorità a prelievo/esame e esclusione della data di
  nascita; nessuna data inventata.
- Archivio Excel con fogli `RISULTATI`, `DOCUMENTI`, `TESTO_OCR`, `CORREZIONI`,
  `IMPOSTAZIONI`.
- Identificativi univoci, hash SHA-256, nessuna duplicazione automatica.
- Conservazione del testo OCR originale, dei valori OCR originali e dello
  storico delle correzioni.
- Backup automatico **prima di ogni modifica** e backup manuale; salvataggio
  atomico con verifica del file temporaneo.
- Ripristino dei backup con backup `pre-ripristino` e controllo di integrità.
- Interfaccia con archivio storico ricercabile, coda di importazione, verifica
  affiancata al PDF, correzione campi, stato di verifica, note manoscritte e
  risultati manuali.
- **Nessuna correzione clinica basata sulla plausibilità**: un valore fuori
  intervallo viene conservato esattamente com'è.

### Anteprima della verifica

![Verifica e correzione con PDF affiancato](sample_data/screenshots/03_verifica.png)

## Privacy e funzionamento offline

- Tutto viene elaborato sul computer: OCR, tabelle, archivio e backup.
- L'app non importa `requests`, `urllib`, `http`, `socket`, librerie cloud o
  SDK di telemetria (controllo statico nei test).
- Tesseract, le DLL e i modelli OCR sono inclusi nella distribuzione: nessun
  download al primo avvio.
- La configurazione locale contiene solo il percorso dell'archivio.
- Le nuove cartelle archivio in OneDrive, Dropbox, iCloud, Google Drive,
  Nextcloud e simili vengono rifiutate; un archivio già esistente in una
  cartella cloud viene segnalato con un avviso.
- PDF, Excel e backup restano nella cartella locale scelta dall'utente.

## Installazione su Windows

### Versione portabile (verificata, consigliata)

1. Estrarre `dist\MedicalOCR-Portabile-1.0.0.zip` in una cartella locale.
2. Avviare `MedicalOCR\MedicalOCR.exe`.

La cartella `MedicalOCR` può anche essere copiata direttamente da
`dist\MedicalOCR`. Contiene eseguibili, dipendenze, Tesseract, modelli OCR e
documentazione (`Documentazione\UTENTE.md`). `MedicalOCR-CLI.exe` offre i
comandi di diagnostica e automazione. Questa distribuzione è stata avviata e
verificata (vedi [docs/TEST_REPORT.md](docs/TEST_REPORT.md)).

### Installer Inno Setup (costruito, da completare il collaudo su desktop)

File: `dist\installer\MedicalOCR-Setup-1.0.0.exe`.

L'installer è impostato per installare per utente in
`%LOCALAPPDATA%\Programs\MedicalOCR` (senza privilegi di amministratore), creare
i collegamenti nel menu Start e, se richiesto, sul desktop, e includere
eseguibili, Tesseract, modelli OCR e documentazione.

**Stato della verifica:** la build Inno Setup è riuscita e la fase di copia dei
file è stata verificata, ma nell'ambiente di automazione la creazione dei
collegamenti Start Menu e della chiave di disinstallazione è stata bloccata da
«Accesso negato»; l'installer ha quindi eseguito il rollback. Il collaudo
completo di installazione e disinstallazione va ripetuto su un normale desktop
Windows. In caso di problemi usare la versione portabile qui sopra. Dettagli in
[docs/TEST_REPORT.md](docs/TEST_REPORT.md).

```text
dist\installer\MedicalOCR-Setup-1.0.0.exe
```

Gli eseguibili non sono firmati con un certificato di code signing: Windows può
mostrare SmartScreen ("Windows ha protetto il PC"). In tal caso verificare
l'origine del file e scegliere «Ulteriori informazioni» → «Esegui comunque».
Per una distribuzione pubblica è consigliabile firmare installer ed eseguibili.

### Installazione in alternativa

La build può essere copiata manualmente:

```text
dist\MedicalOCR\  →  avviare MedicalOCR.exe
```

### Primo avvio

1. Scegliere una cartella **locale** (non sincronizzata) e premere **Crea nuovo
   archivio**.
2. L'app crea `MedicalOCR_Archivio.xlsx`, la cartella `PDF` e la cartella
   `backup`.
3. Nei successivi avvii lo stesso file viene riaperto automaticamente. Se non
   viene trovato, l'app non crea un archivio vuoto al suo posto: chiede cosa
   fare.

Guida completa: [docs/UTENTE.md](docs/UTENTE.md).

## Guida rapida

1. **Importa PDF** → trascina i file → **Avvia importazione**.
2. **Verifica e correzione** → scegli il documento → seleziona un risultato →
   confronta con il PDF a sinistra → correggi → **Salva correzione** oppure
   **Segna come verificato**.
3. **Archivio storico** → cerca e filtra i risultati; doppio clic per aprire la
   verifica.
4. **Backup e archivio** → crea un backup manuale, controlla l'integrità,
   ripristina un backup.

Stati di verifica: `Da verificare` (giallo), `Da controllare` (rosso chiaro,
confidenza OCR < 0,65), `Verificato` (verde chiaro).

## Excel permanente

Il file `MedicalOCR_Archivio.xlsx` è l'unico database; non serve esportare
nulla a fine sessione.

| Foglio | Contenuto |
|---|---|
| `RISULTATI` | esame, valore, unità, intervallo, data, documento, pagina, stato, confidenza, origine, originali OCR, correzione manuale, note, date |
| `DOCUMENTI` | ID, nome file, hash SHA-256, date, pagine, dimensione, copia PDF, motore OCR, lingua, DPI, nota manoscritta |
| `TESTO_OCR` | testo OCR integrale per pagina (segmentato se molto lungo) |
| `CORREZIONI` | storico campo per campo delle modifiche |
| `IMPOSTAZIONI` | versione della struttura (1.0), ID archivio, date, impostazioni OCR |

Dettagli su colonne, protocollo di scrittura e integrità:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> Non modificare a mano intestazioni o struttura dei fogli. Se Excel tiene
> aperto l'archivio, l'app non lo sovrascrive: mostra un errore e lascia il file
> precedente intatto. Chiudere Excel prima di salvare.

## Sviluppo

Ambiente verificato in questa consegna: **Windows 10 Pro 19045, Python 3.15.3**,
PySide6-Essentials 6.12.1, PyMuPDF 1.28.2, openpyxl 3.1.5,
opencv-python-headless 5.1.0.95, NumPy 2.5.5, Tesseract 5.4.0.20240606,
PyInstaller 6.22.3, Inno Setup 6.7.3.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
.\.venv\Scripts\python.exe -m medical_ocr
```

`vendor/tesseract` deve contenere `tesseract.exe`, le DLL e
`tessdata/{ita,eng,osd}.traineddata`. In questa consegna è già popolato
(Tesseract 5.4.0 + modelli `tessdata_best`).

Avvio da sorgente:

```powershell
.\.venv\Scripts\python.exe -m medical_ocr            # GUI
.\.venv\Scripts\python.exe -m medical_ocr --help     # CLI
.\.venv\Scripts\python.exe -m pytest -q              # test
```

## Test

La suite `pytest` comprende test su:

- date e normalizzazione;
- classificazione intestazioni, tabelle con/senza griglia, split
  unità/intervallo, fallback testuale, casi senza falsi positivi;
- archivio Excel: creazione, import, duplicati, correzioni, storico, note,
  risultati manuali, backup, ripristino, corruzione, schema non supportato,
  fallimento simulato del salvataggio, testo OCR lungo;
- pipeline OCR su due PDF sintetici (scansionato e digitale) con ground truth;
- flusso CLI completo;
- GUI offscreen: navigazione, ricerca, PDF affiancato, correzione, nota,
  importazione con worker reale, duplicati, backup manuale, integrità, primo
  avvio, protezione delle modifiche non salvate;
- benchmark e assenza statica di import di librerie di rete/telemetria.

Ultima esecuzione: **96 test superati, 0 falliti** (48,6 s). Dettagli, metriche
di precisione e verifiche non eseguite: [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## PDF reali e benchmark

I PDF sintetici sono generati da
[scripts/sample_factory.py](scripts/sample_factory.py) (nessun dato di paziente
reale). Per misurare la precisione su un PDF reale, senza modificare l'archivio:

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_pdf.py `
  --pdf "C:\test\referto.pdf" `
  --ground-truth "C:\test\referto_ground_truth.csv" `
  --expected-date "2026-03-15" `
  --json "C:\test\referto_benchmark.json"
```

Il CSV di ground truth ha intestazioni `pagina;esame;valore;unita;intervallo;data`
(separatore `;`, `,` o tab rilevato automaticamente; è accettato anche JSON).
Il report riporta TP/FP/FN, precision/recall/F1, accuratezza per campo e
diffomnità riga per riga. Esempi pronti:
`sample_data/ground_truth_emocromo_rossi.csv`,
`sample_data/ground_truth_digitale_bianchi.csv`.

## Distribuzione

### Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Clean
```

Lo script costruisce `dist\MedicalOCR` (eseguibili + dipendenze) e
`dist\installer\MedicalOCR-Setup-1.0.0.exe`. Dettagli e verifica dell'installer:
[docs/TEST_REPORT.md](docs/TEST_REPORT.md).

### macOS

La build macOS è stata prodotta con GitHub Actions (run `52159142942`, 27
dicembre 2026) e pubblicata nella Release **v1.0.0**. Entrambi i job, Apple
Silicon e Intel, hanno superato i 96 test e caricato il rispettivo DMG. Non è
stato eseguito un collaudo manuale su un Mac fisico.

| Mac | Download diretto |
|---|---|
| Apple Silicon (arm64) | https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/download/v1.0.0/MedicalOCR-1.0.0-arm64.dmg |
| Intel (x86_64) | https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/download/v1.0.0/MedicalOCR-1.0.0-x86_64.dmg |

Release completa: https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/tag/v1.0.0

- Installazione passo passo su Mac:
  [docs/INSTALLAZIONE_MAC.md](docs/INSTALLAZIONE_MAC.md);
- Workflow GitHub Actions e sua esecuzione:
  [docs/GITHUB_ACTIONS_MAC.md](docs/GITHUB_ACTIONS_MAC.md);
- pacchetto sorgente scaricabile: `dist/MedicalOCR-Sorgente-1.0.0.zip`;
- procedura tecnica, firma e notarizzazione:
  [docs/MACOS_BUILD.md](docs/MACOS_BUILD.md).

## Limiti noti

- Precisione non ancora misurata su referti reali; l'OCR può sbagliare cifre,
  apici o unità (es. `10^6/µL` → `1076/uL`). Tali valori vengono mostrati così
  come letti e sono correggibili a mano.
- Nomi di esami su più righe, tabelle senza intestazione, colonne molto
  ravvicinate o scansioni di bassa qualità possono richiedere interventi
  manuali.
- Le annotazioni manoscritte non vengono riconosciute automaticamente: sono
  visibili nel PDF e trascrivibili nella scheda dedicata.
- I PDF protetti da password non sono supportati.
- Non è un dispositivo medico e non fornisce interpretazioni cliniche.
- I DMG macOS sono stati costruiti e testati automaticamente con GitHub Actions,
  ma non sono firmati/notarizzati e non sono stati collaudati manualmente su un
  Mac fisico.
- L'installer e gli eseguibili Windows non sono firmati con certificato di
  code signing.
- PyMuPDF è AGPL-3.0 (o licenza commerciale): per distribuire l'app a terzi
  vanno rispettati gli obblighi di licenza. Vedi
  [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md).

## Struttura del progetto

```text
src/medical_ocr/          codice applicativo (GUI, CLI, OCR, archivio)
  extraction/             Tesseract, tabelle, PDF
  ui/                     pagine e widget PySide6
  resources/              icona
.github/workflows/        build macOS automatica con GitHub Actions
tests/                    suite pytest
scripts/                  generazione campioni, benchmark, build Windows/macOS
packaging/                spec PyInstaller, installer Inno Setup, launcher
vendor/tesseract/         Tesseract 5 + modelli OCR (Windows; macOS via script)
sample_data/              PDF sintetici, archivio demo, screenshot, ground truth
docs/                     guida utente, architettura, test, build macOS, licenze
```
