# Benchmarks

## 2026-10-10 — Evon v3.3 on the HPC H100 (vLLM, outside SLURM)

Setup: `gnani/gnani-evon-v3.3-30B-A3B`, vLLM, `--gpu-memory-utilization 0.72 --max-model-len 8192 --max-num-seqs 64`,
tool parser `qwen3_coder`, reasoning parser `nemotron_v3`. 10 Hinglish driving prompts with Sam's 5 tools, after a warm-up.

| Mode | First output (median) | First output (max) | Total (median) |
|---|---|---|---|
| Reasoning off (`enable_thinking: false`) | **259 ms** | 344 ms | 259 ms |
| Reasoning on | 986 ms | 3 629 ms | 1 099 ms |

Reasoning off meets the plan's < ~400 ms LLM budget inside the ~1 s end-to-end target. Chat turns use reasoning off.

Tool selection spot check (Simple mode persona):
- "Agla petrol pump kitni door hai?" → `find_places_ahead {category: fuel}`
- "Hubli chalo" → `start_navigation {destination: Hubli}`
- "Date mode on karo" → `set_mode {mode: date}`
- "Tum kaun ho?" → answered in English and repeated itself → persona tuning item (reply in the user's language, one sentence).

## 2026-10-11 — "Hey Sam" wake word (openWakeWord, custom-trained on the HPC)

**How it was made:** `infra/hpc/install-oww.sh` → `infra/hpc/oww/prepare_data.py` →
`infra/hpc/oww/train.sh generate|augment|train` → `infra/hpc/oww/evaluate.py`.
- **Voices:** 40,000 synthetic "hey sam" clips (Piper LibriTTS-R, ~900 speakers) plus 40,000
  near misses: auto-generated sound-alikes, plus the spec's list ("hey shyam", "hey ram", "samay",
  "samajh", "saamne", "sameer", "hey same", …).
- **Noise and echo:** 531 AudioSet road/vehicle clips (oversampled 3×), 1,323 general AudioSet
  clips, and 270 MIT room impulse responses.
- **Negatives:** 2,000 hours of ACAV100M speech, music and noise features.

**How it was tested:**
- **Recall:** 600 held-out "hey sam" clips mixed into road noise at 0–15 dB SNR and streamed
  80 ms at a time, as on the phone.
- **Near misses:** 600 held-out near-miss clips, tested the same way.
- **False wakes:** 10.7 h of general audio (openWakeWord validation set).

| Model | Threshold / patience | Recall in car noise | 0–5 dB | 5–10 dB | 10–15 dB | Near-miss fires | False wakes / h |
|---|---|---|---|---|---|---|---|
| v1 (32 units, 50k steps) | 0.5 / 1 | 66.7% | 42.8% | 70.7% | 84.1% | 1.7% | 0.00 |
| **v2 (64 units, 80k steps), shipped** | **0.5 / 1** | **73.0%** | **51.9%** | **80.5%** | **84.6%** | **1.2%** | **0.00** |
| v2 | 0.3 / 1 | 76.2% | 56.1% | 82.4% | 88.0% | 1.2% | 0.47 |
| v2 | 0.5 / 2 | 64.7% | — | — | — | 0.8% | 0.00 |

**Settings:** threshold 0.5 with patience 1. Requiring 2–3 consecutive hits only cost recall,
because v2 already gives no false wakes on the validation set. Spec target: ≤ 1 false wake / h.

**Phone port:** `OwwGoldenTest` runs the shipped ONNX models through the Kotlin pipeline. Its
scores match the Python openWakeWord on a road-noise clip to within 0.002 per 80 ms chunk.

**Limits:**
- All positives are synthetic, mostly American-accented voices. Recall on real Indian voices in a
  real car is unmeasured.
- Next step: record 30–50 real "Hey Sam"s on the phone, in the car, to measure and fine-tune.

**License:**
- The melspectrogram and embedding models come from Google's speech_embedding (Apache-2.0).
- The hey_sam classifier is trained on research datasets (ACAV100M, AudioSet). That is fine for
  the challenge; retrain on licensed audio before any commercial release.
