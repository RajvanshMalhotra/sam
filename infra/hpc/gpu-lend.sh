#!/usr/bin/env bash
# infra/hpc/gpu-lend.sh: lend Sam's GPU memory to a friend's training run, on their own trigger (2026-10-21).
#
# Runs in tmux under this account and waits. The friend runs /tmp/sam-gpu/borrow-gpu.sh (copied there by this
# watcher, so another HPC user can run it too) with the key from ~/.sam-gpu-key:
#
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY -- python train.py ...         Sam slims down (~22 GB free, Sam keeps working),
#                                                                      the command runs, then Sam gets it all back
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY --all -- python train.py ...   Sam stops on the GPU (~82 GB free) meanwhile
#   bash /tmp/sam-gpu/borrow-gpu.sh KEY status | done                  what's lent now / give it back by hand
#
# Start: tmux new-session -d -s gpu-lend "bash infra/hpc/gpu-lend.sh"   (from the project root)
# DRY=1 only says what it would do. Giving back waits until the GPU has room for Sam's full setup (others' jobs
# share this H100); meanwhile Sam runs lean if that fits.
set -uo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
SHARED=/tmp/sam-gpu
KEYFILE=$HOME/.sam-gpu-key
FULL_MB=82000    # Evon at 72% (69 GB) + Laya (8 GB) + bge-m3 (2.6 GB), with a little room
LEAN_MB=68000    # Evon at 68% + bge-m3

[ -s "$KEYFILE" ] || { head -c 6 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$KEYFILE"; chmod 600 "$KEYFILE"; }
KEY=$(cat "$KEYFILE")
mkdir -p "$SHARED" && chmod 1777 "$SHARED"
cp infra/hpc/borrow-gpu.sh "$SHARED/borrow-gpu.sh" && chmod 755 "$SHARED/borrow-gpu.sh"
[ -f "$SHARED/state" ] || echo normal > "$SHARED/state"
chmod 644 "$SHARED/state" 2>/dev/null

say() { echo "$(date '+%F %T') $*" | tee -a "$SHARED/log"; }
gpu() { if [ "${DRY:-}" = 1 ]; then say "(dry) gpu.sh $*"; else bash "$ROOT/infra/hpc/gpu.sh" "$@" >> "$SHARED/log" 2>&1; fi; }
state() { echo "$1" > "$SHARED/state"; say "state: $1"; }
free_mb() { nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | head -1; }
# memory Sam could have if every one of its own processes stopped: free now + what this account's processes hold
room_mb() {
  local mine=0 pid mb
  while IFS=', ' read -r pid mb; do
    [ "$(ps -o user= -p "$pid" 2>/dev/null)" = "$(id -un)" ] && mine=$((mine + mb))
  done < <(nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader,nounits)
  echo $(( $(free_mb) + mine ))
}

lend() {   # lean | all
  if [ "$1" = all ]; then
    state "freeing-all"; gpu stop
  else
    state "freeing-lean"; gpu stop laya; gpu stop evon; gpu start lean
  fi
  sleep 5
  state "lent-$1 $(free_mb) MiB free"
}

give_back() {
  local room; room=$(room_mb)
  if [ "$room" -ge "$FULL_MB" ]; then
    state "restoring"; gpu stop evon; gpu start; state normal; return 0
  fi
  if [ "$room" -ge "$LEAN_MB" ] && ! tmux has-session -t sam-evon 2>/dev/null; then
    gpu start lean       # Sam back to work while the GPU is still busy with someone else's job
  fi
  echo "giving back: waiting for room ($room of $FULL_MB MiB)" > "$SHARED/state"
  return 1
}

say "watching $SHARED/request (key in $KEYFILE)"
pending=""
last_touch=0
while true; do
  if [ -f "$SHARED/request" ]; then
    read -r k what < "$SHARED/request"; rm -f "$SHARED/request"
    if [ "$k" != "$KEY" ]; then
      say "request with a wrong key ignored"
    else
      now=$(cut -d' ' -f1 "$SHARED/state")
      case "$what" in
        lean|all) case "$now" in lent-*) say "already lent ($now)";; *) pending=""; lend "$what";; esac ;;
        done) pending=done ;;
        *) say "unknown request: $what" ;;
      esac
    fi
  fi
  if [ "$pending" = done ]; then give_back && pending=""; fi
  if [ $(( $(date +%s) - last_touch )) -ge 3600 ]; then   # the HPC deletes /tmp files untouched for ~10 days
    touch "$SHARED" "$SHARED"/* 2>/dev/null; last_touch=$(date +%s)
  fi
  sleep "${POLL_S:-10}"
done
