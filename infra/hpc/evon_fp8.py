"""Evon in FP8, made once on the CPU: the MoE experts (nearly all of its ~30B parameters) as float8 with one scale
each, everything else (Mamba, attention, the router, embeddings, norms) as it was. vLLM loads it at ~half the GPU
memory, with no full-size peak while loading (its on-the-fly --quantization fp8 first loads all 60 GB in bf16).

    python infra/hpc/evon_fp8.py <evon snapshot dir> <out dir>

Then serve <out dir> with vLLM as before, without --quantization (the checkpoint says it is FP8).
"""
import json
import re
import shutil
import sys
from pathlib import Path

import torch
from safetensors.torch import load_file, save_file

FP8_MAX = torch.finfo(torch.float8_e4m3fn).max          # 448
EXPERT = re.compile(r"\.mixer\.(experts\.\d+|shared_experts)\.(up_proj|down_proj)\.weight$")


def quantize(w: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Per-tensor FP8: the largest weight lands on the format's largest number."""
    w = w.float()
    scale = (w.abs().max() / FP8_MAX).clamp(min=1e-12)
    return (w / scale).clamp(-FP8_MAX, FP8_MAX).to(torch.float8_e4m3fn), scale.reshape(1)


def main(src: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    index = json.loads((src / "model.safetensors.index.json").read_text())
    weight_map: dict[str, str] = {}
    kept_linear: set[str] = set()
    for shard in sorted(set(index["weight_map"].values())):
        tensors = load_file(src / shard)
        result = {}
        for name, t in tensors.items():
            if EXPERT.search(name):
                q, scale = quantize(t)
                result[name] = q
                result[name.removesuffix(".weight") + ".weight_scale"] = scale
            else:
                result[name] = t
                # a linear layer left as it was, which vLLM must be told not to treat as FP8
                if name.endswith("_proj.weight") and t.dim() == 2:
                    kept_linear.add(name.removesuffix(".weight"))
        save_file(result, out / shard, metadata={"format": "pt"})
        weight_map.update({k: shard for k in result})
        print(f"{shard}: {sum(EXPERT.search(k) is not None for k in tensors)} expert weights in FP8", flush=True)

    (out / "model.safetensors.index.json").write_text(json.dumps({"metadata": {}, "weight_map": weight_map}, indent=1))
    config = json.loads((src / "config.json").read_text())
    config["quantization_config"] = {
        "quant_method": "fp8",
        "activation_scheme": "dynamic",
        # both spellings: the checkpoint's ("backbone.") and vLLM's own ("model.")
        "ignored_layers": sorted(kept_linear | {k.replace("backbone.", "model.", 1) for k in kept_linear}),
    }
    (out / "config.json").write_text(json.dumps(config, indent=2))
    for f in src.iterdir():                                 # tokenizer, chat template, code: as they are
        if f.suffix != ".safetensors" and f.name not in ("config.json", "model.safetensors.index.json"):
            if f.is_dir():
                shutil.copytree(f, out / f.name, dirs_exist_ok=True)
            else:
                shutil.copy2(f, out / f.name)
    print("done", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
