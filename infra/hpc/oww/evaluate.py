"""Pick the phone's wake threshold and patience from held-out data.

- recall in a car: held-out synthetic "hey sam" clips mixed into road/vehicle noise at 0-15 dB SNR,
  streamed 80 ms at a time exactly as the phone does
- near-miss rate: the same for held-out "hey shyam", "samay", "hey same", ... clips
- false wakes per hour: 10.7 h of general speech, music and noise (openWakeWord validation set)

Fires when `patience` consecutive scores reach the threshold, then rests 25 chunks (2 s),
matching WakeDetector on the phone. Run from $SAM_LARGE/oww with the oww venv:
    venv/bin/python evaluate.py [n_clips] [model.onnx]
Prints a markdown table for docs/benchmarks.md.
"""
import random
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from openwakeword.model import Model
from scipy.io import wavfile

CLIPS = Path("hey_sam_model/hey_sam")
REFRACTORY = 25
THRESHOLDS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
PATIENCES = [1, 2, 3]
N = int(sys.argv[1]) if len(sys.argv) > 1 else 600
MODEL = sys.argv[2] if len(sys.argv) > 2 else "hey_sam_model/hey_sam.onnx"

rng = random.Random(11)
road = [wavfile.read(p)[1].astype(np.float32) for p in sorted(Path("background/road").glob("*.wav"))]
road = [r for r in road if len(r) >= 16000 * 4]


def in_car(voice: np.ndarray) -> tuple[np.ndarray, float]:
    """1.5 s of road noise, the phrase at a random 0-15 dB SNR, 1 s more noise."""
    noise = rng.choice(road)
    start = rng.randrange(0, len(noise) - 16000 * 4 + 1)
    total = 24000 + len(voice) + 16000
    bed = np.resize(noise[start:], total)
    v = voice.astype(np.float32)
    snr_db = rng.uniform(0, 15)
    gain = np.sqrt((v ** 2).mean() / max((bed ** 2).mean(), 1e-6) / 10 ** (snr_db / 10))
    mix = bed * gain
    mix[24000:24000 + len(v)] += v
    mix = mix[: len(mix) // 1280 * 1280]
    return np.clip(mix, -32768, 32767).astype(np.int16), snr_db


def stream(model: Model, clip: np.ndarray) -> np.ndarray:
    model.reset()
    # 2 s of the clip's own noise first so the buffers are warm, as on a running phone
    warm = np.resize(clip[:24000], 32000)
    for i in range(0, len(warm), 1280):
        model.predict(warm[i:i + 1280])
    return np.array([next(iter(model.predict(clip[i:i + 1280]).values())) for i in range(0, len(clip), 1280)])


def events(scores: np.ndarray, threshold: float, patience: int) -> int:
    n, run, rest = 0, 0, 0
    for s in scores:
        if rest:
            rest -= 1
            continue
        run = run + 1 if s >= threshold else 0
        if run >= patience:
            n, run, rest = n + 1, 0, REFRACTORY
    return n


def clip_scores(folder: str) -> tuple[list[np.ndarray], list[float]]:
    model = Model(wakeword_models=[MODEL], inference_framework="onnx")
    files = sorted((CLIPS / folder).glob("*.wav"))
    scores, snrs = [], []
    for f in rng.sample(files, min(N, len(files))):
        clip, snr = in_car(wavfile.read(f)[1])
        scores.append(stream(model, clip))
        snrs.append(snr)
    return scores, snrs


def stream_fp_scores() -> tuple[np.ndarray, float]:
    session = ort.InferenceSession(MODEL, providers=["CPUExecutionProvider"])
    name, frames = session.get_inputs()[0].name, session.get_inputs()[0].shape[1]
    val = np.load("validation_set_features.npy").astype(np.float32)
    # the exported model takes a batch of exactly one window
    scores = np.array([session.run(None, {name: val[None, i:i + frames]})[0].item()
                       for i in range(len(val) - frames + 1)])
    return scores, len(val) * 0.08 / 3600


cache = Path(f"hey_sam_model/eval_{Path(MODEL).stem}_{N}.npz")  # delete if the model file changes
if cache.exists():
    c = np.load(cache, allow_pickle=True)
    pos, neg, val_scores, hours = list(c["pos"]), list(c["neg"]), c["val"], float(c["hours"])
    pos_snr = list(c["pos_snr"])
else:
    pos, pos_snr = clip_scores("positive_test")
    neg, _ = clip_scores("negative_test")
    val_scores, hours = stream_fp_scores()
    np.savez(cache, pos=np.array(pos, dtype=object), neg=np.array(neg, dtype=object), val=val_scores,
             hours=hours, pos_snr=np.array(pos_snr))

print(f"{MODEL}: {len(pos)} 'hey sam' clips and {len(neg)} near-miss clips in road noise (0-15 dB SNR); "
      f"{hours:.1f} h of general audio\n")
print("| threshold | patience | recall in car noise | near-miss fires | false wakes / hour |")
print("|---|---|---|---|---|")
for p in PATIENCES:
    for t in THRESHOLDS:
        recall = np.mean([events(s, t, p) > 0 for s in pos])
        near = np.mean([events(s, t, p) > 0 for s in neg])
        fph = events(val_scores, t, p) / hours
        print(f"| {t} | {p} | {recall:.1%} | {near:.1%} | {fph:.2f} |")

print("\nRecall by noise level (patience 1):\n")
print("| threshold | 0-5 dB (very loud) | 5-10 dB | 10-15 dB (normal cabin) |")
print("|---|---|---|---|")
snr = np.array(pos_snr)
for t in THRESHOLDS:
    hit = np.array([events(s, t, 1) > 0 for s in pos])
    cols = [f"{hit[(snr >= lo) & (snr < lo + 5)].mean():.1%}" for lo in (0, 5, 10)]
    print(f"| {t} | " + " | ".join(cols) + " |")
