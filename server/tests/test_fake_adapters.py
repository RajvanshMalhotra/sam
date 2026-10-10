from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import EchoLlm, FakeLlm, FakeStt, FakeTts


async def _aiter(items):
    for item in items:
        yield item


async def test_fake_stt_drains_audio_and_returns_transcript():
    stt = FakeStt("petrol pump kitna door hai")
    assert await stt.transcribe(_aiter([b"\x00\x00" * 512] * 3)) == "petrol pump kitna door hai"


async def test_fake_llm_replays_script_and_records_messages():
    llm = FakeLlm([[LlmEvent(text="Hello. "), LlmEvent(text="Bye.")],
                   [LlmEvent(tool_calls=[ToolCall("c1", "trip_status", {})])]])
    first = [e async for e in llm.stream([{"role": "user", "content": "hi"}], [])]
    second = [e async for e in llm.stream([{"role": "user", "content": "again"}], [])]
    assert [e.text for e in first] == ["Hello. ", "Bye."]
    assert second[0].tool_calls[0].name == "trip_status"
    assert llm.received[1][-1]["content"] == "again"


async def test_echo_llm_repeats_last_user_message():
    events = [e async for e in EchoLlm().stream(
        [{"role": "system", "content": "x"}, {"role": "user", "content": "chai"}], [])]
    assert "".join(e.text for e in events) == "Aapne kaha: chai."


async def test_fake_tts_returns_200ms_of_pcm16():
    tts = FakeTts()
    audio = b"".join([c async for c in tts.synthesize("Namaste.")])
    assert tts.sample_rate == 16000
    assert len(audio) == 16000 * 2 // 5  # 0.2 s × 2 bytes per sample
