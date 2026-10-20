import base64
import io
import json
import wave
from datetime import date

import httpx
import pytest
import respx

from sam.adapters.gnani import (STT_URL, TTS_URL, GnaniBudgetExceeded, GnaniMeter, PrismaStt,
                                TimbreTts)

SECOND = b"\x00\x01" * 16000  # one second of quiet (sample 256) but audible 16 kHz PCM16


async def _aiter(items):
    for item in items:
        yield item


def _meter(tmp_path, limit=100, today=date(2026, 10, 12)):
    return GnaniMeter(tmp_path / "usage.jsonl", daily_call_limit=limit, today=lambda: today)


def _sse(*events: tuple[str, dict]) -> bytes:
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


def _chunk(pcm: bytes) -> tuple[str, dict]:
    return "chunk", {"audio": base64.b64encode(pcm).decode(), "is_final": False}


# ---- meter -------------------------------------------------------------------

def test_meter_logs_each_call_and_survives_restart(tmp_path):
    meter = _meter(tmp_path)
    meter.charge("tts", chars=12)
    meter.charge("stt", seconds=2.5)
    rows = [json.loads(line) for line in (tmp_path / "usage.jsonl").read_text().splitlines()]
    assert [(r["api"], r["chars"], r["seconds"], r["day"]) for r in rows] == [
        ("tts", 12, 0.0, "2026-10-12"), ("stt", 0, 2.5, "2026-10-12")]
    assert _meter(tmp_path).calls_today == 2


def test_meter_refuses_calls_over_the_daily_limit(tmp_path):
    meter = _meter(tmp_path, limit=2)
    meter.charge("tts", chars=1)
    meter.charge("tts", chars=1)
    with pytest.raises(GnaniBudgetExceeded):
        meter.charge("tts", chars=1)
    assert len((tmp_path / "usage.jsonl").read_text().splitlines()) == 2


def test_meter_limit_resets_on_a_new_day(tmp_path):
    _meter(tmp_path, limit=1).charge("tts", chars=1)
    _meter(tmp_path, limit=1, today=date(2026, 10, 13)).charge("tts", chars=1)


# ---- Prisma STT -----------------------------------------------------------------

@respx.mock
async def test_prisma_sends_the_utterance_as_16k_wav_and_returns_the_transcript(tmp_path):
    route = respx.post(STT_URL).mock(return_value=httpx.Response(200, json={
        "success": True, "request_id": "r1", "transcript": "petrol pump kitna door hai"}))
    async with httpx.AsyncClient() as http:
        stt = PrismaStt(http, "KEY", _meter(tmp_path), language="en-IN")
        text = await stt.transcribe(_aiter([SECOND[:16000], SECOND[16000:]]))
    assert text == "petrol pump kitna door hai"
    sent = route.calls.last.request
    assert sent.headers["X-API-Key-ID"] == "KEY"
    body = sent.content
    assert b'name="language_code"\r\n\r\nen-IN' in body
    wav_bytes = body[body.index(b"RIFF"):]
    with wave.open(io.BytesIO(wav_bytes)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert w.readframes(w.getnframes()) == SECOND
    assert _meter(tmp_path).calls_today == 1


@respx.mock
async def test_prisma_language_hint_overrides_the_default(tmp_path):
    route = respx.post(STT_URL).mock(return_value=httpx.Response(200, json={"transcript": "x"}))
    async with httpx.AsyncClient() as http:
        await PrismaStt(http, "KEY", _meter(tmp_path), language="en-IN").transcribe(_aiter([SECOND]), "kn-IN")
    assert b'name="language_code"\r\n\r\nkn-IN' in route.calls.last.request.content


@pytest.mark.parametrize("audio", [[SECOND[:6000]], [b"\x00\x00" * 32000]], ids=["too short", "digital silence"])
@respx.mock
async def test_prisma_skips_audio_with_nothing_to_hear(tmp_path, audio):
    route = respx.post(STT_URL)
    async with httpx.AsyncClient() as http:
        assert await PrismaStt(http, "KEY", _meter(tmp_path)).transcribe(_aiter(audio)) == ""
    assert not route.called
    assert _meter(tmp_path).calls_today == 0


@respx.mock
async def test_prisma_sends_only_the_last_59_seconds(tmp_path):
    route = respx.post(STT_URL).mock(return_value=httpx.Response(200, json={"transcript": "x"}))
    first = b"\x00\x02" * 16000
    async with httpx.AsyncClient() as http:
        await PrismaStt(http, "KEY", _meter(tmp_path)).transcribe(_aiter([first] + [SECOND] * 59))
    body = route.calls.last.request.content
    with wave.open(io.BytesIO(body[body.index(b"RIFF"):])) as w:
        assert w.getnframes() == 59 * 16000
        assert first not in w.readframes(w.getnframes())


@respx.mock
async def test_prisma_raises_on_http_error(tmp_path):
    respx.post(STT_URL).mock(return_value=httpx.Response(503))
    async with httpx.AsyncClient() as http:
        with pytest.raises(httpx.HTTPStatusError):
            await PrismaStt(http, "KEY", _meter(tmp_path)).transcribe(_aiter([SECOND]))


@respx.mock
async def test_prisma_over_budget_makes_no_request(tmp_path):
    route = respx.post(STT_URL)
    async with httpx.AsyncClient() as http:
        with pytest.raises(GnaniBudgetExceeded):
            await PrismaStt(http, "KEY", _meter(tmp_path, limit=0)).transcribe(_aiter([SECOND]))
    assert not route.called


# ---- Timbre TTS -----------------------------------------------------------------

@respx.mock
async def test_timbre_streams_decoded_pcm_in_order(tmp_path):
    route = respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=_sse(
        ("start", {"status": "streaming_started"}), _chunk(b"\x01\x00\x02\x00"), _chunk(b"\x03\x00"),
        ("complete", {"audio": "", "is_final": True}))))
    async with httpx.AsyncClient() as http:
        tts = TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "cache", voice="Poorvi", language="hi-en")
        audio = [c async for c in tts.synthesize("Haan ji, bataiye.")]
    assert b"".join(audio) == b"\x01\x00\x02\x00\x03\x00"
    sent = route.calls.last.request
    assert sent.headers["X-API-Key-ID"] == "KEY"
    body = json.loads(sent.content)
    assert (body["text"], body["voice"], body["language"], body["model"]) == (
        "Haan ji, bataiye.", "Poorvi", "hi-en", "timbre-v2.5")
    assert body["audio_config"] == {"sample_rate": tts.sample_rate, "num_channels": 1, "sample_width": 2,
                                    "encoding": "linear_pcm", "container": "raw"}
    assert _meter(tmp_path).calls_today == 1


@respx.mock
async def test_timbre_keeps_chunks_sample_aligned(tmp_path):
    respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=_sse(
        _chunk(b"\x01\x00\x02"), _chunk(b"\x00\x03\x00"), ("complete", {"audio": ""}))))
    async with httpx.AsyncClient() as http:
        audio = [c async for c in TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "c").synthesize("hi")]
    assert all(len(c) % 2 == 0 for c in audio)
    assert b"".join(audio) == b"\x01\x00\x02\x00\x03\x00"


@respx.mock
async def test_timbre_serves_a_repeated_line_from_cache(tmp_path):
    route = respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=_sse(
        _chunk(b"\x01\x00" * 10), ("complete", {"audio": ""}))))
    async with httpx.AsyncClient() as http:
        tts = TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "cache")
        first = b"".join([c async for c in tts.synthesize("Haan ji?")])
        again = b"".join([c async for c in tts.synthesize("Haan ji?")])
        restarted = TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "cache")
        after_restart = b"".join([c async for c in restarted.synthesize("Haan ji?")])
    assert first == again == after_restart == b"\x01\x00" * 10
    assert route.call_count == 1
    assert _meter(tmp_path).calls_today == 1


@respx.mock
async def test_timbre_cache_is_keyed_by_voice(tmp_path):
    route = respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=_sse(
        _chunk(b"\x01\x00"), ("complete", {"audio": ""}))))
    async with httpx.AsyncClient() as http:
        [c async for c in TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "c", voice="Poorvi").synthesize("hi")]
        [c async for c in TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "c", voice="Nalini").synthesize("hi")]
    assert route.call_count == 2


@pytest.mark.parametrize("stream", [
    _sse(_chunk(b"\x01\x00"), ("error", {"message": "boom"})),
    _sse(_chunk(b"\x01\x00")),  # cut off before "complete"
], ids=["error event", "truncated"])
@respx.mock
async def test_timbre_failure_raises_and_caches_nothing(tmp_path, stream):
    respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=stream))
    async with httpx.AsyncClient() as http:
        with pytest.raises(RuntimeError):
            [c async for c in TimbreTts(http, "KEY", _meter(tmp_path), tmp_path / "c").synthesize("hi")]
    assert not any((tmp_path / "c").glob("*.pcm"))


@respx.mock
async def test_timbre_over_budget_makes_no_request_but_cache_still_plays(tmp_path):
    route = respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=_sse(
        _chunk(b"\x01\x00"), ("complete", {"audio": ""}))))
    async with httpx.AsyncClient() as http:
        [c async for c in TimbreTts(http, "KEY", _meter(tmp_path, limit=1), tmp_path / "c").synthesize("cached")]
        tts = TimbreTts(http, "KEY", _meter(tmp_path, limit=1), tmp_path / "c")
        assert b"".join([c async for c in tts.synthesize("cached")]) == b"\x01\x00"
        with pytest.raises(GnaniBudgetExceeded):
            [c async for c in tts.synthesize("new line")]
    assert route.call_count == 1


# ---- wiring -------------------------------------------------------------------------

async def test_app_speaks_through_gnani_when_a_key_is_set(tmp_path):
    from sam.app import speech_adapters
    from sam.config import Settings
    settings = Settings(_env_file=None, gnani_api_key="KEY", gnani_usage_log=str(tmp_path / "u.jsonl"),
                        tts_cache_dir=str(tmp_path / "c"), tts_voice="Nalini", tts_language="hi-IN")
    async with httpx.AsyncClient() as http:
        stt, tts, _ = speech_adapters(settings, http)
    assert isinstance(stt, PrismaStt) and isinstance(tts, TimbreTts)
    assert (tts._voice, tts._language) == ("Nalini", "hi-IN")


async def test_app_falls_back_to_stand_ins_without_a_key():
    from sam.adapters.fake import FakeStt, FakeTts
    from sam.app import speech_adapters
    from sam.config import Settings
    async with httpx.AsyncClient() as http:
        stt, tts, _ = speech_adapters(Settings(_env_file=None), http)
    assert isinstance(stt, FakeStt) and isinstance(tts, FakeTts)
