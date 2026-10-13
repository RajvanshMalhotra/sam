#!/usr/bin/env bash
# Fetches Vosk's small Hindi model (Apache 2.0, ~42 MB) for the test page's rough on-device transcript.
# vosk-browser loads a .tar.gz of the model folder, so the published zip is repacked. Kept out of git.
set -euo pipefail
NAME=vosk-model-small-hi-0.22
cd "$(dirname "$0")/../sam/web"
mkdir -p vosk && cd vosk
[ -f "$NAME.tar.gz" ] && { echo "already there: $(pwd)/$NAME.tar.gz"; exit 0; }
tmp=$(mktemp -d)
curl -fsSL -o "$tmp/$NAME.zip" "https://alphacephei.com/vosk/models/$NAME.zip"
unzip -q "$tmp/$NAME.zip" -d "$tmp"
tar -czf "$NAME.tar.gz" -C "$tmp" "$NAME"
rm -rf "$tmp"
echo "wrote $(pwd)/$NAME.tar.gz"
