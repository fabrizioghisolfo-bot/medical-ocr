# Creare il DMG Mac con GitHub Actions — guida passo passo

Questa guida permette di ottenere `MedicalOCR.app` e un `.dmg` installabile su
Mac **senza possedere un Mac**, usando un runner macOS di GitHub Actions.

Il workflow è già nel progetto:

```text
.github/workflows/build-macos.yml
```

Esegue due build in parallelo:

| Job | Runner GitHub | Mac di destinazione |
|---|---|---|
| `macOS arm64` | `macos-15` | Mac Apple Silicon (M1/M2/M3/M4…) |
| `macOS x86_64` | `macos-15-intel` | Mac Intel |

Ogni job installa Tesseract 5, prepara i modelli OCR, esegue i test, costruisce
`.app` e `.dmg`, calcola lo SHA-256 e carica il DMG come artifact. Quando viene
creato un tag `v*`, un terzo job pubblica i DMG in una **GitHub Release**, cioè
un link di download stabile e pubblico.

> **Stato:** il workflow è stato eseguito con successo il 27 dicembre 2026
> (run `52159142942`): job `macOS arm64` in 1m53s, `macOS x86_64` in 5m56s,
> `GitHub Release` in 28s. Entrambi i job hanno superato i 96 test e caricato
> i rispettivi DMG nella Release `v1.0.0`.
>
> Nota: Tesseract viene installato con **micromamba/conda-forge**, non con
> Homebrew. Homebrew non fornisce più bottiglie precompilate per macOS Intel
> (2026) e la compilazione da sorgente superava il tempo del job. L'action
> `setup-micromamba` fornisce pacchetti binari per entrambe le architetture.
>
> Il repository `fabrizioghisolfo-bot/medical-ocr` esiste già: per aggiornarlo
> basta `git add`, `git commit` e `git push`; il comando `gh repo create` è
> necessario solo la prima volta.

---

## 1. Cosa serve

- Un account GitHub gratuito.
- Un repository GitHub, per esempio `medical-ocr`.
- Git e GitHub CLI (`gh`) sul computer da cui carichi il progetto.
- Il contenuto del progetto `medical-ocr` (oppure il pacchetto
  `MedicalOCR-Sorgente-1.0.0.zip`).

Per il download pubblico dei DMG conviene un repository **pubblico**. Sui
repository pubblici i minuti dei runner GitHub Actions standard sono gratuiti.
Su un repository privato i runner macOS consumano minuti in modo maggiorato
(storicamente 10× rispetto a Linux) e possono esaurire la quota gratuita.

---

## 2. Installare Git e GitHub CLI (Windows)

Apri PowerShell e installa:

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
```

Chiudi e riapri PowerShell. Verifica:

```powershell
git --version
gh --version
```

Autenticati su GitHub:

```powershell
gh auth login
```

Scegli:

1. **GitHub.com**
2. **HTTPS**
3. **Yes** per autenticare Git con GitHub CLI
4. **Login with a web browser** e inserisci il codice mostrato.

Su macOS gli strumenti si installano con:

```bash
brew install gh
```

e Git è già presente dopo `xcode-select --install`.

---

## 3. Caricare il progetto su GitHub

Il modo più semplice è usare il progetto già presente in questa cartella
`medical-ocr`, che contiene il workflow.

In PowerShell:

```powershell
cd "C:\Users\utente\Documents\deepseek-harness\default-workspace\medical-ocr"

git init
git add .
git status
```

Controlla che **non** compaiano `.venv`, `dist`, `build` o
`vendor/tesseract` (sono esclusi da `.gitignore`, perché le build Mac usano il
proprio Tesseract e l'archivio non deve essere caricato su GitHub).

```powershell
git commit -m "Medical OCR 1.0.0"
gh repo create medical-ocr --public --source=. --remote=origin --push
```

Al termine viene creato:

```text
https://github.com/fabrizioghisolfo-bot/medical-ocr
```

Se il repository esiste già e devi solo caricare il workflow:

```powershell
git add .github/workflows/build-macos.yml .gitignore docs scripts src tests
git commit -m "Aggiungi workflow GitHub Actions per macOS"
git push
```

Se `git` segnala che la cartella non è un repository, esegui prima
`git init` e collega il remote con `git remote add origin ...`.

> In alternativa puoi usare GitHub Desktop: **File → Add local repository**,
> pubblica il repository e assicurati che la cartella `.github/workflows` sia
> inclusa nel commit.

---

## 4. Eseguire la prima build manuale

1. Apri nel browser:

   ```text
   https://github.com/fabrizioghisolfo-bot/medical-ocr/actions
   ```

2. Nella colonna sinistra fai clic su **Build macOS**.
3. Premi **Run workflow**.
4. Seleziona il ramo `main` e conferma **Run workflow**.
5. Si apre una nuova esecuzione con i job:

   - `macOS arm64`
   - `macOS x86_64`
   - `GitHub Release` (saltato, perché non c'è ancora un tag)

6. Attendi: in genere servono alcuni minuti. Puoi seguire l'avanzamento dalla
   pagina del run.

### Cosa fa il workflow

| Passo | Azione |
|---|---|
| Checkout | Scarica il repository sul runner |
| Python 3.13 | Installa Python e la cache pip |
| micromamba / conda-forge | Installa Tesseract 5 (pacchetti binari arm64 e x86_64) |
| Dipendenze | `pip install -r requirements-dev.txt` |
| Tesseract | `scripts/prepare_tesseract_macos.sh` prepara eseguibile, dylib e modelli `ita`/`eng`/`osd` |
| Test | `python -m pytest -q` |
| Build | `scripts/build_macos.sh` crea `.app` e `.dmg` |
| Checksum | Rinomina il DMG con l'architettura e genera `SHA256SUMS-*.txt` |
| Upload | Carica DMG e checksum come artifact |

---

## 5. Scaricare i DMG dalla pagina del run

Solo dopo che entrambi i job sono verdi:

1. Apri il run dalla pagina **Actions**.
2. Scorri fino alla sezione **Artifacts**.
3. Scarica:

   ```text
   MedicalOCR-arm64-dmg     ← per Mac Apple Silicon
   MedicalOCR-x86_64-dmg    ← per Mac Intel
   ```

4. Ogni artifact contiene:

   ```text
   MedicalOCR-1.0.0-arm64.dmg      (oppure -x86_64.dmg)
   SHA256SUMS-arm64.txt            (oppure SHA256SUMS-x86_64.txt)
   ```

Da riga di comando, se preferisci:

```bash
gh run list --workflow=build-macos.yml --limit 5
gh run watch <RUN_ID>
gh run download <RUN_ID> -n MedicalOCR-arm64-dmg -D ~/Downloads/MedicalOCR-mac
```

Gli artifact richiedono di essere autenticati su GitHub e scadono dopo 14
giorni. Per un link pubblico stabile serve la Release (passo 6).

---

## 6. Ottenere il link pubblico stabile (GitHub Release)

Un push di tag che inizia con `v` avvia automaticamente lo stesso workflow e,
se le build riescono, pubblica i DMG nella Release.

```powershell
git tag v1.0.0
git push origin v1.0.0
```

Attendi la fine dei tre job nella pagina **Actions**. Poi apri:

```text
https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/tag/v1.0.0
```

I link diretti ai file saranno:

```text
https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/download/v1.0.0/MedicalOCR-1.0.0-arm64.dmg
https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/download/v1.0.0/MedicalOCR-1.0.0-x86_64.dmg
https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/download/v1.0.0/SHA256SUMS-arm64.txt
https://github.com/fabrizioghisolfo-bot/medical-ocr/releases/download/v1.0.0/SHA256SUMS-x86_64.txt
```

Questi link sono nel repository pubblico `fabrizioghisolfo-bot/medical-ocr` e
sono scaricabili senza login. Se copi il progetto in un altro account,
sostituisci `fabrizioghisolfo-bot` con il nuovo nome utente. Se il repository è
privato, i link richiedono un account autorizzato.

Il workflow aggiorna la Release anche se il tag viene riutilizzato: se la
Release esiste già, i file vengono ricaricati con `--clobber`.

---

## 7. Installare il DMG sul Mac

1. Scarica il DMG adatto:
   - Apple Silicon: `MedicalOCR-1.0.0-arm64.dmg`;
   - Intel: `MedicalOCR-1.0.0-x86_64.dmg`.
2. Verifica lo SHA-256:

   ```bash
   cd ~/Downloads
   shasum -a 256 MedicalOCR-1.0.0-arm64.dmg
   ```

   Il valore deve corrispondere a quello in `SHA256SUMS-arm64.txt`.
3. Apri il DMG e trascina **Medical OCR** in **Applicazioni**.
4. Primo avvio: clic destro sull'app → **Apri** → **Apri**.
   Se richiesto: **Impostazioni di Sistema → Privacy e sicurezza → Apri
   comunque**.
5. Scegli una cartella locale (non iCloud/Dropbox/Google Drive) e crea
   l'archivio.
6. Prosegui con la [Guida di installazione Mac](INSTALLAZIONE_MAC.md).

I DMG generati dal workflow sono **firmati ad-hoc**, non notarizzati Apple:
per questo il primo avvio richiede il passaggio al punto 4. Per eliminare
l'avviso servono un certificato Developer ID e la notarizzazione, non
configurati in questo workflow.

---

## 8. Se qualcosa fallisce

1. Apri il run fallito nella pagina **Actions**.
2. Fai clic sul job rosso (`macOS arm64` o `macOS x86_64`).
3. Apri il passaggio rosso e copia le ultime righe del log.
4. I punti più probabili alla prima esecuzione sono:
   - installazione di Tesseract con micromamba;
   - `scripts/prepare_tesseract_macos.sh` (rilocazione dylib o download modelli);
   - test GUI offscreen su macOS;
   - creazione del DMG con `hdiutil`.

Se un passaggio fallisce, non viene pubblicata alcuna Release. I DMG vengono
caricati come artifact solo se il job arriva in fondo.

Per riprovare senza creare un nuovo commit:

1. apri il run fallito;
2. premi **Re-run jobs** → **Re-run all jobs**.

Per assistenza sono utili: URL del run, nome del job, nome del passaggio e
ultime 30–50 righe del log.

---

## 9. Aggiornamenti futuri

- Cambia la versione in `pyproject.toml` (per esempio `1.0.1`).
- Fai commit e push su `main`.
- Crea un nuovo tag:

  ```bash
  git tag v1.0.1
  git push origin v1.0.1
  ```

- Il workflow produrrà `MedicalOCR-1.0.1-arm64.dmg` e
  `MedicalOCR-1.0.1-x86_64.dmg` nella Release `v1.0.1`.

---

## 10. Firma e notarizzazione (facoltativo, per distribuzione pubblica)

Per distribuire senza avvisi Gatekeeper servono:

1. certificato **Developer ID Application**;
2. importazione del certificato e della password nel runner tramite GitHub
   Secrets;
3. `CODESIGN_IDENTITY` passato a `scripts/build_macos.sh`;
4. notarizzazione con `xcrun notarytool` e `xcrun stapler staple`.

Non inserire mai certificati, password o chiavi API nel repository: vanno
salvati in **Settings → Secrets and variables → Actions**. Questa parte non è
configurata nel workflow attuale.
