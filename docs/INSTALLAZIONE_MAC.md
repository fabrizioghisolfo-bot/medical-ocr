# Installare Medical OCR su Mac — guida passo passo

## Stato del download

**Il link per scaricare Medical OCR già compilato per Mac (`MedicalOCR.dmg` /
`MedicalOCR.app`) non è ancora disponibile.** La build macOS non è stata
eseguita: in questa consegna è stato usato solo Windows 10 Pro, e non è
possibile produrre un `.app` macOS affidabile da Windows.

È invece disponibile il **pacchetto sorgente** da compilare sul Mac con gli
script inclusi:

```text
dist/MedicalOCR-Sorgente-1.0.0.zip
```

La Procedura A spiega come installare il DMG **quando sarà disponibile**.
La Procedura B permette di costruire subito `.app` e `.dmg` sul proprio Mac.
Se non hai un Mac, la guida [GITHUB_ACTIONS_MAC.md](GITHUB_ACTIONS_MAC.md)
spiega come farlo costruire da GitHub Actions e ottenere un link pubblico.

---

## Requisiti

- Mac con **macOS 15 Sequoia o successivo** (Apple Silicon o Intel).
- Circa 1,5 GB di spazio libero.
- Connessione a Internet **solo** per installare Homebrew/Python/Tesseract e
  scaricare le dipendenze di sviluppo. L'app, una volta installata, funziona
  offline.
- Per la Procedura B: Xcode Command Line Tools, Homebrew, Python 3.12 o 3.13.

> Medical OCR non è un dispositivo medico e non interpreta i valori clinici.
> Ogni risultato OCR va confrontato con il PDF originale.

---

## Procedura A — installare il programma quando il DMG sarà disponibile

1. **Scarica il file** `MedicalOCR-1.0.0.dmg` dal link che verrà pubblicato
   insieme alla build (per ora non esiste; non usare link di terzi).
2. **Verifica il checksum** (facoltativo ma consigliato). Apri Terminale,
   entra nella cartella Download e confronta l'hash con quello pubblicato:

   ```bash
   cd ~/Downloads
   shasum -a 256 MedicalOCR-1.0.0.dmg
   ```

3. **Apri il DMG** con doppio clic. Si apre una finestra con l'icona di
   Medical OCR e quella di Applicazioni.
4. **Trascina Medical OCR nella cartella Applicazioni**, poi espelli il DMG
   dalla barra laterale del Finder.
5. **Primo avvio.** Apri la cartella Applicazioni, fai clic destro su
   **Medical OCR** → **Apri**, quindi conferma **Apri**.

   Se compare un avviso di Apple:
   - vai in **Impostazioni di Sistema → Privacy e sicurezza**;
   - nella sezione Sicurezza, premi **Apri comunque** per Medical OCR;
   - riapri l'app.

   Questi passaggi servono perché la build di questa consegna non è firmata
   con un certificato Apple Developer ID e non è notarizzata. Se in futuro
   verrà distribuita una build firmata e notarizzata, l'avvio sarà diretto.
   **Non disattivare Gatekeeper a livello di sistema.**

6. **Scegli l'archivio.** Al primo avvio seleziona una cartella **locale**,
   ad esempio `~/Documenti/MedicalOCR` o `~/MedicalOCR_Archivio`, e premi
   **Crea nuovo archivio**.

   Non scegliere cartelle dentro iCloud Drive, Dropbox, Google Drive o
   OneDrive: l'app rifiuta le nuove cartelle cloud per proteggere i dati
   sanitari. Se la tua cartella Documenti è sincronizzata con iCloud, crea
   invece una cartella in `~/MedicalOCR_Archivio`.

   L'app crea:

   ```text
   MedicalOCR_Archivio/
   ├── MedicalOCR_Archivio.xlsx   ← database permanente
   ├── PDF/                       ← copia dei PDF importati
   └── backup/                    ← backup automatici e manuali
   ```

7. **Controlla il motore OCR.** Apri **Importa PDF**: deve comparire
   «OCR locale pronto: Tesseract 5… • modelli ita, eng inclusi». Se compare un
   errore, i modelli non sono stati inclusi correttamente: reinstalla l'app
   dalla build aggiornata.

8. **Prova con un PDF.** Premi **Seleziona PDF…**, scegli un referto, quindi
   **Avvia importazione**. Al termine apri **Verifica e correzione**:
   - il PDF deve essere visibile a sinistra;
   - i risultati devono comparire a destra;
   - correggi un campo, premi **Salva correzione** e controlla che lo stato
     diventi modificabile;
   - controlla che nella cartella `backup` compaia un nuovo file `.xlsx`.

9. **Verifica la persistenza.** Chiudi e riapri Medical OCR: l'archivio deve
   riaprirsi da solo con i risultati salvati.

10. **Aggiornamenti.** Per aggiornare l'app, chiudi Medical OCR, sostituisci
    `Applicazioni/Medical OCR.app` con la nuova versione e riapri. L'archivio
    Excel, i PDF e i backup restano nella cartella dati e non vanno toccati.

### Disinstallare

1. Chiudi Medical OCR.
2. Trascina `Medical OCR.app` da Applicazioni nel Cestino.
3. La cartella dell'archivio scelta al primo avvio **non** viene eliminata:
   cancellala solo se vuoi rimuovere tutti i dati e i backup.

---

## Procedura B — costruire `.app` e `.dmg` sul proprio Mac

Questa procedura è necessaria finché non viene pubblicato un DMG già
compilato. La build macOS è predisposta ma **non è stata testata** in questa
consegna.

### B1. Scaricare e scompattare il sorgente

Scarica `MedicalOCR-Sorgente-1.0.0.zip` dal percorso indicato all'inizio,
spostalo in una cartella di lavoro e scompattalo con doppio clic. In
Terminale:

```bash
cd ~/Downloads
unzip MedicalOCR-Sorgente-1.0.0.zip
cd medical-ocr-1.0.0
```

### B2. Installare gli strumenti

```bash
xcode-select --install
```

Se compare la finestra, completa l'installazione degli strumenti da riga di
comando. Poi installa Homebrew, se non è già presente:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Segui le istruzioni finali stampate da Homebrew per aggiungere `brew` al PATH
(sui Mac Apple Silicon è in `/opt/homebrew/bin`). Poi:

```bash
brew install tesseract python@3.13
tesseract --version
```

Deve comparire **Tesseract 5**.

### B3. Preparare l'ambiente Python

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
```

### B4. Preparare Tesseract e i modelli per il bundle

```bash
bash scripts/prepare_tesseract_macos.sh
```

Lo script copia l'eseguibile, raccoglie e riloca le librerie dinamiche e
prepara i modelli `ita`, `eng`, `osd`. La prima volta può scaricare i modelli
mancanti: succede solo in fase di build, non nell'app finita.

### B5. Costruire `.app` e `.dmg`

```bash
PYTHON=python3.13 bash scripts/build_macos.sh
```

Output attesi:

```text
dist/MedicalOCR.app
dist/MedicalOCR-1.0.0.dmg
```

### B6. Installare la build appena creata

1. Apri `dist/MedicalOCR-1.0.0.dmg`.
2. Trascina **Medical OCR** in **Applicazioni**.
3. Avvialo con clic destro → **Apri** (la firma è ad-hoc, quindi Gatekeeper
   può chiedere conferma).
4. Prosegui dal punto 6 della Procedura A (scelta archivio, verifica OCR,
   import di prova).

Per una build firmata e notarizzata:

```bash
CODESIGN_IDENTITY="Developer ID Application: Nome (TEAMID)" \
  bash scripts/build_macos.sh
```

servono un certificato Apple Developer ID e la notarizzazione con
`xcrun notarytool`; dettagli in `docs/MACOS_BUILD.md`.

---

## Se qualcosa non funziona

| Sintomo | Cosa fare |
|---|---|
| «Medical OCR non può essere aperto perché proviene da uno sviluppatore non identificato» | Impostazioni di Sistema → Privacy e sicurezza → **Apri comunque**, poi riapri l'app. Non disattivare Gatekeeper. |
| «L'app è danneggiata e non può essere aperta» | La build non è firmata/notarizzata. Ricompilala con la Procedura B o usa una build firmata; non scaricarla da fonti non ufficiali. |
| Tesseract non disponibile | Verifica di aver eseguito `prepare_tesseract_macos.sh` prima della build; l'app finita deve contenere i modelli e non richiedere Tesseract di sistema. |
| Non riesco a scegliere la cartella archivio | Scegli una cartella locale non sincronizzata, ad esempio `~/MedicalOCR_Archivio`. |
| Errore nel salvataggio Excel | Chiudi l'eventuale programma che ha aperto l'Excel e riprova: l'archivio precedente non viene modificato se il salvataggio non riesce. |
| La nota manoscritta non viene letta | È previsto: l'app non riconosce la scrittura a mano. Il PDF resta visibile e la nota si trascrive nella scheda «Nota manoscritta». |

Per assistenza sono utili: versione di macOS, modello di Mac (Apple Silicon o
Intel), versione di Python, output di `tesseract --version` e il messaggio di
errore completo.
