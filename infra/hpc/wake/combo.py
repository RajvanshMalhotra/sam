"""Two wake models together: the first must reach t1 and the second t2 within the same half second. The old model
keeps "Hey Sam" in road noise (74% at 10 dB) but wakes on 21% of near misses; the cleaned India model rejects
near misses (3-4%) but loses "Hey Sam" in noise (46%). Same clips, noise and audio as compare.py.
    venv/bin/python combo.py <test dir> <first.onnx> <second.onnx>"""
import itertools
import random
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from openwakeword.model import Model
from scipy.io import wavfile
from scipy.signal import resample_poly

TEST, FIRST, SECOND = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
T1S, T2S = [0.4, 0.5, 0.6], [0.02, 0.05, 0.1, 0.2, 0.3]
WINDOW, REST = 6, 25                     # 6 chunks = 0.48 s; rest 2 s after a wake
rng = random.Random(5)
road = [wavfile.read(p)[1].astype(np.float32) for p in sorted(Path("background/road").glob("*.wav"))]
road = [r for r in road if len(r) >= 16000 * 6]


def placed(v, snr_db):
    total = 32000 + len(v) + 16000
    if snr_db is None:
        bed = np.random.default_rng(1).normal(0, 30, total).astype(np.float32)
    else:
        n = rng.choice(road)
        st = rng.randrange(0, len(n) - total)
        bed = n[st:st + total].copy()
        bed *= np.sqrt((v ** 2).mean() / max((bed ** 2).mean(), 1e-6) / 10 ** (snr_db / 10))
    bed[32000:32000 + len(v)] += v
    bed = bed[: len(bed) // 1280 * 1280]
    return np.clip(bed, -32768, 32767).astype(np.int16)


def series(model, clip):
    model.reset()
    return np.array([next(iter(model.predict(clip[i:i + 1280]).values())) for i in range(0, len(clip), 1280)])


def joint_fires(a, b, t1, t2):
    """Wakes where a >= t1 and b reached t2 somewhere in the last WINDOW chunks."""
    n, rest = 0, 0
    for i in range(len(a)):
        if rest:
            rest -= 1
        elif a[i] >= t1 and b[max(0, i - WINDOW + 1):i + 1].max() >= t2:
            n, rest = n + 1, REST
    return n


m1 = Model(wakeword_models=[FIRST], inference_framework="onnx")
m2 = Model(wakeword_models=[SECOND], inference_framework="onnx")
rows = {}
for f in sorted(TEST.glob("*.pcm")):
    kind, voice = f.stem.split("__")
    v = resample_poly(np.frombuffer(f.read_bytes(), np.int16).astype(np.float32), 2, 3)
    for cond, snr in (("clean", None), ("10 dB", 10.0), ("5 dB", 5.0)):
        clip = placed(v, snr)
        rows.setdefault((kind[:3], cond), []).append((series(m1, clip), series(m2, clip)))

val = np.load("validation_set_features.npy").astype(np.float32)
hours = len(val) * 0.08 / 3600
scores = []
for path in (FIRST, SECOND):
    s = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    name, frames = s.get_inputs()[0].name, s.get_inputs()[0].shape[1]
    scores.append(np.array([s.run(None, {name: val[None, i:i + frames]})[0].item() for i in range(len(val) - frames + 1)]))
va, vb = scores

print(f"first = {Path(FIRST).name}, second = {Path(SECOND).name}; both within {WINDOW * 80} ms\n")
print("| first ≥ | second ≥ | Hey Sam clean | road 10 dB | road 5 dB | near misses (clean / 10 dB) | false wakes / h |")
print("|---|---|---|---|---|---|---|")
for t1, t2 in itertools.product(T1S, T2S):
    hit = {k: np.mean([joint_fires(a, b, t1, t2) > 0 for a, b in v]) for k, v in rows.items()}
    print(f"| {t1} | {t2} | {hit['pos', 'clean']:.0%} | {hit['pos', '10 dB']:.0%} | {hit['pos', '5 dB']:.0%} | "
          f"{hit['neg', 'clean']:.0%} / {hit['neg', '10 dB']:.0%} | {joint_fires(va, vb, t1, t2) / hours:.2f} |")
