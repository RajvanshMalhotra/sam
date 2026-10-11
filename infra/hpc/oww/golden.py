"""Reference scores from the Python openWakeWord for the Kotlin port's golden test.

Builds a clip (2 s of road noise, a held-out synthetic "hey sam", 1 s more noise), scores it
80 ms at a time with openwakeword.Model, and writes the clip and the scores into the
Android test resources. Run from $SAM_LARGE/oww with the oww venv:
    venv/bin/python golden.py <android test resources dir>
"""
import random
import sys
from pathlib import Path

import numpy as np
from openwakeword.model import Model
from scipy.io import wavfile

random.seed(7)
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

road = next(p for p in sorted(Path("background/road").glob("*.wav")) if len(wavfile.read(p)[1]) >= 16000 * 6)
noise = wavfile.read(road)[1][: 16000 * 6].astype(np.int32) * 3 // 10
model = Model(wakeword_models=["hey_sam_model/hey_sam.onnx"], inference_framework="onnx")

# the first held-out clip the model clearly hears, so the test also proves detection end to end
for phrase in sorted(Path("hey_sam_model/hey_sam/positive_test").glob("*.wav")):
    voice = wavfile.read(phrase)[1]
    speech = voice.astype(np.int32) + noise[32000: 32000 + len(voice)] // 2
    clip = np.clip(np.concatenate([noise[:32000], speech, noise[-16000:]]), -32768, 32767)
    clip = clip[: len(clip) // 1280 * 1280].astype(np.int16)
    model.reset()
    scores = [model.predict(clip[i: i + 1280])["hey_sam"] for i in range(0, len(clip), 1280)]
    if max(scores) >= 0.7:
        break

clip.astype("<i2").tofile(out / "golden_clip.pcm")
(out / "golden_scores.txt").write_text("".join(f"{s:.6f}\n" for s in scores))
print(f"{len(scores)} chunks, peak {max(scores):.3f} at chunk {int(np.argmax(scores))}")
