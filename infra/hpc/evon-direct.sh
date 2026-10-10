#!/usr/bin/env bash
# Serves Evon directly on the GPU, outside SLURM. The user approved this on 2026-10-10 because the
# only H100 is held by another user's multi-day SLURM job. Memory is capped at 72% of the card so
# that job keeps headroom; stop with: tmux kill-session -t sam-evon
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/env.sh"
tmux kill-session -t sam-evon 2>/dev/null || true
tmux new-session -d -s sam-evon "source $HERE/env.sh && source \$SAM_LARGE/venvs/vllm/bin/activate && \
  vllm serve gnani/gnani-evon-v3.3-30B-A3B --served-model-name model --host 127.0.0.1 --port 8000 \
  --max-model-len 8192 --gpu-memory-utilization 0.72 --max-num-seqs 64 --trust-remote-code \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser nemotron_v3 \
  2>&1 | tee -a \$SAM_LARGE/evon.log"
echo "started sam-evon (log: $SAM_LARGE/evon.log)"
