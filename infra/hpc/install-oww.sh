#!/usr/bin/env bash
# Training environment for the custom "Hey Sam" openWakeWord model. Idempotent.
# Downloads ~18 GB of public training data into $SAM_LARGE/oww.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/env.sh"
OWW="$SAM_LARGE/oww"
mkdir -p "$OWW" && cd "$OWW"

test -d openWakeWord || git clone -q https://github.com/dscripka/openWakeWord
git -C openWakeWord checkout -q 368c037
# openWakeWord's trainer imports the v2 layout (generate_samples.py at the repo root)
test -d piper-sample-generator || git clone -q https://github.com/rhasspy/piper-sample-generator
git -C piper-sample-generator checkout -q v2.0.0

if [ ! -x venv/bin/python ]; then
  uv venv -q --python 3.10 venv
fi
VIRTUAL_ENV="$OWW/venv" uv pip install -q \
  torch==2.1.2 torchaudio==2.1.2 "numpy<2" scipy==1.11.4 scikit-learn tqdm pyyaml requests \
  piper-phonemize==1.1.0 webrtcvad mutagen==1.47.0 torchinfo==1.8.0 torchmetrics==1.2.0 \
  speechbrain==0.5.14 audiomentations==0.33.0 torch-audiomentations==0.11.0 acoustics==0.2.6 \
  "setuptools<70" pronouncing==0.2.0 datasets==2.14.6 deep-phonemizer==0.0.19 onnx onnxruntime==1.17.3
VIRTUAL_ENV="$OWW/venv" uv pip install -q --no-deps -e ./openWakeWord

dl() {
  test -s "$2" && return 0
  curl -fsSL --retry 3 -C - -o "$2.part" "$1"
  mv -f "$2.part" "$2"
}
REL=https://github.com/dscripka/openWakeWord/releases/download/v0.5.1
mkdir -p openWakeWord/openwakeword/resources/models
for m in embedding_model.onnx melspectrogram.onnx; do dl "$REL/$m" "openWakeWord/openwakeword/resources/models/$m"; done
dl "$REL/hey_jarvis_v0.1.onnx" "openWakeWord/openwakeword/resources/models/hey_jarvis_v0.1.onnx"
dl https://github.com/rhasspy/piper-sample-generator/releases/download/v2.0.0/en_US-libritts_r-medium.pt \
  piper-sample-generator/models/en_US-libritts_r-medium.pt
HF=https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main
dl "$HF/validation_set_features.npy" validation_set_features.npy
dl "$HF/openwakeword_features_ACAV100M_2000_hrs_16bit.npy" openwakeword_features_ACAV100M_2000_hrs_16bit.npy
echo "oww env ready: $OWW"
