# Architettura e note per lo sviluppo

## 1. Obiettivo e vincoli

Medical OCR è una singola applicazione desktop Python con interfaccia PySide6.
Windows e macOS condividono lo stesso codice sorgente; cambiano solo:

- la posizione della configurazione locale e l'identità dell'app (`path_utils.py`);
- la ricerca dell'eseguibile Tesseract e dei modelli (copia inclusa, poi
  installazione di sistema/PATH);
- gli script di build e le risorse di piattaforma.

Vincoli di progetto:

- **un solo archivio**: un file XLSX scelto dall'utente, riaperto a ogni avvio;
- **nessun database alternativo**: niente SQLite, server o file di stato con dati
  sanitari;
- **offline**: nessuna importazione di librerie di rete/telemetria nel codice
  applicativo (verificato da un test statico);
- **nessuna correzione clinica automatica**: i valori vengono conservati come
  letti; solo spazi, unità/intervallo embedded e date vengono normalizzati in
  modo tipografico, mai in base a valori attesi.

## 2. Moduli

| File | Responsabilità |
|---|---|
| `src/medical_ocr/__main__.py` | Dispatch GUI/CLI; la GUI parte senza argomenti, la CLI con un comando o opzione globale |
| `src/medical_ocr/app.py` | Bootstrap Qt, risoluzione dell'archivio, finestra iniziale, hook errori |
| `src/medical_ocr/config.py` | Configurazione locale (`config.json`), scrittura atomica, errori |
| `src/medical_ocr/path_utils.py` | Percorsi per sistema operativo, rilevamento cartelle cloud, SHA-256, identità Windows |
| `src/medical_ocr/constants.py` | Nomi fogli, stati, soglie, etichette |
| `src/medical_ocr/models.py` | Dataclass condivisi (parole OCR, risultati, record archivio, report) |
| `src/medical_ocr/date_utils.py` | Estrazione prudente delle date e normalizzazione input |
| `src/medical_ocr/excel_store.py` | Archivio XLSX, lock, backup, salvataggio atomico, integrità, correzioni |
| `src/medical_ocr/extraction/ocr_engine.py` | Scoperta di Tesseract 5 e wrapper subprocess TSV |
| `src/medical_ocr/extraction/pdf_extractor.py` | Estrazione per pagina: testo incorporato, OCR, tabelle, date |
| `src/medical_ocr/extraction/table_extractor.py` | Intestazioni, righe, colonne, split valore/unità/intervallo, fallback testuale |
| `src/medical_ocr/extraction/image_tables.py` | Rilevamento griglia con OpenCV e mappatura parole→celle |
| `src/medical_ocr/ui/theme.py` | QSS, icone, colori di stato, utilità tabelle |
| `src/medical_ocr/ui/main_window.py` | Navigazione, stato, collegamento tra pagine |
| `src/medical_ocr/ui/setup_dialog.py` | Primo avvio / apertura archivio esistente |
| `src/medical_ocr/ui/archive_page.py` | Archivio storico, ricerca e filtri |
| `src/medical_ocr/ui/import_page.py` | Coda PDF, worker OCR, annullamento, riepilogo |
| `src/medical_ocr/ui/review_page.py` | PDF + dati + correzione + note + risultato manuale |
| `src/medical_ocr/ui/pdf_viewer.py` | Rendering PDF con PyMuPDF, zoom, navigazione |
| `src/medical_ocr/ui/backup_page.py` | Statistiche, backup manuale, integrità, ripristino |
| `src/medical_ocr/ui/dialogs.py` | Dialogo risultato manuale |
| `src/medical_ocr/cli.py` | Comandi `engine`, `create-archive`, `import`, `list`, `stats`, `validate`, `backup`, `restore` |
| `packaging/launcher.py` | Entry point assoluto per PyInstaller |
| `packaging/medical_ocr.spec` | Build unica Windows/macOS, esclusioni e dati Tesseract |
| `packaging/installer/MedicalOCR.iss` | Installer Inno Setup per utente |
| `scripts/sample_factory.py` | Genera PDF sintetici e ground truth |
| `scripts/benchmark_pdf.py` | Confronta l'estrazione con un ground truth CSV/JSON (per i PDF reali futuri) |
| `scripts/build_windows.ps1`, `scripts/build_macos.sh` | Build sui rispettivi sistemi |
| `scripts/prepare_tesseract_macos.sh` | Rilocazione dylib e modelli per il bundle macOS |

## 3. Flusso di importazione

```text
ImportPage
   │  file(s) scelti / trascinati
   ▼
ImportWorker (QThread)
   │  SHA-256 → ArchiveStore.find_document_by_hash
   │  se assente:
   ▼
MedicalOcrPipeline → PdfExtractor
   │  per ogni pagina:
   │    testo incorporato? ── sì ──► find_tables / parole / fallback testo
   │           │ no
   │           ▼
   │    rendering 300 DPI → Tesseract 5 TSV
   │           ├─ griglia OpenCV? → parole→celle → righe
   │           ├─ altrimenti: parole→righe→intestazioni/colonne
   │           └─ fallback: righe testuali con unità/intervallo
   │  data documento (prelievo > referto > generica, nascita esclusa)
   ▼
ArchiveStore.add_document
   │  lock → verifica hash → ID univoci → copia PDF → backup → Excel temporaneo
   │  → verifica → replace atomico
   ▼
QThread finito → segnali → refresh di Archivio, Verifica e Backup
```

L'OCR avviene **fuori** dal lock dell'archivio; il lock viene acquisito solo per
la verifica finale dell'hash e per la scrittura. Se un secondo processo ha
importato lo stesso PDF nel frattempo, `add_document` restituisce `duplicato`.

### 3.1 Scelta testo incorporato / OCR

Una pagina è considerata digitale se il livello testo contiene almeno 25
caratteri alfanumerici. In tal caso si usa il testo incorporato (con
`page.find_tables()` e, in fallback, le parole con coordinate). Altrimenti la
pagina viene renderizzata in scala di grigi a 300 DPI e passa a Tesseract.

### 3.2 Tesseract

- `discover_tesseract()` cerca prima la copia inclusa (env
  `MEDICAL_OCR_TESSERACT_EXE`/`MEDICAL_OCR_TESSDATA_DIR`, `_MEIPASS/tesseract`,
  `vendor/tesseract`), poi installazioni di sistema e PATH.
- Vengono richiesti Tesseract ≥ 5 e i modelli `ita` e `eng`.
- L'immagine viene passata via stdin come PNG; l'output è TSV su stdout.
- PSM 3 è il default: sui test sintetici PSM 6 saltava intere righe in tabelle
  con linee. Se PSM 3 non produce parole, si tenta PSM 11.
- Il processo usa `CREATE_NO_WINDOW` su Windows per non mostrare console.
- I modelli inclusi sono `tessdata_best` per italiano/inglese e `osd`.
- Soglia di confidenza: 0,65. Sotto soglia il risultato nasce
  `Da controllare`.

### 3.3 Ricostruzione tabelle

Tre strategie in ordine di priorità:

1. **Tabelle native PDF** (`find_tables`) per i PDF digitali.
2. **Griglia OCR** (`detect_table_grid`): binarizzazione adattiva, apertura
   morfologica orizzontale/verticale, proiezioni, cluster di linee, verifica
   delle intersezioni; ogni parola viene assegnata alla cella che contiene il
   centro. È richiesta una griglia completa con almeno due linee per lato.
3. **Intestazioni e parole**:
   - le parole vengono raggruppate in righe per coordinata y del centro;
   - la riga di intestazione viene classificata con sinonimi italiani/inglesi
     (`Esame/Parametro`, `Risultato/Valore`, `Unità/U.M.`, `Valori di
     riferimento/Range`);
   - le ancore x delle intestazioni definiscono i confini delle colonne;
   - senza intestazione si inferiscono le colonne dai vuoti tra parole.

Per le righe con celle esplicite, i ruoli delle colonne possono essere
riconosciuti anche se l'ordine è diverso da quello consueto. Senza
intestazione si applica l'ordine tipico `Esame | Risultato | Unità | Intervallo`
(con euristica per tre colonne).

Una riga diventa risultato solo se esame e valore sono non vuoti, il valore
supera un filtro di forma (numerico, qualitativo breve, ecc.) e l'esame non è
un'etichetta di intestazione/nota. I valori non vengono confrontati con
intervalli o valori attesi.

### 3.4 Data, unità, intervallo

- La data segue l'ordine: etichetta prelievo/esame/analisi/accettazione →
  etichetta referto/richiesta → prima data generica. Le date di nascita sono
  escluse. Sono supportati `GG/MM/AAAA`, `AAAA-MM-GG`, `GG.MM.AAAA` e mesi
  italiani; date impossibili non vengono inventate.
- Se valore, unità e intervallo finiscono in un'unica cella (es. `95 mg/dL
  70 - 110`), l'app separa l'unità e l'intervallo con regex, senza cambiare le
  cifre. Lo stesso vale per `< 40`/`> 40`.
- Le date salvate nell'Excel sono sempre ISO `AAAA-MM-GG`; in inserimento
  manuale vengono accettate anche `GG/MM/AAAA`.

## 4. Archivio Excel

### 4.1 Fogli

| Foglio | Contenuto |
|---|---|
| `RISULTATI` | una riga per risultato, inclusi originali OCR e stato |
| `DOCUMENTI` | un record per PDF importato, hash SHA-256, copia PDF, note |
| `TESTO_OCR` | testo OCR per documento/pagina, segmentato se molto lungo |
| `CORREZIONI` | storico dei cambi campo per campo |
| `IMPOSTAZIONI` | versione struttura, ID archivio, data creazione, ultima importazione/modifica |

Le colonne sono definite in `RESULT_COLUMNS`, `DOCUMENT_COLUMNS`,
`OCR_COLUMNS`, `CORRECTION_COLUMNS`, `SETTINGS_COLUMNS` in
`excel_store.py`. La versione corrente è `1.0`. Un archivio con versione
diversa viene rifiutato in lettura/scrittura (nessuna migrazione silenziosa).

### 4.2 ID e unicità

- Documento: `DOC-` + 12 caratteri esadecimali (UUID4).
- Risultato: `RES-` + 12 caratteri esadecimali.
- Correzione: `COR-` + 12 caratteri esadecimali.

Gli ID vengono rigenerati in caso di collisione con quelli già presenti.
L'hash SHA-256 viene ricalcolato dal file sorgente e confrontato con tutti i
documenti prima di qualsiasi scrittura.

### 4.3 Protocollo di scrittura

```text
self._exclusive_lock()
  ├─ carica workbook e verifica schema
  ├─ _make_backup_file(reason, verify=True)      # copia + riapertura
  ├─ modifica in memoria
  ├─ _write_temp_workbook(...)                    # .tmp.xlsx nella stessa cartella
  ├─ _verify_workbook_file(temp)                  # struttura + versione
  └─ os.replace(temp, archivio)                   # atomico sullo stesso volume
```

- Se il backup fallisce, non si scrive.
- Se il replace fallisce (es. Excel tiene il file aperto), il temporaneo viene
  eliminato e l'originale resta intatto; l'utente riceve un messaggio esplicito.
- In `add_document`, se il salvataggio fallisce dopo la copia del PDF, la nuova
  copia PDF viene rimossa.
- I backup automatici sono ruotati a 40; i backup manuali e quelli
  `pre-ripristino` non vengono eliminati dalla rotazione (i pre-ripristino
  rientrano tra gli automatici).
- `restore_backup` verifica il backup e la sua integrità, crea un backup
  `pre-ripristino` dell'archivio corrente (anche se corrotto), copia il backup
  in un temporaneo verificato e sostituisce solo alla fine.

Il lock è `msvcrt.locking` su Windows e `fcntl.flock` su macOS/Linux; è un lock
byte-range su `<archivio>.lock`. Non sostituisce il controllo di Excel: il
`PermissionError` del replace è gestito come errore utente.

### 4.4 Integrità

`validate_archive` / `ArchiveStore.validate_integrity` controllano:

- fogli richiesti e intestazioni dello schema;
- versione struttura;
- ID documento/risultato/correzione duplicati o mancanti;
- hash SHA-256 duplicati o non validi;
- risultati collegati a documenti inesistenti, stato non valido, pagina non
  valida, date non ISO, esami/valori vuoti, confidenza fuori range;
- righe `TESTO_OCR` duplicate o collegate a documenti inesistenti;
- presenza delle copie PDF (avviso, non errore: i dati Excel restano validi);
- risultati senza testo OCR (avviso).

## 5. Configurazione e percorsi

| Sistema | Cartella configurazione | Archivio predefinito proposto |
|---|---|---|
| Windows | `%APPDATA%\MedicalOCR` | `%USERPROFILE%\MedicalOCR_Archivio` |
| macOS | `~/Library/Application Support/MedicalOCR` | `~/MedicalOCR_Archivio` |
| Linux (sviluppo) | `$XDG_CONFIG_HOME/medical-ocr` o `~/.config/medical-ocr` | `~/MedicalOCR_Archivio` |

`config.json` contiene `archive_path`, `app_id`, `created_at`,
`last_opened_at`. La scrittura è atomica (temporaneo + `os.replace`). La
lettura accetta UTF-8 con o senza BOM; un file illeggibile non viene mai
interpretato come "primo avvio".

`cloud_provider_for_path` riconosce OneDrive, Dropbox, Google Drive, iCloud
Drive, Box, pCloud, MEGA, Nextcloud, ownCloud, SharePoint e Creative Cloud.
Le nuove cartelle archivio in questi percorsi vengono rifiutate.

## 6. Interfaccia e threading

- Il thread principale gestisce solo Qt.
- `ImportWorker` esegue hash, OCR e salvataggio. Comunica con segnali queued:
  `progress(int,int,str)`, `file_done(object)`, `done(object)`; `finished` di
  QThread riabilita i controlli.
- `ImportPage.is_importing` usa anche un flag esplicito per coprire la finestra
  tra `QThread.start()` e l'avvio effettivo.
- La chiusura della finestra è bloccata durante un'importazione e chiede
  conferma se ci sono modifiche non salvate in `ReviewPage`.
- `ReviewPage` segnala `data_changed` dopo ogni salvataggio; `MainWindow`
  ricarica archivio e backup e non richiama `ReviewPage` durante il proprio
  salvataggio per non interrompere il flusso.
- Se un'importazione termina mentre l'utente ha modifiche non salvate nella
  verifica, il refresh viene differito (`_pending_external_refresh`) e applicato
  appena le modifiche vengono salvate o scartate.

## 7. Packaging

- `packaging/medical_ocr.spec` produce due eseguibili con la stessa `Analysis`:
  GUI (`console=False`) e CLI (`console=True`).
- I dati Tesseract e i modelli vengono copiati in `_internal/tesseract`
  (Windows) o nella posizione equivalente del bundle macOS; il codice li cerca
  tramite `sys._MEIPASS/tesseract` e fallback.
- Il filtro `_keep_binary` rimuove i duplicati dei DLL Tesseract creati da
  PyInstaller, il fallback OpenGL software di Qt e il DLL ffmpeg di OpenCV non
  usato. `PIL` è escluso dal bundle.
- `MedicalOCR-CLI.exe` serve per diagnostica, test di installazione e
  automazione. Con nessun argomento apre la GUI.
- Build Windows: `scripts/build_windows.ps1` (PyInstaller + Inno Setup).
- Build macOS: `scripts/prepare_tesseract_macos.sh` + `scripts/build_macos.sh`
  (PyInstaller `.app`, firma ad-hoc o Developer ID, `.dmg`). Va eseguita su macOS.

## 8. Test e uso di PDF reali

`pytest` copre:

- date e normalizzazione input;
- classificazione intestazioni, ricostruzione righe/colonne, split di
  unità/intervallo, fallback testuale e casi senza risultati;
- archivio: creazione, import, duplicati, correzioni, storico, note, risultati
  manuali, backup, ripristino, corruzione, schema non supportato, fallimento
  simulato del salvataggio, testo OCR lungo;
- pipeline OCR su due documenti sintetici (scansionato e digitale) con
  ground truth, più copia identica per l'hash;
- flusso CLI end-to-end e comandi backup/ripristino;
- GUI offscreen: navigazione, ricerca, selezione PDF, correzione, nota,
  importazione con worker reale, duplicati, backup, primo avvio, protezione
  delle modifiche non salvate;
- assenza statica di import di librerie di rete/telemetria.

I PDF sintetici sono generati da `scripts/sample_factory.py`: due documenti
(scansionato con rumore/rotazione, digitale con tabelle native), ground truth
e copia identica per il test duplicati. I test **non** dimostrano la precisione
su referti reali.

Per i PDF reali forniti successivamente:

1. metterli in una cartella locale (non nel repository, se contengono dati
   sensibili);
2. creare un CSV/JSON di ground truth con `pagina, esame, valore, unita,
   intervallo, data` (vedi `scripts/benchmark_pdf.py --help`);
3. eseguire:

   ```powershell
   .venv\Scripts\python.exe scripts\benchmark_pdf.py `
     --pdf "C:\test\referto.pdf" `
     --ground-truth "C:\test\referto_ground_truth.csv" `
     --json "C:\test\referto_benchmark.json"
   ```

Il report riporta righe attese/estratte, TP/FP/FN, accuratezza per campo
(esame, valore, unità, intervallo, data) e i dettagli delle difformità, senza
modificare l'archivio Excel.

