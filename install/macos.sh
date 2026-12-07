#!/bin/bash
# Installa (o aggiorna) Sottovoce su un Mac con Apple Silicon, in una riga:
#
#   curl -fsSL https://raw.githubusercontent.com/AleFlu/Sottovoce/main/install/macos.sh | bash
#
# Scarica l'ultima versione dalla pagina Releases e la mette in Applicazioni. Scaricata con
# curl, l'app non viene bloccata da macOS all'apertura (l'app non è firmata da Apple: il
# progetto è gratuito). Per provarlo: SOTTOVOCE_URL (zip), SOTTOVOCE_DIR (cartella), SOTTOVOCE_NO_OPEN=1.
set -euo pipefail

URL="${SOTTOVOCE_URL:-https://github.com/AleFlu/Sottovoce/releases/latest/download/Sottovoce-macOS-arm64.zip}"
APP="Sottovoce.app"

if [ "$(uname -s)" != "Darwin" ]; then
    echo "Questo comando è per macOS. Su Windows: vedi il README." >&2
    exit 1
fi
if [ "$(uname -m)" != "arm64" ]; then
    echo "L'app pronta è per i Mac con Apple Silicon (M1 e successivi)." >&2
    echo "Su un Mac Intel si compila dal codice: vedi \"Build from source\" nel README." >&2
    exit 1
fi
if pgrep -xq Sottovoce; then
    echo "Sottovoce è aperta: chiudila e rilancia il comando." >&2
    exit 1
fi

if [ -n "${SOTTOVOCE_DIR:-}" ]; then
    DEST="$SOTTOVOCE_DIR"
elif [ -w /Applications ]; then
    DEST="/Applications"
else
    DEST="$HOME/Applications"
fi
mkdir -p "$DEST"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Scarico Sottovoce…"
curl -fL --progress-bar -o "$TMP/Sottovoce.zip" "$URL"
ditto -x -k "$TMP/Sottovoce.zip" "$TMP/app"
if [ ! -d "$TMP/app/$APP" ]; then
    echo "Il file scaricato non contiene $APP." >&2
    exit 1
fi

rm -rf "${DEST:?}/$APP"
mv "$TMP/app/$APP" "$DEST/"
xattr -dr com.apple.quarantine "$DEST/$APP" 2>/dev/null || true
echo "Sottovoce è in $DEST."

if [ -z "${SOTTOVOCE_NO_OPEN:-}" ]; then
    open "$DEST/$APP"
fi
