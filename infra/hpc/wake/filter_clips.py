"""Keep only generated clips that say what their folder says. VoxCPM voice design often did not say "Hey Sam":
Prisma heard 5 of 20 training clips as "Hey Sam" ("hey song", "ma'am", "exam", "summer", silence), and a model
trained on 25k of them got worse (2026-10-19). Whisper checks the raw clips; a rejected clip and its augmented
copies (_r0, _r1...) are removed, so augmentation and training can be run again on clean data.
    .venv/bin/python filter_clips.py <output/model_name>            transcribe, write transcripts.json, report
    .venv/bin/python filter_clips.py <output/model_name> --apply    delete what transcripts.json rejected"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from transformers import WhisperForConditionalGeneration, WhisperProcessor

OUT, APPLY = Path(sys.argv[1]), "--apply" in sys.argv
FOLDERS = (("positive_train", True), ("positive_test", True), ("negative_train", False), ("negative_test", False))
HEY_SAM = re.compile(r"\b(?:hey|hay|hi|a)?[\s,!.]*(?:sam|saam|sem)\b", re.I)
# Whisper writes an Indian "Sam" as "some" or "sum": after a "hey" it is the wake word, said the way users say it
HEY_SOME = re.compile(r"\b(?:hey|hay|he)[\s,!.]*(?:some|sum|som)\b|\bhe(?:y)?s[ou]m\b", re.I)


def says_hey_sam(text: str) -> bool:
    words = re.findall(r"[a-z']+", text.lower())
    return bool(HEY_SAM.search(text) or HEY_SOME.search(text)) and len(words) <= 4


if APPLY:
    saved = json.loads((OUT / "transcripts.json").read_text())
    for folder, want in FOLDERS:
        d, gone = OUT / folder, 0
        for name, heard in saved[folder].items():
            if says_hey_sam(heard) != want:
                for f in [d / f"{name}.wav", *d.glob(f"{name}_r*.wav")]:   # the clip and its augmented copies
                    if f.exists():
                        f.unlink()
                        gone += 1
        print(f"{folder}: {gone} files removed, {len(list(d.glob('*.wav')))} left")
    sys.exit()

# the model itself, not transformers' pipeline: that loads torchcodec, which needs FFmpeg libraries the HPC lacks
NAME = "openai/whisper-large-v3-turbo"
processor = WhisperProcessor.from_pretrained(NAME)
model = WhisperForConditionalGeneration.from_pretrained(NAME, dtype=torch.float16).to("cuda:0").eval()


def transcribe(files: list[Path]) -> list[str]:
    out = []
    for i in range(0, len(files), 64):
        audio = [sf.read(f, dtype="float32")[0] for f in files[i:i + 64]]
        feats = processor(audio, sampling_rate=16000, return_tensors="pt").input_features.to("cuda:0", torch.float16)
        with torch.no_grad():
            ids = model.generate(feats, language="en", task="transcribe", max_new_tokens=24)
        out += [t.strip() for t in processor.batch_decode(ids, skip_special_tokens=True)]
        if i % 6400 == 0:
            print(f"  {i + len(audio)}/{len(files)}", flush=True)
    return out


saved = {}
for folder, want in FOLDERS:
    raw = sorted(p for p in (OUT / folder).glob("*.wav") if not re.search(r"_r\d+\.wav$", p.name))
    heard = transcribe(raw)
    saved[folder] = {p.stem: h for p, h in zip(raw, heard)}
    bad = [h for h in heard if says_hey_sam(h) != want]
    print(f"{folder}: {len(raw) - len(bad)}/{len(raw)} kept; dropped e.g. {bad[:8]}", flush=True)
    (OUT / "transcripts.json").write_text(json.dumps(saved, ensure_ascii=False))
