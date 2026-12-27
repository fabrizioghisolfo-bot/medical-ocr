# Rapporto di test e verifica — Medical OCR 1.0.0

Data delle verifiche: 27 dicembre 2026.

## 1. Ambiente

| Voce | Valore |
|---|---|
| Sistema | Microsoft Windows 10 Pro, versione 10.0.19045, 64 bit |
| Python | 3.15.3 (`.venv` del progetto) |
| PySide6 | PySide6-Essentials 6.12.1 |
| PyMuPDF | 1.28.2 |
| openpyxl | 3.1.5 |
| OpenCV | opencv-python-headless 5.1.0.95 |
| NumPy | 2.5.5 |
| Tesseract | 5.4.0.20240606 (UB Mannheim), modelli `tessdata_best` `ita` e `eng`, `osd` |
| PyInstaller | 6.22.3 |
| Inno Setup | 6.7.3 |
| Test | `pytest 9.0.2` |

Comando: `.\.venv\Scripts\python.exe -m pytest -q`.

## 2. Esito della suite automatica

**96 test superati, 0 falliti**, in 48,55 secondi; un solo warning di
deprecazione interno a PyMuPDF (`typing.ByteString`), non bloccante.

Aree coperte:

| Area | Cosa viene verificato |
|---|---|
| Date | preferenza prelievo/referto, esclusione nascita, date impossibili, formati italiani, normalizzazione input |
| Tabelle | intestazioni e sinonimi, più sezioni, tabelle senza intestazione, split valore/unità/intervallo, ordine parole, fallback testuale, nessun falso positivo su date/note |
| Archivio | creazione, fogli e impostazioni, import, backup preventivo, hash duplicato anche con nome diverso, correzioni e storico, stato, note, risultati manuali, riapertura, ripristino, corruzione, schema non supportato, fallimento simulato del salvataggio, testo OCR lungo senza perdita |
| OCR | Tesseract 5 con modelli ita/eng; scansione multipagina; PDF digitale multipagina; confronto con ground truth; PDF vuoto o mancante |
| CLI | flusso completo creazione → import → duplicati → ricerca → statistiche → integrità; backup e ripristino; un file errato non blocca gli altri |
| GUI offscreen | navigazione, ricerca/filtri, PDF affiancato, cambio pagina e testo OCR, correzione, stato verificato, nota, import con worker reale, duplicati, backup manuale, integrità, primo avvio, riapertura archivio, protezione modifiche non salvate |
| Privacy | controllo AST: nessun import di librerie di rete/telemetria; nessuna stringa di endpoint/telemetria nel codice runtime |
| Benchmark | caricamento CSV/JSON, metriche TP/FP/FN e accuratezza campi, risultato atteso sul PDF sintetico |

## 3. Precisione sui PDF sintetici

I PDF sono generati da `scripts/sample_factory.py`; **non contengono dati di
pazienti reali**. Le scansioni hanno rumore gaussiano, JPEG e rotazione fino a
0,18°; il documento digitale contiene tabelle native.

### 3.1 Referto scansionato (2 pagine, OCR)

Comando:

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_pdf.py `
  --pdf sample_data\Referto_Emocromo_Rossi_scansionato.pdf `
  --ground-truth sample_data\ground_truth_emocromo_rossi.csv `
  --expected-date 2026-03-15 --quiet
```

| Metrica | Risultato |
|---|---|
| Righe attese / estratte | 17 / 17 |
| TP / FP / FN | 17 / 0 / 0 |
| Precision / Recall / F1 | 100% / 100% / 100% |
| Esame | 17/17 (100%) |
| Valore | 17/17 (100%) |
| Unità | 15/17 (88,2%) |
| Intervallo (confronto tipografico) | 17/17 (100%) |
| Data riga | 17/17 (100%) |
| Data documento | 2026-03-15 attesa, 2026-03-15 trovata |

Due unità sono state lette male dall'OCR: l'apice di `10^6/µL` e `10^3/µL` è
diventato `1076/uL` e `1073/uL`. Sono errori reali mostrati all'utente e
correggibili; l'app non li ha modificati. Valori e intervalli, compreso
`Colesterolo LDL 118` con intervallo `< 115`, sono stati conservati.

Report completo: `sample_data/benchmark_emocromo_rossi.txt` e `.json`.

### 3.2 Referto digitale (2 pagine, testo incorporato)

Comando:

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_pdf.py `
  --pdf sample_data\Referto_Digitale_Bianchi.pdf `
  --ground-truth sample_data\ground_truth_digitale_bianchi.csv `
  --expected-date 2026-04-02 --quiet
```

| Metrica | Risultato |
|---|---|
| Righe attese / estratte | 18 / 18 |
| TP / FP / FN | 18 / 0 / 0 |
| Precision / Recall / F1 | 100% / 100% / 100% |
| Esame, valore, unità, intervallo, data | 18/18 ciascuno (100%) |
| Data documento | 2026-04-02 attesa, 2026-04-02 trovata |

Report completo: `sample_data/benchmark_digitale_bianchi.txt` e `.json`.

### 3.3 Cosa questi numeri non dimostrano

- Non dimostrano la precisione su referti reali, che non sono stati forniti.
- I campioni sono puliti e con layout regolari; scan reali possono avere
  fotocopie, timbri, pieghe, tabelle irregolari, caratteri diversi.
- La copertura è di due documenti sintetici (35 righe); non è una validazione
  clinica né una stima statistica generale.

Lo strumento per ripetere la misura su PDF reali è
`scripts/benchmark_pdf.py`. La procedura è descritta in
`docs/ARCHITECTURE.md`.

## 4. Verifica del bundle Windows

### 4.1 Build

Comando:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Clean
```

Esito: completato con successo.

- `dist\MedicalOCR`: 426,9 MB, 306 file; `MedicalOCR.exe` (GUI, 5,9 MB),
  `MedicalOCR-CLI.exe` (console, 5,9 MB), `_internal` con dipendenze,
  Tesseract e modelli OCR.
- `dist\installer\MedicalOCR-Setup-1.0.0.exe`: 119,3 MB.
- `dist\MedicalOCR-Portabile-1.0.0.zip`: 164,7 MB; test di integrità ZIP
  superato (60 cartelle, 306 file).
- I duplicati dei DLL Tesseract, il fallback OpenGL software di Qt, il DLL
  ffmpeg di OpenCV e Pillow sono stati esclusi/rimossi dal bundle.

### 4.2 Eseguibili testati

| Verifica | Esito |
|---|---|
| `MedicalOCR-CLI.exe --json engine` | OK: Tesseract 5.4.0.20240606, modelli `eng`, `ita`, `osd`, percorso `_internal\tesseract` |
| Creazione archivio con CLI pacchettizzata | OK |
| Import con CLI pacchettizzata del PDF sintetico scansionato e di quello digitale | OK: 2 documenti, 17 + 18 risultati, 0 errori |
| `validate` sull'archivio così creato | OK: «ARCHIVIO INTEGRO», 2 documenti, 35 risultati, 4 pagine OCR |
| `MedicalOCR.exe` (GUI) in modalità smoke offscreen, con archivio configurato | OK: codice di uscita 0 |
| `MedicalOCR-CLI.exe` senza argomenti (modalità GUI del bundle) in smoke offscreen | OK: codice di uscita 0 |

Lo smoke test della GUI carica l'archivio reale, costruisce la finestra
principale e termina dopo 1,8 secondi tramite `MEDICAL_OCR_SMOKE_TEST=1`.
Non sostituisce un collaudo manuale completo su desktop fisico, che non è stato
eseguito.

### 4.3 Installer: stato reale della verifica

L'installer è stato **costruito** con Inno Setup 6.7.3. Il test di installazione
silenziosa nell'ambiente di automazione non è riuscito a completare tutte le
fasi:

1. la fase di copia ha installato correttamente file, documentazione e
   payload (Tesseract incluso);
2. la creazione dei collegamenti Start Menu tramite shell (`IPersistFile::Save`)
   e della chiave di disinstallazione nel registro (`RegCreateKeyEx`) ha
   restituito **Accesso negato** (0x80070005 / codice 5);
3. Inno Setup ha quindi eseguito il rollback e restituito codice 4.

Lo stesso ambiente consente a PowerShell di scrivere quelle stesse posizioni:
il blocco sembra quindi legato al token/sandbox dell'ambiente di test, non al
contenuto dell'installer. Non essendo possibile confermarlo su un desktop
Windows ordinario, **l'installazione e la disinstallazione complete non sono
dichiarate verificate**.

Per verificare il payload è stata costruita una variante di test **non
distribuita**, senza registrazione di disinstallazione (`Uninstallable=no`):

- installazione silenziosa: codice 0;
- file, `MedicalOCR.exe`, `MedicalOCR-CLI.exe` e `Documentazione` presenti;
- `MedicalOCR-CLI.exe --json engine` OK dal percorso installato;
- import del PDF digitale: 18 risultati, codice 0.

La variante di test e i suoi file sono stati rimossi. La distribuzione
consigliata e verificata è quindi la cartella portabile / ZIP; l'installer
ufficiale è disponibile ma richiede un collaudo completo su un desktop Windows
normale.

Non sono stati eseguiti: firma Authenticode, test SmartScreen su un altro PC,
test di disinstallazione, test con Excel aperto durante un salvataggio,
test su percorsi con spazi/accenti o su unità di rete.

## 5. Build macOS con GitHub Actions

Non essendo disponibile un Mac fisico, la build è stata eseguita con GitHub
Actions sul repository pubblico
`https://github.com/fabrizioghisolfo-bot/medical-ocr`.

### 5.1 Dipendenze e minimo macOS

Disponibilità delle wheel PyPI verificata con
`pip download --only-binary=:all: --no-deps`:

- macOS 15 arm64, Python 3.13: PySide6-Essentials 6.12.1
  (`macosx_14_0_universal2`), PyMuPDF 1.28.2, openpyxl 3.1.5,
  opencv-python-headless 5.1.0.95 (`macosx_15_0_arm64`), NumPy 2.5.5;
- macOS 15 x86_64, Python 3.13: stesse versioni, con wheel OpenCV
  `macosx_15_0_x86_64`, PyMuPDF `macosx_10_15_x86_64`, NumPy
  `macosx_14_0_x86_64`.

Conseguenza: il minimo dichiarato per macOS è **macOS 15 Sequoia** (OpenCV 5.1
richiede 15.0; PySide6 6.12 richiede 14.0).

### 5.2 Workflow ed esito

File: `.github/workflows/build-macos.yml`.

- Job `macOS arm64` su `macos-15`: **successo in 1m53s**.
- Job `macOS x86_64` su `macos-15-intel`: **successo in 5m56s**.
- Job `GitHub Release`: **successo in 28s**.
- Run: `52159142942`, tag `v1.0.0`.
- Test eseguiti su entrambi i runner: **96 passed** (5 warning non bloccanti
  su macOS); build `.app`/`.dmg` completata su entrambi.

Il workflow installa Tesseract 5 con **micromamba/conda-forge**, prepara
eseguibile, dylib e modelli con `scripts/prepare_tesseract_macos.sh`, esegue i
test, costruisce `.app`/`.dmg`, rinomina i DMG per architettura, calcola gli
SHA-256, carica gli artifact e pubblica la Release.

Nota: i primi tentativi con `brew install tesseract` sono stati annullati.
Homebrew non fornisce più bottiglie precompilate per macOS Intel (2026) e la
compilazione da sorgente superava il tempo del job. Il passaggio a
micromamba/conda-forge ha risolto il problema per entrambe le architetture.

### 5.3 DMG pubblicati

| File | Dimensione | SHA-256 |
|---|---|---|
| `MedicalOCR-1.0.0-arm64.dmg` | 157.405.600 byte | `b9723beebcfa4e1c46e14b633fd184069dc7b022e3ef530ec0f18569c2bcfe81` |
| `MedicalOCR-1.0.0-x86_64.dmg` | 187.312.686 byte | `91c82d2acac2c16cd07edd44914fce0c8426f7f5e7c3165afac2f9cea372c94b` |

Release:
`https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/tag/v1.0.0`.
I link diretti agli asset sono stati verificati con richiesta HTTP anonima
(codice 200).

I DMG sono firmati **ad-hoc**, non notarizzati. Non sono stati eseguiti:
installazione e apertura su un Mac fisico, superamento manuale di Gatekeeper,
accesso all'interfaccia su display macOS reale, firma Developer ID e
notarizzazione. I test GUI offscreen e la build sono invece stati eseguiti sui
runner macOS.

### 5.4 Verifiche non eseguite su Mac

- Collaudo manuale del DMG su Mac Apple Silicon e Intel.
- Firma Developer ID, hardened runtime, notarizzazione e stapling.
- Test con i PDF sanitari reali (non ancora forniti).

## 6. Privacy e offline

- Il test AST su tutti i file runtime non trova import di `requests`, `urllib`,
  `http`, `socket`, `httpx`, `aiohttp`, WebSocket, `smtplib`, `ftplib`, SDK
  Sentry/PostHog, librerie cloud.
- Il test testuale non trova URL `http(s)`, stringhe di telemetria o endpoint.
- Nel bundle non è incluso alcun downloader di modelli: Tesseract e i modelli
  sono presenti in `_internal/tesseract/tessdata` (verificato dal comando
  `engine` del bundle).
- Non è stato eseguito un test con scheda di rete disabilitata a livello di
  sistema; l'assenza di codice di rete è verificata staticamente e il
  funzionamento OCR non dipende dalla rete.

## 7. Limiti e verifiche non eseguite

- Precisione su referti reali: da misurare con i PDF che verranno forniti.
- Layout complessi (nomi su più righe, tabelle senza intestazione, colonne
  ravvicinate, scansioni molto inclinate): non garantiti, correzione manuale
  disponibile.
- Annotazioni manoscritte: solo trascrizione manuale, non riconoscimento.
- PDF protetti da password: non supportati.
- GUI: test automatici offscreen e smoke del bundle; nessun collaudo manuale
  completo con mouse/tastiera su desktop fisico.
- Installer Windows: costruito; installazione/disinstallazione complete non
  verificate nell'ambiente di automazione (vedi §4.3).
- Firma Authenticode e test SmartScreen su Windows: non eseguiti.
- macOS: build, `.app`, `.dmg`, Tesseract rilocato e test automatici completati
  via GitHub Actions; collaudo manuale del DMG su un Mac fisico, firma
  Developer ID e notarizzazione non eseguiti.
- Prestazioni: non è stato eseguito uno stress test con centinaia di PDF o
  archivio con decine di migliaia di righe; il salvataggio riscrive l'intero
  workbook a ogni modifica, per garantire verificabilità e backup.

## 8. Come ripetere i test

```powershell
cd medical-ocr
.\.venv\Scripts\python.exe -m pytest -q

.\.venv\Scripts\python.exe scripts\benchmark_pdf.py `
  --pdf sample_data\Referto_Emocromo_Rossi_scansionato.pdf `
  --ground-truth sample_data\ground_truth_emocromo_rossi.csv `
  --expected-date 2026-03-15
```
