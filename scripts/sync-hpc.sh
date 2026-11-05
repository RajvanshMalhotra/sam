#!/usr/bin/env bash
# scripts/sync-hpc.sh — push code from the Mac (source of truth) to the HPC mirror.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
rsync -a --delete \
  --exclude '.git' --exclude '.superpowers' --exclude 'scripts/hpc.env' --exclude '.env' \
  --exclude 'server/.venv' --exclude 'android/.gradle' --exclude 'build/' \
  --exclude 'android/local.properties' --exclude '*.before_stop_*' --exclude '*.jks' --exclude 'server/var' --exclude '*.apk' \
  -e "ssh -i $HPC_KEY -p ${HPC_PORT:-22} -o BatchMode=yes -o LogLevel=ERROR -o ControlMaster=auto -o ControlPath=~/.ssh/cm-sam-%C -o ControlPersist=15m" \
  ./ "$HPC_USER@$HPC_HOST:$HPC_DIR/"
