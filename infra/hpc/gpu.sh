#!/usr/bin/env bash
# infra/hpc/gpu.sh: Sam's three GPU services on the HPC, stopped and started exactly as they ran (2026-10-21).
#
#   bash infra/hpc/gpu.sh status          what runs, and how much GPU memory each takes
#   bash infra/hpc/gpu.sh start           Evon + bge-m3 + Laya, the full setup (Evon reserves 72% of the GPU)
#   bash infra/hpc/gpu.sh start lean      the same, Evon at 68% (a smaller conversation cache) and no Laya: ~22 GB free
#   bash infra/hpc/gpu.sh start shared    beside other people's jobs: Evon in FP8 (31.5 GiB weights) at 40%, 8 drives,
#                                          32k tokens each, bge-m3 at 3%, no Laya: ~41 GB in all
#   bash infra/hpc/gpu.sh start quantised all of Sam beside other jobs: shared, with Laya: ~43 GB (2026-11-09)
#
# FP8 is a checkpoint made once on the CPU (infra/hpc/evon_fp8.py → $SAM_LARGE/evon-fp8): vLLM's own
# --quantization fp8 first loads all 60 GB in bf16, and ran out of memory beside other jobs.
# Start it from a plain shell, never inside tmux: sessions started from tmux died with no log.
#   bash infra/hpc/gpu.sh start remote    bge-m3 + Laya only, for an Evon served elsewhere (infra/colab/evon.sh)
#   bash infra/hpc/gpu.sh stop            stop all three: frees ~82 GB (Sam can't answer until `start`)
#   bash infra/hpc/gpu.sh stop laya       stop only Laya (Sam carries on; Evon picks tools without the hint): +7.9 GB
#
# Run from the project root on the HPC. Each service runs in its own tmux session, logging to $SAM_LARGE.
# Nothing a driver owns lives on the GPU: memories, voices, the wake word and the trip log are on disk in server/var.
# Evon's GPU cache only holds the conversation in progress and is rebuilt on the next request.
set -euo pipefail
cd "$(dirname "$0")/../.."
source infra/hpc/env.sh

EVON_UTIL_FULL=0.72   # 59.2 GiB weights + 6.1 GiB conversation cache (937k tokens) + ~2 GiB working memory
EVON_UTIL_LEAN=0.68   # same weights, ~2.3 GiB cache (~355k tokens: still ~20 drives at once; 131k tokens per request fits)
# Shared: Evon is mostly Mamba layers, so its conversation cache is small and the weights are nearly all of it;
# FP8 halves them. A demo has a drive or two, and a turn's prompt is well under 32k tokens.
EVON_SHARED="--gpu-memory-utilization 0.40 --max-num-seqs 8 --max-model-len 32768"

evon() {   # $1: vLLM's args; $2: the model, Gnani's own (bf16) unless given
  tmux new-session -d -s sam-evon "bash -c \"source $PWD/infra/hpc/env.sh && source \$SAM_LARGE/venvs/vllm/bin/activate && \
    vllm serve ${2:-gnani/gnani-evon-v3.3-30B-A3B} --served-model-name model --host 127.0.0.1 --port 8000 \
    $1 --trust-remote-code \
    --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser nemotron_v3 \
    >> \$SAM_LARGE/evon.log 2>&1; echo EXIT \$? >> \$SAM_LARGE/evon.log\""
}
embed() {   # $1: its share of the GPU
  tmux new-session -d -s sam-embed "bash -c \"source $PWD/infra/hpc/env.sh && source \$SAM_LARGE/venvs/vllm/bin/activate && \
    vllm serve BAAI/bge-m3 --runner pooling --host 127.0.0.1 --port 8001 \
    --max-model-len 1024 --gpu-memory-utilization $1 >> \$SAM_LARGE/embed.log 2>&1; echo EXIT \$? >> \$SAM_LARGE/embed.log\""
}
laya() {
  tmux new-session -d -s sam-laya "bash -c \"export HF_HOME=$SAM_LARGE/hf LAYA_CKPT=$SAM_LARGE/laya_tools_ft; \
    cd $PWD/infra/hpc/laya && $SAM_LARGE/laya-venv/bin/python -m uvicorn serve:app --host 127.0.0.1 --port 8002 \
    2>&1 | tee $SAM_LARGE/laya_serve.log\""
}

running() { tmux has-session -t "$1" 2>/dev/null; }

wait_ready() {   # name url: until the service answers (Evon takes ~2-3 min to load and warm up)
  for _ in $(seq 1 90); do curl -sf "$2" >/dev/null && { echo "$1 ready"; return; }; sleep 5; done
  echo "$1 not answering after 7 min: see its log in \$SAM_LARGE" >&2; return 1
}

status() {
  for s in sam-evon sam-embed sam-laya sam-server; do printf '%-11s %s\n' "$s" "$(running $s && echo running || echo stopped)"; done
  nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader
  nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader
}

case "${1:-status}" in
  status) status ;;
  start)
    lean="${2:-}"
    running sam-embed || embed "$([ "$lean" = shared ] || [ "$lean" = quantised ] && echo 0.03 || echo 0.05)"
    if [ "$lean" = remote ]; then   # Evon runs elsewhere (infra/colab/evon.sh): only bge-m3 and Laya here, ~11 GB
      running sam-laya || laya
      wait_ready bge-m3 http://127.0.0.1:8001/health; wait_ready Laya http://127.0.0.1:8002/docs; status; exit
    fi
    case "$lean" in
      lean) args="--gpu-memory-utilization $EVON_UTIL_LEAN --max-num-seqs 64" ;;
      shared|quantised) args="$EVON_SHARED" ;;
      *) args="--gpu-memory-utilization $EVON_UTIL_FULL --max-num-seqs 64" ;;
    esac
    model=""; { [ "$lean" = shared ] || [ "$lean" = quantised ]; } && model="$SAM_LARGE/evon-fp8"
    running sam-evon || evon "$args" "$model"
    [ "$lean" = lean ] || [ "$lean" = shared ] || running sam-laya || laya
    wait_ready bge-m3 http://127.0.0.1:8001/health
    wait_ready Evon http://127.0.0.1:8000/health
    [ "$lean" = lean ] || [ "$lean" = shared ] || wait_ready Laya http://127.0.0.1:8002/docs
    status ;;
  stop)
    for s in ${2:-sam-evon sam-embed sam-laya}; do s="sam-${s#sam-}"; running "$s" && tmux kill-session -t "$s" && echo "stopped $s"; done
    sleep 5; status ;;
  *) echo "usage: gpu.sh status | start [lean|shared|quantised|remote] | stop [evon|embed|laya]" >&2; exit 2 ;;
esac
