# Sourced on the HPC. SAM_LARGE holds everything big (SDKs, caches, venvs, model weights).
# /home is 99% full and shared; /data/research_1 is used once the admin creates it.
if [ -d /data/research_1 ] && [ -w /data/research_1 ]; then
  export SAM_LARGE=/data/research_1
else
  export SAM_LARGE=/tmp/research_1
fi
export JAVA_HOME="$SAM_LARGE/jdk-17"
export ANDROID_HOME="$SAM_LARGE/android-sdk"
export GRADLE_USER_HOME="$SAM_LARGE/gradle-home"
export UV_CACHE_DIR="$SAM_LARGE/uv-cache"
export HF_HOME="$SAM_LARGE/hf"
export SAM_DATABASE_URL="postgresql://sam@/sam?host=$SAM_LARGE&port=5433"
export PATH="$HOME/.local/bin:$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
export SAM_OWW_PYTHON="$SAM_LARGE/oww/venv/bin/python"   # "Teach Sam your voice" trains with openWakeWord's venv
export SAM_OWW_DIR="$SAM_LARGE/oww"
export SAM_MODELS="$HOME/research_1/models"   # small fine-tuned models, kept off /tmp so a wipe never loses them
export SAM_EOU_MODEL_DIR="$SAM_MODELS/eou_onnx"   # fine-tuned MuRIL end-of-turn model; missing → the word rule alone
# two fine-tuned MuRIL open-request classifiers; both must be sure before Sam asks back. Missing → Evon decides
export SAM_OPEN_MODEL_DIR="$SAM_MODELS/open_onnx,$SAM_MODELS/open_onnx3"
export SAM_LLM_THINKING_BUDGET=256   # Evon thinks before answering: 84% vs 75% of turns right, ~1.3 s more
export SAM_LAYA_URL="http://localhost:8002"   # Laya tool hints (infra/hpc/laya/serve.py, tmux sam-laya); down → no hint
