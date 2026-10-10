#!/usr/bin/env bash
# Installs vLLM into its own venv under SAM_LARGE (kept out of the server's venv).
set -euo pipefail
source "$(dirname "$0")/env.sh"
VENV="$SAM_LARGE/venvs/vllm"
if [ ! -x "$VENV/bin/vllm" ]; then
  uv venv "$VENV" --python 3.12
  uv pip install --python "$VENV/bin/python" "vllm>=0.12.0"
fi
"$VENV/bin/vllm" --version
# Pre-download Evon's weights into HF_HOME (no GPU needed)
"$VENV/bin/hf" download gnani/gnani-evon-v3.3-30B-A3B >/dev/null && echo "weights ok"
