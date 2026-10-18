"""Two wake models, side by side, on what matters in an Indian car:
- Indian voices (Gnani Timbre, gen_indian_test.py; neither model trained on them) saying "Hey Sam" - clean, and in
  road noise at 10 and 5 dB - and their near misses ("Hey Shyam", "Sameer", ...);
- false wakes per hour on openWakeWord's 10.7 h of general speech, music and noise.
Streamed 80 ms at a time as the phone does; fires on one score at or over the threshold, then rests 2 s.
Run from /tmp/research_1/oww with its venv:
    venv/bin/python compare.py <test dir> <model.onnx> [model.onnx ...]"""
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import onnxruntime as ort
from openwakeword.model import Model
from scipy.io import wavfile
from scipy.signal import resample_poly

TEST, MODELS = Path(sys.argv[1]), sys.argv[2:]
THRESHOLDS = [0.2, 0.3, 0.4, 0.5, 0.6, 0.7]
REST = 25
rng = random.Random(5)
road = [wavfile.read(p)[1].astype(np.float32) for p in sorted(Path("background/road").glob("*.wav"))]
road = [r for r in road if len(r) >= 16000 * 6]


def placed(v: np.ndarray, snr_db: float | None) -> np.ndarray:
    total = 32000 + len(v) + 16000
    if snr_db is None:
        bed = np.random.default_rng(1).normal(0, 30, total).astype(np.float32)   # a quiet cabin
    else:
        n = rng.choice(road)
        st = rng.randrange(0, len(n) - total)
        bed = n[st:st + total].copy()
        bed *= np.sqrt((v ** 2).mean() / max((bed ** 2).mean(), 1e-6) / 10 ** (snr_db / 10))
    bed[32000:32000 + len(v)] += v
    bed = bed[: len(bed) // 1280 * 1280]
    return np.clip(bed, -32768, 32767).astype(np.int16)


def peak(model: Model, clip: np.ndarray) -> float:
    model.reset()
    return max(next(iter(model.predict(clip[i:i + 1280]).values())) for i in range(0, len(clip), 1280))


def fires(scores: np.ndarray, t: float) -> int:
    n, rest = 0, 0
    for s in scores:
        if rest:
            rest -= 1
        elif s >= t:
            n, rest = n + 1, REST
    return n


clips = []
for f in sorted(TEST.glob("*.pcm")):
    kind, voice = f.stem.split("__")
    v = resample_poly(np.frombuffer(f.read_bytes(), np.int16).astype(np.float32), 2, 3)   # Timbre 24 kHz -> 16
    clips.append((kind, voice, [placed(v, s) for s in (None, 10.0, 5.0)]))
val = np.load("validation_set_features.npy").astype(np.float32)
hours = len(val) * 0.08 / 3600
print(f"{sum(k.startswith('pos') for k, _, _ in clips)} 'Hey Sam' and {sum(k.startswith('neg') for k, _, _ in clips)} "
      f"near-miss clips from {len({v for _, v, _ in clips})} Indian voices; {hours:.1f} h of general audio\n")

for path in MODELS:
    model = Model(wakeword_models=[path], inference_framework="onnx")
    peaks = defaultdict(list)                     # (pos|neg, condition) -> peak scores
    for kind, _, versions in clips:
        for cond, clip in zip(("clean", "10 dB", "5 dB"), versions):
            peaks[kind[:3], cond].append(peak(model, clip))
    session = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    name, frames = session.get_inputs()[0].name, session.get_inputs()[0].shape[1]
    windows = np.stack([val[i:i + frames] for i in range(0, len(val) - frames + 1)])
    val_scores = np.concatenate([session.run(None, {name: windows[i:i + 1]})[0].ravel()
                                 for i in range(len(windows))])
    print(f"### {Path(path).name}\n")
    print("| threshold | Hey Sam clean | in road 10 dB | in road 5 dB | near misses woke (clean / 10 dB) | false wakes / h |")
    print("|---|---|---|---|---|---|")
    for t in THRESHOLDS:
        cells = [f"{np.mean(np.array(peaks['pos', c]) >= t):.0%}" for c in ("clean", "10 dB", "5 dB")]
        near = [f"{np.mean(np.array(peaks['neg', c]) >= t):.0%}" for c in ("clean", "10 dB")]
        print(f"| {t} | {' | '.join(cells)} | {' / '.join(near)} | {fires(val_scores, t) / hours:.2f} |")
    by_voice = defaultdict(list)
    for (kind, voice, _), p in zip([c for c in clips if c[0].startswith("pos")], peaks["pos", "clean"]):
        by_voice[voice].append(p)
    print("\nclean 'Hey Sam' peak by voice: " + ", ".join(f"{v} {max(p):.2f}" for v, p in sorted(by_voice.items())))
    print()
