"""An Indian-voice wake test set from Gnani Timbre: voices neither wake model was trained on. Run from server/:
    uv run python ../infra/hpc/wake/gen_indian_test.py /var/tmp/research_1/wake_test_indian"""
import asyncio
import sys
from pathlib import Path

import httpx
from sam.adapters.gnani import GnaniMeter, TimbreTts
from sam.config import Settings

VOICES = ["Falak", "Omkar", "Noopur", "Girish", "Vedika", "Roopesh", "Devika", "Shlok",
          "Vikrant", "Yashvi", "Trupti", "Trisha", "Jalaj", "Hemraj", "Brinda", "Poorvi"]
PHRASES = {"pos_en": "Hey Sam", "pos_excl": "Hey Sam!", "pos_hi": "हे सैम", "pos_cmd": "Hey Sam, chai kahan milegi?",
           "pos_sun": "Hey Sam, sun na", "neg_shyam": "Hey Shyam", "neg_sameer": "Sameer", "neg_ram": "Hey Ram",
           "neg_samay": "Samay kya hua hai?", "neg_saamne": "Saamne dekho", "neg_suno": "Hey suno", "neg_same": "Hey same"}
OUT = Path(sys.argv[1])


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    s = Settings()
    sem = asyncio.Semaphore(1)        # 4 at once got 429 Too Many Requests
    async with httpx.AsyncClient() as http:
        tts = TimbreTts(http, s.gnani_api_key, GnaniMeter(Path(s.gnani_usage_log), s.gnani_daily_call_limit),
                        Path(s.tts_cache_dir), voice="Falak", language="hi-en")

        async def one(v, k, text):
            out = OUT / f"{k}__{v}.pcm"
            if out.exists():
                return
            async with sem:
                for wait in (1, 5, 15, 45):
                    try:
                        out.write_bytes(b"".join([c async for c in tts.synthesize(text, voice=v)]))
                        break
                    except Exception as e:
                        print("retry", v, k, e.__class__.__name__, str(e)[:60], flush=True)
                        await asyncio.sleep(wait)
                await asyncio.sleep(0.5)
        await asyncio.gather(*(one(v, k, t) for v in VOICES for k, t in PHRASES.items()))
    print(len(list(OUT.glob("*.pcm"))), "clips, sample rate", tts.sample_rate)
asyncio.run(main())
