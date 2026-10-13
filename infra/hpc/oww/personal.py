"""A personal "Hey Sam" check, trained on one person's voice, on top of the shared model.

The shared model was trained on synthetic, mostly American voices and misses about half of the "Hey Sam"s from
Indian voices (21/44, 2026-10-14). This learns a logistic regression on the same 16 x 96 embedding window the
shared model scores, from:
  positives: the user's own "Hey Sam" clips (enroll/pos_*.wav), with road noise and gain changes
  negatives: the user's ordinary talk (enroll/neg_*.wav), Sam's own voice and near misses (if given), and
             openWakeWord's 10.7 h of general audio (validation_set_features.npy)
The page then wakes if the shared model fires (anyone) or this one is confident (the user). Run from
$SAM_LARGE/oww with the oww venv:

    venv/bin/python personal.py <enroll dir> <out.json> [--extra-neg DIR ...] [--test DIR]

--test DIR scores held-out clips named wake_* / neg_* (16 kHz WAV, or 24 kHz .pcm) and prints recall and false fires.
The threshold is set for at most MAX_FA_PER_H false wakes per hour on general audio the model never saw.
"""
import argparse
import json
import random
import wave
from pathlib import Path

import numpy as np
from openwakeword.model import Model
from scipy.io import wavfile
from scipy.signal import resample_poly
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

CHUNK, WINDOW = 1280, 16
MAX_FA_PER_H = 0.5
FRAMES_PER_H = 3600 / 0.08
REFRACTORY = 25
rng = random.Random(7)
nprng = np.random.default_rng(7)
model = Model(wakeword_models=["hey_sam_model/hey_sam.onnx"], inference_framework="onnx")
NAME = next(iter(model.models))
road = [r.astype(np.float32) for r in (wavfile.read(p)[1] for p in sorted(Path("background/road").glob("*.wav")))
        if r.ndim == 1 and len(r) > 16000 * 6]


def load(p: Path) -> np.ndarray:
    if p.suffix == ".pcm":     # Timbre's 24 kHz output
        return resample_poly(np.frombuffer(p.read_bytes(), np.int16).astype(np.float32), 2, 3)
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
        return resample_poly(x, 16000, w.getframerate()) if w.getframerate() != 16000 else x


def noisy(x: np.ndarray, snr_db: float | None, gain: float = 1.0) -> np.ndarray:
    x = x * gain
    if snr_db is None:
        bed = nprng.normal(0, 20, len(x)).astype(np.float32)
    else:
        n = rng.choice(road)
        if len(n) <= len(x):                       # a long recording: loop the noise
            n = np.resize(n, len(x) + 1)
        st = rng.randrange(0, len(n) - len(x))
        bed = n[st:st + len(x)] * np.sqrt((x ** 2).mean() / max((n[st:st + len(x)] ** 2).mean(), 1e-6) / 10 ** (snr_db / 10))
    return np.clip(x + bed, -32768, 32767)


def stream(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(base scores, 16x96 windows) per 80 ms chunk, after 2 s of warm-up like a running page."""
    model.reset()
    x = np.concatenate([nprng.normal(0, 20, 32000).astype(np.float32), x, nprng.normal(0, 20, 12800).astype(np.float32)])
    x = np.clip(x, -32768, 32767).astype(np.int16)
    x = x[: len(x) // CHUNK * CHUNK]
    scores, feats = [], []
    for i in range(0, len(x), CHUNK):
        scores.append(model.predict(x[i:i + CHUNK])[NAME])
        feats.append(model.preprocessor.get_features(WINDOW)[0])
    return np.array(scores[25:]), np.array(feats[25:])


def positive_windows(x: np.ndarray) -> list[np.ndarray]:
    """Windows ending at the end of the phrase and just after, where the shared model would fire."""
    scores, feats = stream(x)
    energy = np.array([np.abs(x[i * CHUNK:(i + 1) * CHUNK]).mean() if i * CHUNK < len(x) else 0 for i in range(len(scores))])
    loud = np.where(energy > max(energy.max() * 0.15, 200))[0]
    end = int(loud[-1]) if len(loud) else int(scores.argmax())
    return [feats[i] for i in range(end, min(end + 4, len(feats)))]


def clip_windows(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return stream(x)


def general_windows(frames: np.ndarray, n: int) -> np.ndarray:
    starts = nprng.integers(0, len(frames) - WINDOW, n)
    return np.stack([frames[s:s + WINDOW] for s in starts])


def events(prob: np.ndarray, threshold: float) -> int:
    n = rest = 0
    for p in prob:
        if rest:
            rest -= 1
        elif p >= threshold:
            n, rest = n + 1, REFRACTORY
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("enroll"), ap.add_argument("out")
    ap.add_argument("--extra-neg", nargs="*", default=[])
    ap.add_argument("--test")
    args = ap.parse_args()
    enroll = Path(args.enroll)
    pos_clips = [load(p) for p in sorted(enroll.glob("pos_*"))]
    neg_clips = [load(p) for p in sorted(enroll.glob("neg_*"))]
    for d in args.extra_neg:                   # e.g. Sam's own cached voice; a sample keeps training quick
        files = sorted(p for p in Path(d).iterdir() if p.suffix in (".wav", ".pcm"))
        neg_clips += [load(p) for p in rng.sample(files, min(200, len(files)))]
    assert len(pos_clips) >= 5, "need at least 5 'Hey Sam' recordings"

    pos = []
    for x in pos_clips:
        for snr, gain in [(None, 1.0), (None, 0.5), (None, 2.0), (15, 1.0), (10, 1.0), (5, 1.0), (10, 0.5)]:
            pos += positive_windows(noisy(x, snr, gain))
    neg = []
    for x in neg_clips:
        for snr in (None, 10):
            neg += list(clip_windows(noisy(x, snr))[1])
    general = np.load("validation_set_features.npy", mmap_mode="r")
    half = len(general) // 2                        # second half is only for counting false wakes
    neg_general = general_windows(np.asarray(general[:half]), 30000)
    X = np.concatenate([np.stack(pos), np.stack(neg), neg_general]).reshape(-1, WINDOW * 96)
    y = np.array([1] * len(pos) + [0] * (len(neg) + len(neg_general)))
    scaler = StandardScaler().fit(X)
    clf = LogisticRegression(C=0.01, max_iter=3000, class_weight="balanced").fit(scaler.transform(X), y)
    print(f"trained on {len(pos)} positive windows ({len(pos_clips)} clips), {len(neg)} from talk, {len(neg_general)} general")

    def prob(windows: np.ndarray) -> np.ndarray:
        return clf.predict_proba(scaler.transform(windows.reshape(len(windows), -1)))[:, 1]

    held = np.asarray(general[half:])
    held_windows = np.lib.stride_tricks.sliding_window_view(held, (WINDOW, 96))[:, 0]
    held_prob = np.concatenate([prob(held_windows[i:i + 20000]) for i in range(0, len(held_windows), 20000)])
    hours = len(held_prob) / FRAMES_PER_H
    threshold = 0.99
    for t in np.arange(0.5, 0.995, 0.01):
        if events(held_prob, t) / hours <= MAX_FA_PER_H:
            threshold = float(t)
            break
    fa = events(held_prob, threshold) / hours
    print(f"threshold {threshold:.2f}: {fa:.2f} false wakes/h on {hours:.1f} h of unseen general audio")

    result = {"version": 1, "threshold": round(threshold, 3), "mean": scaler.mean_.round(6).tolist(),
              "scale": scaler.scale_.round(6).tolist(), "coef": clf.coef_[0].round(6).tolist(),
              "bias": round(float(clf.intercept_[0]), 6),
              "stats": {"clips": len(pos_clips), "false_wakes_per_hour": round(fa, 2)}}

    if args.test:
        rows = {"wake": [], "neg": []}
        for p in sorted(Path(args.test).iterdir()):
            kind = p.name.split("_")[0]
            if kind not in rows or p.suffix not in (".wav", ".pcm"):
                continue
            for snr in (None, 10):
                scores, feats = clip_windows(noisy(load(p), snr))
                personal = events(prob(feats), threshold) > 0
                shared = events(scores, 0.5) > 0
                rows[kind].append((p.name, snr, shared, personal))
        def group(name):                       # wake_u* / neg_u*: the enrolled user; neg_sam*: Sam's own voice
            return "user" if name.split("_")[1].startswith("u") else "sam" if "_sam" in name else "others"
        for kind, r in rows.items():
            for g in ("user", "others", "sam"):
                part = [x for x in r if group(x[0]) == g]
                if part:
                    shared = sum(s for *_, s, _ in part)
                    either = sum(s or q for *_, s, q in part)
                    print(f"{kind} {g}: shared model {shared}/{len(part)}, shared or personal {either}/{len(part)}")
            for name, snr, s, q in r:
                if (kind == "wake") != (s or q):
                    print(f"   {'MISS' if kind == 'wake' else 'FALSE'} {name} noise={snr} shared={s} personal={q}")
        result["stats"]["test"] = {k: [len(v), sum(s or q for *_, s, q in v)] for k, v in rows.items()}
    Path(args.out).write_text(json.dumps(result))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
