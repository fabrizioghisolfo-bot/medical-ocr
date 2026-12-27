# Medical OCR 1.0.0 — macOS

Build macOS generata con GitHub Actions (run `52159142942`) su runner
`macos-15` (arm64) e `macos-15-intel` (x86_64). Entrambi i job hanno superato
**96 test** e prodotto il rispettivo DMG.

## Download

| Mac | File | SHA-256 |
|---|---|---|
| Apple Silicon (M1/M2/M3/M4…) | `MedicalOCR-1.0.0-arm64.dmg` | `b9723beebcfa4e1c46e14b633fd184069dc7b022e3ef530ec0f18569c2bcfe81` |
| Intel | `MedicalOCR-1.0.0-x86_64.dmg` | `91c82d2acac2c16cd07edd44914fce0c8426f7f5e7c3165afac2f9cea372c94b` |

Scarica il file adatto dal menu Apple → **Informazioni su questo Mac**:
«Chip Apple M…» → arm64; «Processore Intel» → x86_64.

## Requisiti

- macOS 15 Sequoia o successivo.
- Circa 1,5 GB di spazio libero.
- L'app funziona offline dopo l'installazione; non richiede Tesseract di
  sistema, Python o connessione a Internet.

## Installazione

1. Scarica il DMG e, facoltativamente, verifica lo SHA-256:

   ```bash
   shasum -a 256 MedicalOCR-1.0.0-arm64.dmg
   ```

2. Apri il DMG e trascina **Medical OCR** in **Applicazioni**.
3. Primo avvio: clic destro su Medical OCR → **Apri** → **Apri**.
   Se richiesto: **Impostazioni di Sistema → Privacy e sicurezza → Apri
   comunque**.
4. Scegli una cartella locale non sincronizzata con iCloud/Dropbox/Google
   Drive/OneDrive e crea l'archivio Excel.

## Note importanti

- I DMG sono firmati **ad-hoc** e non notarizzati Apple. Gatekeeper chiederà
  conferma al primo avvio; non disattivare Gatekeeper a livello di sistema.
- I test automatici (inclusi quelli GUI offscreen) sono stati eseguiti sui
  runner macOS. Non è stato eseguito un collaudo manuale del DMG su un Mac
  fisico.
- Medical OCR è uno strumento di trascrizione e archiviazione, non un
  dispositivo medico: i risultati OCR vanno verificati rispetto al PDF
  originale.
- PyMuPDF è AGPL-3.0 o licenza commerciale; vedi `THIRD_PARTY_NOTICES.md` nel
  repository.

Guida completa: `docs/INSTALLAZIONE_MAC.md` nel repository.
