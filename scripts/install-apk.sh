#!/usr/bin/env bash
# Copies the debug APK from the HPC and installs it on the USB-connected phone.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
ADB="${ADB:-$HOME/Library/Android/platform-tools/adb}"
TMP="$(mktemp -d)"
scp -i "$HPC_KEY" -P "${HPC_PORT:-22}" -q -o ControlMaster=auto -o ControlPath=~/.ssh/cm-sam-%C -o ControlPersist=15m "$HPC_USER@$HPC_HOST:$HPC_DIR/android/app/build/outputs/apk/debug/app-debug.apk" "$TMP/sam.apk"
"$ADB" install -r "$TMP/sam.apk"
rm -rf "$TMP"
