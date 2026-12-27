# Medical OCR — Guida all'uso

Medical OCR legge referti e analisi di laboratorio in PDF, riconosce testo e
numeri con OCR locale, ricostruisce le tabelle e conserva i risultati in un
unico file Excel permanente. Tutto avviene sul computer: nessun cloud, nessuna
API, nessuna telemetria, nessuna connessione a Internet durante l'uso.

> **Avvertenza importante**
> Medical OCR è uno strumento di trascrizione e archiviazione, non un
> dispositivo medico e non fornisce interpretazioni cliniche. L'OCR può
> commettere errori: ogni risultato va confrontato con il PDF originale prima
> di essere considerato verificato. L'applicazione non corregge e non scarta
> valori in base alla loro plausibilità clinica.

## 1. Primo avvio

1. Avvia **Medical OCR**.
2. Scegli una cartella locale per l'archivio e premi **Crea nuovo archivio**.
   L'app crea:
   - `MedicalOCR_Archivio.xlsx` (il database permanente);
   - la cartella `PDF` (copia dei PDF importati);
   - la cartella `backup` (copie di sicurezza dell'Excel).
3. Nelle sessioni successive l'app riapre automaticamente lo stesso file.
   Il percorso viene memorizzato solo nella configurazione locale dell'utente.

Se l'archivio configurato non viene trovato, l'app **non crea** un nuovo
archivio vuoto: mostra una finestra in cui puoi aprire l'archivio da un'altra
posizione (o un backup) oppure creare esplicitamente un nuovo archivio.

Per la privacy dei dati sanitari, la creazione di un nuovo archivio in cartelle
sincronizzate con OneDrive, Dropbox, iCloud, Google Drive, Nextcloud e servizi
simili viene rifiutata. Se un archivio esistente viene aperto in una di queste
cartelle, l'app mostra un avviso nella sezione **Backup e archivio**.

## 2. Importare i PDF

1. Apri **Importa PDF**.
2. Trascina i file nell'area indicata oppure premi **Seleziona PDF…**.
   Puoi aggiungere più documenti e PDF multipagina.
3. Premi **Avvia importazione**.

Per ogni PDF l'app:

- calcola l'hash **SHA-256** e, se il file è già presente, lo segnala come
  duplicato senza ripetere l'OCR e senza aggiungere righe;
- usa il livello testo incorporato quando il PDF è digitale, altrimenti esegue
  OCR Tesseract 5 con i modelli italiano e inglese inclusi;
- ricostruisce le tabelle (griglia, tabelle native PDF o colonne riconosciute
  dalle parole) e associa ogni valore all'esame, all'unità e all'intervallo;
- estrae la data del documento (con priorità a data di prelievo/esame);
- salva documento, risultati, testo OCR integrale e correzioni nello stesso
  file Excel.

Le importazioni vengono elaborate una alla volta. **Annulla** interrompe dopo
la pagina OCR in corso: i documenti già completati restano salvati e quelli non
elaborati restano in coda. Un errore su un PDF non blocca gli altri.

### Cosa aspettarsi dall'OCR

- I PDF con testo incorporato vengono letti direttamente, senza OCR.
- Le scansioni vengono renderizzate a 300 DPI e analizzate con Tesseract 5
  (`ita+eng`, modello `tessdata_best`).
- Le tabelle con griglia vengono ricostruite tramite le linee; in assenza di
  griglia si usano le intestazioni di colonna e la disposizione spaziale.
- Un risultato con confidenza OCR inferiore a 0,65 viene marcato
  **Da controllare**; gli altri partono come **Da verificare**.
- Le annotazioni manoscritte non vengono riconosciute automaticamente. Il PDF
  resta visibile e la loro trascrizione può essere inserita a mano.
- Un PDF protetto da password viene rifiutato con un messaggio; va prima
  rimosso dalla protezione.

## 3. Verifica e correzione

La sezione **Verifica e correzione** mostra il PDF originale a sinistra e i dati
estratti a destra.

1. Scegli il documento dal menu in alto.
2. Seleziona un risultato nella tabella: il PDF si posiziona sulla pagina
   corrispondente e il modulo mostra i campi modificabili.
3. Confronta esame, valore, unità, intervallo e data con il PDF.
4. Correggi i campi necessari e premi **Salva correzione**.
5. Imposta lo stato di verifica:
   - **Da verificare**: risultato da controllare;
   - **Da controllare**: confidenza OCR bassa o dubbio segnalato;
   - **Verificato**: risultato controllato rispetto al PDF.
6. **Segna come verificato** imposta lo stato e salva.

Ogni salvataggio:

- crea prima un backup automatico verificato;
- conserva i valori OCR originali (`Esame OCR originale`, `Valore OCR
  originale`, ecc.);
- imposta `Corretto manualmente = SI` se è stato modificato un contenuto;
- registra una riga nello storico `CORREZIONI` per ogni campo cambiato.

Se provi a cambiare risultato o documento con modifiche non salvate, l'app
chiede conferma. In caso di rifiuto, il testo digitato resta nel modulo.

### Testo OCR

La scheda **Testo OCR** mostra il testo originale della pagina corrente, così
come salvato nell'archivio. Non è modificabile; può essere copiato. Serve come
riscontro, ad esempio per righe che l'OCR non è riuscito a trasformare in
tabella.

### Nota manoscritta

La scheda **Nota manoscritta** permette di trascrivere a mano annotazioni,
commenti o dati scritti a penna visibili nel PDF. La nota è unica per documento
e viene salvata nel foglio `DOCUMENTI`; lo storico delle modifiche è in
`CORREZIONI`.

### Aggiungere un risultato manuale

Se una riga non è stata riconosciuta (o se il referto è manoscritto), premi
**Aggiungi risultato manuale**. Esame e valore sono obbligatori; unità,
intervallo, data, pagina e note sono facoltativi. La data accetta
`AAAA-MM-GG` o `GG/MM/AAAA`. Il risultato viene marcato con origine `Manuale`.

## 4. Archivio storico

La sezione **Archivio storico** elenca tutti i risultati presenti nell'Excel.

- La ricerca testuale considera esame, valore, unità, intervallo, data,
  documento, note, stato e origine.
- I filtri permettono di restringere per stato di verifica e per documento.
- Le righe sono colorate per stato: giallo (Da verificare), rosso chiaro (Da
  controllare), verde chiaro (Verificato).
- Un doppio clic (o **Apri e correggi**) apre il risultato nella schermata di
  verifica.
- `Ctrl+F` porta alla ricerca; `Ctrl+1…4` cambia sezione; `F5` ricarica.

## 5. L'archivio Excel

Il file `MedicalOCR_Archivio.xlsx` è l'unico database permanente. Non viene
esportato nulla a fine sessione: ogni salvataggio scrive direttamente in questo
file.

### Foglio `RISULTATI`

Contiene una riga per risultato:

- identificativi univoci `ID Risultato` e `ID Documento`;
- `Esame`, `Valore`, `Unità`, `Intervallo di riferimento`, `Data`, `Documento`,
  `Pagina`;
- `Stato verifica`, `Confidenza OCR`, `Origine`;
- copia dei campi OCR originali: `Esame OCR originale`, `Valore OCR originale`,
  `Unità OCR originale`, `Intervallo OCR originale`, `Data OCR originale`,
  `Riga OCR`;
- `Corretto manualmente`, `Note`, `Data importazione`, `Ultima modifica`.

### Foglio `DOCUMENTI`

Un documento per PDF importato: ID, nome file, hash SHA-256, date, numero
pagine, dimensione, percorso della copia PDF nell'archivio, percorso originale,
motore OCR, lingua, DPI, nota manoscritta e ultima modifica.

### Foglio `TESTO_OCR`

Testo OCR integrale per documento e pagina, con origine (OCR Tesseract oppure
testo incorporato PDF), confidenza media e numero di segmento. Le pagine molto
lunghe vengono divise in più righe (segmenti) per rispettare il limite di
32.767 caratteri per cella di Excel, senza perdere testo.

### Foglio `CORREZIONI`

Storico delle modifiche: ID correzione, data/ora, documento, risultato, campo,
valore precedente, valore nuovo ed eventuale nota.

### Foglio `IMPOSTAZIONI`

Metadati dell'archivio: `versione_struttura` (versione dello schema Excel),
versione dell'app, ID archivio, data di creazione, motore OCR predefinito,
ultima importazione e ultima modifica.

> Non modificare a mano intestazioni, identificativi o struttura dei fogli:
> l'app verifica lo schema e rifiuta di scrivere su archivi non supportati.
> Se vuoi consultare l'Excel mentre l'app è aperta, usa **Apri Excel** dalla
> sezione Backup. Prima di una modifica da parte dell'app, chiudi Excel:
> altrimenti il salvataggio viene annullato e l'archivio resta invariato.

## 6. Backup, ripristino e integrità

La sezione **Backup e archivio** mostra percorso dell'archivio, numero di
documenti, risultati, elementi da verificare e backup disponibili.

- **Backup automatico**: prima di ogni importazione, correzione, risultato
  manuale o nota l'app copia l'Excel in `backup` e verifica che la copia sia
  leggibile. Se il backup non riesce, la modifica non viene eseguita.
- **Crea backup adesso**: crea un backup manuale, che non viene eliminato dalla
  rotazione automatica.
- **Verifica integrità**: controlla fogli, identificativi, hash duplicati,
  collegamenti documento-risultato, date, stati e presenza delle copie PDF.
- **Ripristina selezionato**: sostituisce l'archivio con il backup scelto.
  Prima crea un backup automatico `pre-ripristino` dell'archivio corrente.

L'app conserva gli ultimi 40 backup automatici; i backup manuali non vengono
ruotati. Un backup è un normalissimo file `.xlsx`: puoi copiarlo su un altro
supporto locale.

Il salvataggio è protetto in questo modo:

1. lock tra istanze dell'app;
2. backup verificato del file esistente;
3. scrittura su un file temporaneo nella stessa cartella;
4. riapertura e verifica strutturale del temporaneo;
5. sostituzione atomica del file ufficiale solo se tutti i controlli passano.

Se un passaggio fallisce, l'archivio precedente resta intatto.

## 7. Privacy e funzionamento offline

- Nessuna funzione dell'app apre connessioni di rete.
- Nessuna libreria di rete o telemetria è importata dal codice applicativo
  (controllo statico automatico nei test).
- Tesseract, i modelli `ita`/`eng`/`osd`, OpenCV, PyMuPDF, PySide6 e openpyxl
  sono inclusi nella distribuzione: nessun download al primo avvio.
- La configurazione locale contiene solo il percorso dell'archivio.
- PDF, Excel, backup e registro degli errori (se presente) restano in cartelle
  locali.

## 8. Limiti noti

- **PDF reali non ancora testati**: la precisione è stata misurata su referti
  sintetici. I PDF sanitari reali forniti successivamente serviranno a tarare
  il riconoscimento e a misurare l'accuratezza reale.
- L'OCR può leggere male cifre, apici, unità o simboli (ad esempio `10^6/µL`
  può diventare `1076/uL`); il valore viene mostrato così com'è e va corretto a
  mano. L'app non lo "aggiusta" in base a valori attesi.
- Nomi di esami spezzati su più righe, colonne molto ravvicinate, tabelle senza
  intestazioni o layout molto irregolari possono richiedere l'inserimento o la
  correzione manuale.
- Le date vengono compilate solo se leggibili; non vengono inventate. In
  presenza di più date si preferisce quella di prelievo/esame, poi quella di
  referto. La data di nascita viene esclusa.
- Il PDF deve essere importabile e non protetto da password.
- La trascrizione delle note manoscritte è manuale.
- Non è un dispositivo medico e non sostituisce il referto originale.

## 9. Problemi comuni

| Problema | Rimedio |
|---|---|
| «Il file Excel è aperto in un altro programma» | Chiudi Excel/LibreOffice e ripeti il salvataggio. L'archivio non è stato modificato. |
| Tesseract non disponibile | Usa la versione installata di Medical OCR, che include Tesseract e i modelli; in sviluppo controlla `vendor/tesseract`. |
| Archivio non apribile | Non viene creato nulla automaticamente. Apri un backup dalla finestra di configurazione o ripristina un backup con la CLI. |
| PDF scansionato senza risultati | Controlla qualità/rotazione della scansione; aggiungi i risultati manualmente dalla schermata di verifica. |
| Nota manoscritta non rilevata | È previsto: trascrivila nella scheda «Nota manoscritta». |
| L'archivio è in una cartella cloud | Sposta l'intera cartella (Excel, `PDF`, `backup`) in una cartella locale e riapri l'archivio da lì. |

Per spostare l'archivio: chiudi Medical OCR, sposta l'intera cartella che
contiene Excel, `PDF` e `backup`, poi apri l'Excel dalla finestra di
configurazione. I percorsi delle copie PDF sono relativi alla cartella
dell'archivio.

## 10. Riga di comando (per test e manutenzione)

La distribuzione Windows include `MedicalOCR-CLI.exe`; in sviluppo si usa
`python -m medical_ocr`.

```text
MedicalOCR-CLI.exe --json engine
MedicalOCR-CLI.exe --json create-archive "C:\Dati\MedicalOCR"
MedicalOCR-CLI.exe --archive "C:\Dati\MedicalOCR\MedicalOCR_Archivio.xlsx" --json import referto.pdf
MedicalOCR-CLI.exe --archive "...\MedicalOCR_Archivio.xlsx" list --search emoglobina
MedicalOCR-CLI.exe --archive "...\MedicalOCR_Archivio.xlsx" stats
MedicalOCR-CLI.exe --archive "...\MedicalOCR_Archivio.xlsx" validate
MedicalOCR-CLI.exe --archive "...\MedicalOCR_Archivio.xlsx" backup
MedicalOCR-CLI.exe --archive "...\MedicalOCR_Archivio.xlsx" restore "backup\...xlsx"
```

Le opzioni globali (`--archive`, `--json`, `--quiet`) vanno prima del comando.
La CLI usa lo stesso archivio e lo stesso motore OCR dell'interfaccia.

