#!/usr/bin/env bash
# SSH into the Colab VM that infra/colab/ssh-setup.sh opened, through the HPC's cloudflared (2026-10-27): this Mac
# needs nothing but the key ~/.ssh/sam_colab.
#   bash scripts/colab-ssh.sh NAME.trycloudflare.com [command...]
set -euo pipefail
source "$(dirname "$0")/hpc.env"
H=${1:?"usage: colab-ssh.sh NAME.trycloudflare.com [command...]"}; shift
exec ssh -i ~/.ssh/sam_colab -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile=~/.ssh/known_hosts_colab -o ServerAliveInterval=30 \
  -o ProxyCommand="ssh -i $HPC_KEY -p $HPC_PORT -o BatchMode=yes -o LogLevel=ERROR $HPC_USER@$HPC_HOST /tmp/research_1/bin/cloudflared access ssh --hostname $H" \
  "root@$H" "$@"
