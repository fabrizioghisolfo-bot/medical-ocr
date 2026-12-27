#!/usr/bin/env bash
# Build macOS (Apple Silicon o Intel) di Medical OCR: .app + .dmg.
# Va eseguito su macOS, con Xcode Command Line Tools, Homebrew, Tesseract 5
# e le dipendenze Python di requirements-dev.txt.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERRORE: la build macOS va eseguita su macOS." >&2
  exit 1
fi

PYTHON="${PYTHON:-python3}"
VERSION="1.0.0"

"$PYTHON" - <<'PY'
import sys
missing = []
for module in ("PyInstaller", "PySide6", "pymupdf", "cv2", "openpyxl", "numpy"):
    try:
        __import__(module)
    except Exception as exc:
        missing.append(f"{module}: {exc}")
if missing:
    print("Dipendenze mancanti:", *missing, sep="\n  ")
    sys.exit(1)
print("Dipendenze Python OK")
PY

echo "1/5 - Preparazione Tesseract e modelli OCR..."
bash scripts/prepare_tesseract_macos.sh

echo "2/5 - Generazione icona .icns..."
TMPDIR_ICON="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_ICON"' EXIT
ICONSET="$TMPDIR_ICON/MedicalOCR.iconset"
mkdir -p "$ICONSET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" src/medical_ocr/resources/app.png --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" src/medical_ocr/resources/app.png --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o packaging/MedicalOCR.icns

echo "3/5 - PyInstaller (.app)..."
"$PYTHON" -m PyInstaller --noconfirm --clean packaging/medical_ocr.spec

APP="dist/MedicalOCR.app"
if [[ ! -d "$APP" ]]; then
  APP="$(find dist -maxdepth 4 -type d -name 'MedicalOCR.app' | head -n 1 || true)"
fi
if [[ -z "$APP" || ! -d "$APP" ]]; then
  echo "ERRORE: MedicalOCR.app non prodotto da PyInstaller." >&2
  exit 1
fi

echo "4/5 - Documentazione, verifica CLI e firma..."
mkdir -p "$APP/Contents/Resources/Documentazione"
cp docs/UTENTE.md docs/THIRD_PARTY_NOTICES.md "$APP/Contents/Resources/Documentazione/"
if [[ -f vendor/tesseract/LICENSE-tesseract.txt ]]; then
  cp vendor/tesseract/LICENSE-tesseract.txt "$APP/Contents/Resources/Documentazione/LICENSE-Tesseract.txt"
fi

CLI="$(find "$APP" -type f -name 'MedicalOCR-CLI' -perm -111 2>/dev/null | head -n 1 || true)"
if [[ -n "$CLI" ]]; then
  "$CLI" --json engine >/dev/null
  echo "CLI inclusa verificata: $CLI"
else
  echo "AVVISO: MedicalOCR-CLI non trovato dentro il bundle; verra testata la GUI."
fi

IDENTITY="${CODESIGN_IDENTITY:--}"
if [[ "$IDENTITY" == "-" ]]; then
  codesign --force --deep --sign - "$APP"
else
  codesign --force --deep --options runtime --timestamp --sign "$IDENTITY" "$APP"
fi
codesign --verify --deep --strict "$APP"

echo "5/5 - Creazione DMG..."
STAGE="$TMPDIR_ICON/dmg"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
DMG="dist/MedicalOCR-${VERSION}.dmg"
hdiutil create -volname "Medical OCR" -srcfolder "$STAGE" -ov -format UDZO "$DMG"

echo "Build macOS completata."
echo "  App: $APP"
echo "  DMG: $DMG"
echo "Nota: per distribuire senza avvisi Gatekeeper serve firma Developer ID + notarizzazione."

