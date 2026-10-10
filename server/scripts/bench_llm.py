"""Evon latency benchmark: time to first token / first tool call, thinking off vs on.

Usage: uv run python scripts/bench_llm.py [--base-url http://localhost:8000/v1]
"""
import argparse
import asyncio
import statistics
import time

from sam.adapters.openai_compat import OpenAICompatLlm
from sam.tools import TOOLS

PROMPTS = [
    "Agla petrol pump kitni door hai?",
    "Hubli chalo",
    "Kitna time aur lagega?",
    "Thodi der mein chai peeni hai, koi achha dhaba?",
    "Trip mode on karo",
    "Aaj mausam kaisa lag raha hai?",
    "Washroom kahan milega?",
    "Coffee shop aage hai kya?",
    "Mujhe neend aa rahi hai",
    "Kya tum Kannada bol sakte ho?",
]
SYSTEM = "You are Sam, a co-passenger in the car. Reply in one short Hinglish sentence. Use tools for road questions."


async def one(llm: OpenAICompatLlm, prompt: str) -> tuple[float, float]:
    t0 = time.perf_counter()
    first = None
    async for event in llm.stream([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], TOOLS):
        if first is None and (event.text or event.tool_calls):
            first = time.perf_counter() - t0
    return (first or 0.0) * 1000, (time.perf_counter() - t0) * 1000


async def main(base_url: str) -> None:
    for thinking in (False, True):
        llm = OpenAICompatLlm(base_url, "not-needed", "model", enable_thinking=thinking, max_tokens=512)
        await one(llm, "warm up")
        results = [await one(llm, p) for p in PROMPTS]
        firsts, totals = zip(*results)
        print(f"thinking={thinking}: first output median {statistics.median(firsts):.0f} ms "
              f"(max {max(firsts):.0f}), total median {statistics.median(totals):.0f} ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000/v1")
    asyncio.run(main(parser.parse_args().base_url))
