#!/bin/bash
#SBATCH --job-name=sam-evon
#SBATCH --partition=gpu
#SBATCH --gres=gpu:h100:1
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=12:00:00
#SBATCH --output=evon-%j.log
set -euo pipefail
source "$HOME/research_1/sam-co-passenger/infra/hpc/env.sh"
source "$SAM_LARGE/venvs/vllm/bin/activate"
exec vllm serve gnani/gnani-evon-v3.3-30B-A3B \
  --served-model-name model \
  --host 127.0.0.1 --port 8000 \
  --max-model-len 32768 \
  --gpu-memory-utilization 0.85 \
  --trust-remote-code \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --reasoning-parser nemotron_v3
