#!/usr/bin/env bash
# Mega AI installer for macOS and Linux. Downloads the one-file Mega AI and runs it.
# Copy-paste in Terminal:
#   curl -fsSL https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_macos_linux.sh | bash
set -e
BASE="https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai"
DIR="$HOME/MegaAI"
mkdir -p "$DIR"
DEST="$DIR/mega_ai.py"
echo "Downloading Mega AI to $DEST ..."
curl -fsSL "$BASE/mega_ai.py" -o "$DEST"
if command -v python3 >/dev/null 2>&1; then
  PY=python3
elif command -v python >/dev/null 2>&1; then
  PY=python
else
  echo "Python 3 is needed. Install it from https://www.python.org/downloads/ and run this again."
  exit 1
fi
exec "$PY" "$DEST" "$@"
