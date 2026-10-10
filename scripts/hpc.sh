#!/usr/bin/env bash
# scripts/hpc.sh — run a command in the HPC project dir with the HPC env loaded.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
ssh -i "$HPC_KEY" -o BatchMode=yes -o LogLevel=ERROR "$HPC_USER@$HPC_HOST" \
  "cd ~/$HPC_DIR && source infra/hpc/env.sh && $*"
