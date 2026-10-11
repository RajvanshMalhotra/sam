#!/usr/bin/env bash
# Finishes a large download with N parallel byte-range requests, resuming from an existing .part.
# Usage: fetch_parallel.sh <url> <output file> [connections=8]
set -euo pipefail
url="$1"; out="$2"; n="${3:-8}"
total=$(curl -sIL "$url" | grep -i '^content-length' | tail -1 | tr -dc '0-9')
start=$(stat -c %s "$out.part" 2>/dev/null || echo 0)
span=$(( (total - start + n - 1) / n ))
pids=()
for i in $(seq 0 $((n - 1))); do
  a=$(( start + i * span )); b=$(( a + span - 1 )); (( b >= total )) && b=$(( total - 1 ))
  (( a > b )) && continue
  seg="$out.seg$i"
  have=$(stat -c %s "$seg" 2>/dev/null || echo 0)
  want=$(( b - a + 1 ))
  if (( have < want )); then
    curl -fsSL --retry 5 -r "$(( a + have ))-$b" "$url" >> "$seg" &
    pids+=($!)
  fi
done
for p in "${pids[@]}"; do wait "$p"; done
for i in $(seq 0 $((n - 1))); do
  if [ -f "$out.seg$i" ]; then cat "$out.seg$i" >> "$out.part"; rm "$out.seg$i"; fi
done
[ "$(stat -c %s "$out.part")" = "$total" ] || { echo "size mismatch" >&2; exit 1; }
mv "$out.part" "$out"
echo "done: $out ($total bytes)"
