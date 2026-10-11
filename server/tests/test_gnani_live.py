"""Spends 2 Gnani calls (1 TTS, 1 STT) per run, 1 if the TTS line is already cached. Run sparingly:
    uv run pytest tests/test_gnani_live.py -m live
"""
from pathlib import Path

import httpx
import pytest

from sam.adapters.gnani import GnaniMeter, PrismaStt, TimbreTts
from sam.config import Settings

pytestmark = pytest.mark.live


async def _aiter(items):
    for item in items:
        yield item


async def test_timbre_speech_round_trips_through_prisma():
    s = Settings()
    assert s.gnani_api_key, "set SAM_GNANI_API_KEY in server/.env"
    meter = GnaniMeter(Path(s.gnani_usage_log), s.gnani_daily_call_limit)
    async with httpx.AsyncClient() as http:
        tts = TimbreTts(http, s.gnani_api_key, meter, Path(s.tts_cache_dir), voice=s.tts_voice, language=s.tts_language)
        tts.sample_rate = 16000  # Prisma takes the 16 kHz the phone mic sends
        chunks = [c async for c in tts.synthesize("Agla petrol pump das kilometre par hai.")]
        assert len(chunks) >= 1 and all(len(c) % 2 == 0 for c in chunks)
        assert sum(map(len, chunks)) > 16000 * 2  # more than a second of audio
        text = await PrismaStt(http, s.gnani_api_key, meter, language=s.stt_language).transcribe(_aiter(chunks))
    assert "petrol" in text.lower()
