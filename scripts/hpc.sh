#!/usr/bin/env bash
# scripts/hpc.sh — run a command in the HPC project dir with the HPC env loaded.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
# One shared connection: sshd penalises sources that open many connections quickly.
ssh -i "$HPC_KEY" -p "${HPC_PORT:-22}" -o BatchMode=yes -o LogLevel=ERROR -o ControlMaster=auto -o ControlPath=~/.ssh/cm-sam-%C -o ControlPersist=15m "$HPC_USER@$HPC_HOST" \
  "cd ~/$HPC_DIR && source infra/hpc/env.sh && $*"
