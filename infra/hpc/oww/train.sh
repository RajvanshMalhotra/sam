#!/usr/bin/env bash
# Trains the "Hey Sam" openWakeWord model. Usage: train.sh generate|augment|train
# Each stage is resumable; run them in order. Output: $SAM_LARGE/oww/hey_sam_model/hey_sam.onnx
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"
cd "$SAM_LARGE/oww"
cp "$HERE/hey_sam.yml" hey_sam.yml
# The trainer starts cpu_count/2 data workers (128 here); cap it on this shared machine.
# (train.py has CRLF line endings, hence the optional \r.)
sed -i -E 's/n_cpus = os\.cpu_count\(\)(\r?)$/n_cpus = int(os.environ.get("OWW_CPUS", os.cpu_count()))\1/' \
  openWakeWord/openwakeword/train.py
export OWW_CPUS="${OWW_CPUS:-32}"
ulimit -n 65536
case "${1:?generate|augment|train}" in
  generate) flag=--generate_clips ;;
  augment)  flag=--augment_clips ;;
  train)    flag=--train_model ;;
  *) echo "unknown stage $1" >&2; exit 2 ;;
esac
exec venv/bin/python openWakeWord/openwakeword/train.py --training_config hey_sam.yml "$flag"
