#!/usr/bin/env bash
# Serves bge-m3 embeddings for Sam's memory on the GPU beside Evon, outside SLURM (same arrangement as
# evon-direct.sh). It needs about 2 GB, so it's capped at 5% of the card.
# Stop with: tmux kill-session -t sam-embed
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/env.sh"
tmux kill-session -t sam-embed 2>/dev/null || true
tmux new-session -d -s sam-embed "source $HERE/env.sh && source \$SAM_LARGE/venvs/vllm/bin/activate && \
  vllm serve BAAI/bge-m3 --runner pooling --host 127.0.0.1 --port 8001 \
  --max-model-len 1024 --gpu-memory-utilization 0.05 \
  2>&1 | tee -a \$SAM_LARGE/embed.log"
echo "started sam-embed (log: $SAM_LARGE/embed.log)"
