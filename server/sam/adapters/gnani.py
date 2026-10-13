"""Gnani speech: Prisma v2.5 (speech → text) and Timbre v2.5 (text → speech).

Gnani usage is scarce, so every request goes through GnaniMeter (a persistent per-day call cap
plus a usage log), STT skips audio with nothing to hear, and TTS replays any line it has
already synthesized from a disk cache.
"""
import base64
import hashlib
import io
import json
import logging
import math
import time
import wave
from array import array
from collections.abc import AsyncIterator, Callable
from datetime import date
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

STT_URL = "https://api.vachana.ai/stt/v3"
TTS_URL = "https://api.vachana.ai/api/v1/tts/sse"
TTS_MODEL = "timbre-v2.5"

MIC_RATE = 16000                 # the phone sends 16 kHz mono PCM16
MIN_SPEECH_S = 0.4               # shorter than this is a cough or a click, not a request
SILENCE_RMS = 30                 # int16 RMS; below this the mic heard nothing at all
MAX_STT_S = 59                   # the REST endpoint takes up to 60 s


class GnaniBudgetExceeded(RuntimeError):
    pass


class GnaniMeter:
    """Counts Gnani calls per day in an append-only JSONL log and refuses calls past the limit."""

    def __init__(self, path: Path, daily_call_limit: int, today: Callable[[], date] = date.today):
        self._path = Path(path)
        self._limit = daily_call_limit
        self._today = today
        self._day = today().isoformat()
        self.calls_today = 0
        if self._path.exists():
            for line in self._path.read_text().splitlines():
                if line.strip() and json.loads(line).get("day") == self._day:
                    self.calls_today += 1

    def charge(self, api: str, *, chars: int = 0, seconds: float = 0.0) -> None:
        day = self._today().isoformat()
        if day != self._day:
            self._day, self.calls_today = day, 0
        if self.calls_today >= self._limit:
            raise GnaniBudgetExceeded(f"Gnani daily limit of {self._limit} calls reached")
        self.calls_today += 1
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a") as f:
            f.write(json.dumps({"day": day, "ts": round(time.time()), "api": api,
                                "chars": chars, "seconds": round(seconds, 2)}) + "\n")
        log.info("gnani %s call %d/%d today (%d chars, %.1f s)", api, self.calls_today, self._limit,
                 chars, seconds)


def _rms(pcm: bytes) -> float:
    samples = array("h", pcm[: len(pcm) // 2 * 2])
    return math.sqrt(sum(s * s for s in samples) / len(samples)) if samples else 0.0


def _wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(MIC_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


class PrismaStt:
    def __init__(self, http: httpx.AsyncClient, api_key: str, meter: GnaniMeter, language: str = "en-IN"):
        self._http, self._key, self._meter, self._language = http, api_key, meter, language

    async def transcribe(self, audio: AsyncIterator[bytes], language_hint: str | None = None) -> str:
        pcm = b"".join([chunk async for chunk in audio])
        pcm = pcm[: len(pcm) // 2 * 2][-MAX_STT_S * MIC_RATE * 2:]
        seconds = len(pcm) / (2 * MIC_RATE)
        level = _rms(pcm)
        if seconds < MIN_SPEECH_S or level < SILENCE_RMS:
            log.info("stt skipped: %.2f s of audio, level %.0f", seconds, level)
            return ""
        self._meter.charge("stt", seconds=seconds)
        response = await self._http.post(
            STT_URL, headers={"X-API-Key-ID": self._key}, timeout=15.0,
            data={"language_code": language_hint or self._language, "format": "transcribe"},
            files={"audio_file": ("speech.wav", _wav(pcm), "audio/wav")})
        response.raise_for_status()
        return response.json().get("transcript", "")


class TimbreTts:
    sample_rate = 24000

    def __init__(self, http: httpx.AsyncClient, api_key: str, meter: GnaniMeter, cache_dir: Path,
                 voice: str = "Poorvi", language: str = "hi-en"):
        self._http, self._key, self._meter = http, api_key, meter
        self._cache = Path(cache_dir)
        self._voice, self._language = voice, language

    async def synthesize(self, text: str, language: str | None = None, voice: str | None = None,
                         speed: float | None = None) -> AsyncIterator[bytes]:
        """Sam's own voice by default; a famous line passes the voice and speed it is cast with."""
        language, voice, speed = language or self._language, voice or self._voice, speed or 1.0
        parts = [TTS_MODEL, voice, language, self.sample_rate, text] + ([speed] if speed != 1.0 else [])
        key = json.dumps(parts, ensure_ascii=False)  # unchanged for Sam's voice, so the cache survives
        cached = self._cache / f"{hashlib.sha256(key.encode()).hexdigest()}.pcm"
        if cached.exists():
            yield cached.read_bytes()
            return

        self._meter.charge("tts", chars=len(text))
        body = {"text": text, "voice": voice, "model": TTS_MODEL, "language": language, "speed": speed,
                "audio_config": {"sample_rate": self.sample_rate, "num_channels": 1, "sample_width": 2,
                                 "encoding": "linear_pcm", "container": "raw"}}
        audio, carry, complete, event = bytearray(), b"", False, ""
        async with self._http.stream("POST", TTS_URL, json=body, timeout=15.0,
                                     headers={"X-API-Key-ID": self._key}) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line.startswith("event:"):
                    event = line.removeprefix("event:").strip()
                elif line.startswith("data:"):
                    data = json.loads(line.removeprefix("data:"))
                    if event == "error":
                        raise RuntimeError(f"Timbre error: {data}")
                    if event == "complete":
                        complete = True
                    pcm = carry + base64.b64decode(data.get("audio") or "")
                    whole = len(pcm) // 2 * 2
                    pcm, carry = pcm[:whole], pcm[whole:]
                    if pcm:
                        audio += pcm
                        yield pcm
        if not complete:
            raise RuntimeError("Timbre stream ended before it completed")
        self._cache.mkdir(parents=True, exist_ok=True)
        partial = cached.with_suffix(".part")
        partial.write_bytes(bytes(audio))
        partial.rename(cached)
