#!/usr/bin/env bash
# scripts/set-twilio.sh — let Sam's server send WhatsApp messages through Twilio, and restart Sam. Run it in your own
# terminal: the Auth Token is typed here, hidden, and goes over ssh, never into a chat.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/hpc.env
read -rp "Twilio Account SID (starts with AC): " sid
read -rsp "Twilio Auth Token (hidden): " token; echo
read -rp "Your WhatsApp number with country code [919999187079]: " to
to="${to:-919999187079}"; to="${to//[^0-9]/}"
[[ "$sid" == AC* ]] && [ -n "$token" ] && [ ${#to} -ge 10 ] || { echo "need the SID, the token and a full number"; exit 1; }
printf '%s\n%s\n%s\n' "$sid" "$token" "$to" | ssh -i "$HPC_KEY" -p "${HPC_PORT:-22}" -o BatchMode=yes -o LogLevel=ERROR \
  -o ControlPath=none "$HPC_USER@$HPC_HOST" "cd ~/$HPC_DIR && read -r sid && read -r token && read -r to && \
  sed -i '/^SAM_WHATSAPP_PROVIDER=/d; /^SAM_TWILIO_ACCOUNT_SID=/d; /^SAM_TWILIO_AUTH_TOKEN=/d; /^SAM_WHATSAPP_TO=/d' server/.env && \
  printf 'SAM_WHATSAPP_PROVIDER=twilio\nSAM_TWILIO_ACCOUNT_SID=%s\nSAM_TWILIO_AUTH_TOKEN=%s\nSAM_WHATSAPP_TO=%s\n' \
    \"\$sid\" \"\$token\" \"\$to\" >> server/.env && \
  tmux kill-session -t sam-server 2>/dev/null; \
  tmux new-session -d -s sam-server \"bash -c \\\"source infra/hpc/env.sh && cd server && uv run uvicorn sam.app:app \
--host 0.0.0.0 --port 8080 --no-access-log 2>&1 | tee -a /tmp/research_1/server.log\\\"\"; sleep 25; \
  curl -s -m 5 localhost:8080/health && echo ' Sam restarted with WhatsApp through Twilio'"
