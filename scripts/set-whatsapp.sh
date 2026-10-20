#!/usr/bin/env bash
# scripts/set-whatsapp.sh — put the WhatsApp Cloud API token and your own number in the HPC's server/.env and
# restart Sam. Run it in your own terminal: the token is typed here, hidden, and goes over ssh, never into a chat.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
read -rsp "WhatsApp access token (from Meta's API Setup page; hidden): " token; echo
read -rp "Your WhatsApp number with country code (e.g. 919876543210): " to
to="${to//[^0-9]/}"
[ -n "$token" ] && [ ${#to} -ge 10 ] || { echo "need the token and a full number"; exit 1; }
printf '%s\n%s\n' "$token" "$to" | ssh -i "$HPC_KEY" -p "${HPC_PORT:-22}" -o BatchMode=yes -o LogLevel=ERROR \
  -o ControlPath=none "$HPC_USER@$HPC_HOST" "cd ~/$HPC_DIR && read -r token && read -r to && \
  sed -i '/^SAM_WHATSAPP_TOKEN=/d; /^SAM_WHATSAPP_TO=/d' server/.env && \
  printf 'SAM_WHATSAPP_TOKEN=%s\nSAM_WHATSAPP_TO=%s\n' \"\$token\" \"\$to\" >> server/.env && \
  grep -q '^SAM_WHATSAPP_PHONE_NUMBER_ID=' server/.env || echo 'SAM_WHATSAPP_PHONE_NUMBER_ID missing in server/.env'; \
  tmux kill-session -t sam-server 2>/dev/null; \
  tmux new-session -d -s sam-server \"bash -c \\\"source infra/hpc/env.sh && cd server && uv run uvicorn sam.app:app \
--host 0.0.0.0 --port 8080 --no-access-log 2>&1 | tee -a /tmp/research_1/server.log\\\"\"; sleep 25; \
  curl -s -m 5 localhost:8080/health && echo ' Sam restarted with WhatsApp'"
