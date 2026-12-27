#!/usr/bin/env bash
# Prepara vendor/tesseract su macOS con eseguibile, dylib e modelli OCR.
# Va eseguito SOLO su macOS. Scarica i modelli solo se non sono già presenti
# (Internet è necessario solo in fase di sviluppo/build, mai a runtime).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERRORE: questo script va eseguito su macOS." >&2
  exit 1
fi

TESS_BIN="${TESSERACT_BIN:-$(command -v tesseract || true)}"
if [[ -z "$TESS_BIN" || ! -x "$TESS_BIN" ]]; then
  echo "ERRORE: Tesseract non trovato. Installa Tesseract 5 con Homebrew (brew install tesseract) oppure con micromamba/conda-forge e riprova." >&2
  exit 1
fi

TESS_BIN_DIR="$(cd "$(dirname "$TESS_BIN")" && pwd)"
# Radice dell'ambiente che contiene Tesseract: /opt/homebrew per Homebrew,
# $CONDA_PREFIX (o ambiente micromamba) per le installazioni conda-forge.
ENV_PREFIX="$(cd "$TESS_BIN_DIR/.." && pwd)"

DEST="$ROOT/vendor/tesseract"
rm -rf "$DEST"
mkdir -p "$DEST/lib" "$DEST/tessdata/configs" "$DEST/tessdata/tessconfigs"

echo "Copia Tesseract: $TESS_BIN"
cp "$TESS_BIN" "$DEST/tesseract"
chmod u+w "$DEST/tesseract"

BREW_PREFIX="$(brew --prefix 2>/dev/null || echo /usr/local)"
TESS_PREFIX="$(brew --prefix tesseract 2>/dev/null || true)"

SHARE_DIRS=(
  "$ENV_PREFIX/share/tessdata"
  "$ENV_PREFIX/share/tesseract-ocr/5/tessdata"
  "$ENV_PREFIX/share/tesseract-ocr/4.00/tessdata"
  "${TESSDATA_PREFIX:-}"
  "${TESS_PREFIX:+$TESS_PREFIX/share/tessdata}"
  "$BREW_PREFIX/share/tessdata"
  "$BREW_PREFIX/share/tesseract-ocr/5/tessdata"
  "/opt/homebrew/share/tessdata"
  "/usr/local/share/tessdata"
)

find_model() {
  local lang="$1" dir
  for dir in "${SHARE_DIRS[@]}"; do
    [[ -n "$dir" && -f "$dir/$lang.traineddata" ]] && { echo "$dir/$lang.traineddata"; return 0; }
  done
  return 1
}

for lang in ita eng osd; do
  src="$(find_model "$lang" || true)"
  if [[ -n "$src" ]]; then
    cp "$src" "$DEST/tessdata/$lang.traineddata"
  else
    echo "Download modello $lang (solo build)..."
    # osd non è presente in tessdata_best: si usa tessdata_fast, che lo include.
    if [[ "$lang" == "osd" ]]; then
      repo="tessdata_fast"
    else
      repo="tessdata_best"
    fi
    url="https://github.com/tesseract-ocr/$repo/raw/main/$lang.traineddata"
    curl -fL --retry 3 -o "$DEST/tessdata/$lang.traineddata" "$url"
  fi
done

for dir in "${SHARE_DIRS[@]}"; do
  if [[ -n "$dir" && -d "$dir/configs" ]]; then
    cp -R "$dir/configs/." "$DEST/tessdata/configs/"
    break
  fi
done
for dir in "${SHARE_DIRS[@]}"; do
  if [[ -n "$dir" && -d "$dir/tessconfigs" ]]; then
    cp -R "$dir/tessconfigs/." "$DEST/tessdata/tessconfigs/"
    break
  fi
done

find_dep_file() {
  local base="$1" dir candidate
  for dir in "$DEST/lib" "$ENV_PREFIX/lib" "$BREW_PREFIX/lib" "${TESS_PREFIX:+$TESS_PREFIX/lib}" /opt/homebrew/lib /usr/local/lib; do
    [[ -n "$dir" && -f "$dir/$base" ]] && { echo "$dir/$base"; return 0; }
  done
  # Fallback per librerie in keg-only non linkate (es. icu, pango) o in
  # sottocartelle dell'ambiente conda.
  candidate="$(find "$ENV_PREFIX" "$BREW_PREFIX/opt" -maxdepth 4 -type f -name "$base" 2>/dev/null | head -n 1 || true)"
  if [[ -n "$candidate" ]]; then
    echo "$candidate"
    return 0
  fi
  return 1
}

process_file() {
  local file="$1" ref_prefix="$2" dep base src dest deps
  deps="$(otool -L "$file" | tail -n +2 | awk '{print $1}')"
  while IFS= read -r dep; do
    [[ -z "$dep" ]] && continue
    case "$dep" in
      /System/*|/usr/lib/*|@executable_path/*|@loader_path/*) continue ;;
      @rpath/*) base="${dep#@rpath/}" ;;
      *) base="$(basename "$dep")" ;;
    esac
    if [[ "$dep" == @rpath/* ]]; then
      src="$(find_dep_file "$base" || true)"
    else
      src="$dep"
    fi
    if [[ -z "${src:-}" || ! -f "$src" ]]; then
      echo "ERRORE: dipendenza non trovata per $file: $dep" >&2
      exit 1
    fi
    dest="$DEST/lib/$base"
    if [[ ! -f "$dest" ]]; then
      cp "$src" "$dest"
      chmod u+w "$dest"
      install_name_tool -id "@loader_path/$base" "$dest"
      process_file "$dest" "@loader_path"
    fi
    install_name_tool -change "$dep" "$ref_prefix/$base" "$file"
  done <<< "$deps"
}

echo "Raccolta e rilocazione delle librerie dinamiche..."
process_file "$DEST/tesseract" "@loader_path/lib"

# Le modifiche a install_name invalidano la firma ad-hoc: si rifirma tutto.
for binary in "$DEST/tesseract" "$DEST"/lib/*.dylib; do
  [[ -f "$binary" ]] || continue
  codesign --force --sign - "$binary" >/dev/null 2>&1 || true
done

# Le righe di intestazione di otool -L terminano con ":" e contengono il
# percorso assoluto del file analizzato: vanno escluse dal controllo.
UNRESOLVED="$(otool -L "$DEST/tesseract" "$DEST"/lib/*.dylib 2>/dev/null | grep -v ':$' | grep -E '(/opt/homebrew|/usr/local|/Users/|/private/|@@HOMEBREW)' || true)"
if [[ -n "$UNRESOLVED" ]]; then
  echo "ERRORE: restano dipendenze assolute esterne al bundle:" >&2
  echo "$UNRESOLVED" >&2
  exit 1
fi

"$DEST/tesseract" --version | head -n 1
"$DEST/tesseract" --tessdata-dir "$DEST/tessdata" --list-langs
echo "Tesseract macOS pronto in: $DEST"
