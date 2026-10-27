#!/usr/bin/env bash
# infra/colab/evon.sh: Evon on a Colab GPU while the HPC's H100 is busy with other jobs (2026-10-27).
# Run on the Colab VM (over the SSH that infra/colab/ssh-cell.sh opens):
#
#   bash evon.sh KEY      installs vLLM 0.31.0 (the HPC's), downloads Evon (~60 GB), serves it with KEY as its
#                         API key behind an https tunnel, and prints that address for SAM_LLM_BASE_URL on the HPC
#
# bf16 on an 80 GB GPU, as on the HPC. Smaller GPUs get FP8 weights (~30 GB): run the convo eval before trusting it.
# bge-m3 and Laya stay on the HPC: they are small enough to fit beside other people's jobs.
set -euo pipefail
KEY=${1:?"usage: evon.sh API_KEY"}
export HF_HOME=/content/hf HF_HUB_ENABLE_HF_TRANSFER=1
cd /content

total=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)
if [ "$total" -ge 79000 ]; then QUANT=""; UTIL=0.90; else QUANT="--quantization fp8"; UTIL=0.92; fi
[ "$total" -ge 39000 ] || { echo "this GPU has $total MiB: Evon needs 40 GB even in FP8" >&2; exit 1; }
echo "GPU: $(nvidia-smi --query-gpu=name --format=csv,noheader) ($total MiB): ${QUANT:-bf16}"

if [ ! -x /content/vllm/bin/vllm ]; then
  pip -q install uv
  uv venv -q /content/vllm --python 3.12
  VIRTUAL_ENV=/content/vllm uv pip install -q vllm==0.31.0 hf_transfer
fi
/content/vllm/bin/hf download gnani/gnani-evon-v3.3-30B-A3B > /dev/null

if ! curl -sf localhost:8000/health > /dev/null; then
  # the same flags as infra/hpc/gpu.sh; fewer drives at once, so the conversation state fits a smaller GPU
  setsid nohup /content/vllm/bin/vllm serve gnani/gnani-evon-v3.3-30B-A3B --served-model-name model \
    --host 127.0.0.1 --port 8000 --api-key "$KEY" $QUANT --gpu-memory-utilization $UTIL --max-num-seqs 16 \
    --trust-remote-code --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser nemotron_v3 \
    > /content/evon.log 2>&1 &
fi
for _ in $(seq 1 120); do curl -sf localhost:8000/health > /dev/null && break; sleep 10; done
curl -sf localhost:8000/health > /dev/null || { tail -30 /content/evon.log; exit 1; }

pgrep -x cloudflared -a | grep -q 8000 || setsid nohup cloudflared tunnel --no-autoupdate \
  --url http://localhost:8000 > /content/evon-tunnel.log 2>&1 &
for _ in $(seq 1 30); do
  url=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' /content/evon-tunnel.log | head -1) && [ -n "$url" ] && break
  sleep 2
done
echo "EVON_URL=$url/v1"
