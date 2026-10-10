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
