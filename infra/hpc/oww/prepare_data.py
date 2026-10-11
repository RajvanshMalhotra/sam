"""Background audio and room impulse responses for "Hey Sam" training, as 16 kHz mono wavs.

AudioSet clips tagged with road/vehicle sounds go to their own folder so training can
oversample the noise Sam actually lives in. Run from $SAM_LARGE/oww with the oww venv.
"""
import io
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
from huggingface_hub import hf_hub_download, snapshot_download
from scipy.io import wavfile
from scipy.signal import resample_poly

ROAD = ("vehicle", "car", "engine", "traffic", "road", "bus", "truck", "motorcycle", "idling",
        "accelerat", "horn", "tire", "wind noise", "siren", "auto")
PARTS = [f"data/bal_train/{i:02d}.parquet" for i in range(3)]
ROAD_ONLY_PARTS = [f"data/bal_train/{i:02d}.parquet" for i in range(3, 9)]  # top up road noise


def to_16k(audio: np.ndarray, sr: int) -> np.ndarray:
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        g = np.gcd(sr, 16000)
        audio = resample_poly(audio, 16000 // g, sr // g)
    return (np.clip(audio, -1, 1) * 32767).astype(np.int16)


def rirs(out: Path) -> None:
    if out.exists() and any(out.iterdir()):
        return
    out.mkdir(parents=True, exist_ok=True)
    src = snapshot_download("davidscripka/MIT_environmental_impulse_responses", repo_type="dataset",
                            allow_patterns=["16khz/*.wav"])
    for f in Path(src, "16khz").glob("*.wav"):
        audio, sr = sf.read(f, dtype="float32")
        wavfile.write(out / f.name, 16000, to_16k(audio, sr))
    print("rirs:", len(list(out.iterdir())))


def audioset(road: Path, general: Path, parts: list[str], road_only: bool = False) -> None:
    road.mkdir(parents=True, exist_ok=True)
    general.mkdir(parents=True, exist_ok=True)
    for part in parts:
        done = general / f".{Path(part).stem}.done"
        if done.exists():
            continue
        path = hf_hub_download("agkphysics/AudioSet", part, repo_type="dataset")
        table = pq.read_table(path, columns=["video_id", "audio", "human_labels"])
        n_road = 0
        for vid, audio, labels in zip(*(table.column(c).to_pylist() for c in ("video_id", "audio", "human_labels"))):
            try:
                samples, sr = sf.read(io.BytesIO(audio["bytes"]), dtype="float32")
            except Exception as e:  # a few clips are corrupt upstream
                print("skip", vid, e, file=sys.stderr)
                continue
            is_road = any(k in label.lower() for label in labels for k in ROAD)
            n_road += is_road
            if road_only and not is_road:
                continue
            wavfile.write((road if is_road else general) / f"{vid}.wav", 16000, to_16k(samples, sr))
        Path(path).resolve().unlink()  # the HF cache blob; keep the shared disk lean
        Path(path).unlink()
        done.touch()
        print(part, "rows:", table.num_rows, "road:", n_road)


if __name__ == "__main__":
    rirs(Path("mit_rirs"))
    audioset(Path("background/road"), Path("background/general"), PARTS)
    audioset(Path("background/road"), Path("background/general"), ROAD_ONLY_PARTS, road_only=True)
