"""Score a wake model on the user's own recordings (server/var/wake/<user>): their real "Hey Sam"s, clean and in
road noise, their near misses ("hey shyam"...) and ordinary talk. The synthetic test set is mostly American voices;
this is the test that matches the car.
    python real_voice.py <model.onnx> [user] [threshold]
Run with openWakeWord installed (the oww venv); a LiveKit-trained model loads the same way."""
import random
import sys
from pathlib import Path

import numpy as np
from openwakeword.model import Model
from scipy.io import wavfile

MODEL, USER = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "rajvansh"
THRESHOLD = float(sys.argv[3]) if len(sys.argv) > 3 else 0.5
WAKE = Path.home() / "research_1/sam-co-passenger/server/var/wake" / USER
ROAD = Path("/tmp/research_1/oww/background/road")
rng = random.Random(7)
road = [wavfile.read(p)[1].astype(np.float32) for p in sorted(ROAD.glob("*.wav"))][:200]
road = [r for r in road if len(r) >= 16000 * 4]


def load(p: Path) -> np.ndarray:
    rate, x = wavfile.read(p)
    assert rate == 16000, (p, rate)
    return x.astype(np.float32) if x.ndim == 1 else x[:, 0].astype(np.float32)


def mix(voice: np.ndarray, snr_db: float | None) -> np.ndarray:
    total = 24000 + len(voice) + 16000
    if snr_db is None:
        bed = np.zeros(total, np.float32)
    else:
        noise = rng.choice(road)
        start = rng.randrange(0, len(noise) - 16000 * 4 + 1)
        bed = np.resize(noise[start:], total)
        bed *= np.sqrt((voice ** 2).mean() / max((bed ** 2).mean(), 1e-6) / 10 ** (snr_db / 10))
    bed[24000:24000 + len(voice)] += voice
    bed = bed[: len(bed) // 1280 * 1280]
    return np.clip(bed, -32768, 32767).astype(np.int16)


def best(model: Model, clip: np.ndarray) -> float:
    model.reset()
    warm = np.resize(clip[:24000], 32000)
    for i in range(0, len(warm), 1280):
        model.predict(warm[i:i + 1280])
    return max(next(iter(model.predict(clip[i:i + 1280]).values())) for i in range(0, len(clip), 1280))


model = Model(wakeword_models=[MODEL], inference_framework="onnx")
pos = [load(p) for p in sorted(WAKE.glob("pos_*.wav"))]
near = [load(p) for p in sorted(WAKE.glob("neg_near_*.wav"))]
talk = [load(p) for p in sorted(WAKE.glob("neg_[0-9]*.wav"))]
print(f"{Path(MODEL).name} on {USER}'s voice (threshold {THRESHOLD}):")
for label, snr in (("clean", None), ("road 15 dB", 15.0), ("road 10 dB", 10.0), ("road 5 dB", 5.0)):
    scores = [best(model, mix(v, snr)) for v in pos for _ in range(1 if snr is None else 3)]
    print(f"  Hey Sam, {label:10s}: {sum(s >= THRESHOLD for s in scores)}/{len(scores)} woke; "
          f"scores {np.round(sorted(scores), 2).tolist()[:12]}")
near_scores = [best(model, mix(v, None)) for v in near]
print(f"  near misses woke: {sum(s >= THRESHOLD for s in near_scores)}/{len(near)}; scores {np.round(near_scores, 2).tolist()}")
for t in talk:   # ordinary talk, in 3 s windows
    clip = t.astype(np.int16)
    windows = [clip[i:i + 48000] for i in range(0, max(1, len(clip) - 48000), 24000)]
    s = [best(model, mix(w.astype(np.float32), None)) for w in windows]
    print(f"  ordinary talk ({len(clip) / 16000:.0f} s): {sum(x >= THRESHOLD for x in s)} wakes in {len(s)} windows")
