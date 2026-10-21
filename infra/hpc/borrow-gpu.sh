#!/usr/bin/env bash
# Borrow GPU memory from Sam (the voice assistant on this H100) for a training run, and give it back after.
#
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY -- python train.py --epochs 20     ~22 GB more free; Sam keeps working
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY --all -- python train.py ...       ~82 GB more free; Sam is off meanwhile
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY                                    free it and wait; run your job yourself,
#                                                                          then: bash /tmp/sam-gpu/borrow-gpu.sh KEY done
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY status
#
# With a command, Sam gets the GPU back as soon as the command ends (finished, failed or Ctrl-C). Run it inside
# tmux or screen so a dropped SSH connection doesn't end the training.
set -uo pipefail
SHARED=/tmp/sam-gpu
KEY=${1:?"usage: borrow-gpu.sh KEY [--all] [-- command...] | KEY status | KEY done"}; shift
how=lean

ask() { echo "$KEY $1" > "$SHARED/request.$$" && chmod 666 "$SHARED/request.$$" && mv -f "$SHARED/request.$$" "$SHARED/request"; }
state() { cat "$SHARED/state" 2>/dev/null || echo "no watcher: ask the owner to start gpu-lend"; }

case "${1:-}" in
  status) state; nvidia-smi --query-gpu=memory.used,memory.free,memory.total --format=csv; exit 0 ;;
  done) ask done; echo "Giving the GPU back to Sam."; exit 0 ;;
  --all) how=all; shift ;;
esac
[ "${1:-}" = "--" ] && shift

ask "$how"
echo "Asked Sam to free GPU memory ($how). Evon restarts smaller first: this takes 2-4 minutes."
for _ in $(seq 1 60); do       # up to 10 minutes
  s=$(state)
  case "$s" in lent-*) echo "Ready: $s"; break ;; esac
  sleep 10
done
case "$(state)" in lent-*) ;; *) echo "Not freed yet: $(state). Check: bash $SHARED/borrow-gpu.sh KEY status"; exit 1 ;; esac
nvidia-smi --query-gpu=memory.free --format=csv

if [ $# -eq 0 ]; then
  echo "Run your training now. When it's finished: bash $SHARED/borrow-gpu.sh KEY done"
  exit 0
fi
trap 'ask done; echo "Gave the GPU back to Sam."' EXIT
"$@"
