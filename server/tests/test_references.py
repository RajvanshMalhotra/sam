from sam.references import CASTING, MOMENTS, REFERENCES, casting_for


def test_every_reference_is_well_formed():
    ids = [r.id for r in REFERENCES]
    assert len(ids) == len(set(ids)) and len(ids) >= 80
    for r in REFERENCES:
        assert r.delivery in CASTING, r.id
        assert r.moments and set(r.moments) <= MOMENTS, r.id
        assert 1 <= len(r.line.split()) <= 16, r.id        # a quote, not a passage
        assert "http" not in r.line and r.source and r.year, r.id


def test_casting_picks_a_voice_for_the_script_of_the_line():
    mogambo = next(r for r in REFERENCES if r.id == "mogambo")
    assert casting_for(mogambo) == ("Hemraj", "hi-IN", 0.85)          # Devanagari → Hindi voice
    say_my_name = next(r for r in REFERENCES if r.id == "say_my_name")
    assert casting_for(say_my_name)[1] == "en-IN"
    rajini = next(r for r in REFERENCES if r.id == "en_vazhi")
    assert casting_for(rajini)[1] == "ta-IN"


# ---- the quote_line tool ------------------------------------------------------------

import json

import httpx
import pytest
import respx

from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm
from sam.adapters.gnani import TTS_URL, GnaniMeter, TimbreTts
from sam.persona import system_prompt
from sam.modes import Mode
from sam.tools import TOOLS, ToolBox
from datetime import datetime


def test_quote_tool_is_offered_and_the_catalog_is_in_the_prompt():
    assert any(t["function"]["name"] == "quote_line" for t in TOOLS)
    prompt = system_prompt(Mode.TRIP, datetime(2026, 10, 13, 9, 0), None)
    assert "mogambo" in prompt and "picture_baaki" in prompt


async def test_quote_line_says_the_line_in_character_once_per_five_minutes():
    now = [1000.0]
    box = ToolBox(navigator=None, clock=lambda: now[0])
    first = await box.run(ToolCall("c1", "quote_line", {"id": "mogambo"}))
    assert first.result["played"] is True and first.quote.id == "mogambo"
    now[0] += 120
    too_soon = await box.run(ToolCall("c2", "quote_line", {"id": "pivot"}))
    assert too_soon.result == {"error": "too_soon"} and too_soon.quote is None
    now[0] += 200                                     # 5 min 20 s after the first
    assert (await box.run(ToolCall("c3", "quote_line", {"id": "pivot"}))).quote.id == "pivot"


async def test_unknown_quote_id_is_an_error():
    out = await ToolBox(navigator=None).run(ToolCall("c1", "quote_line", {"id": "nope"}))
    assert out.result == {"error": "unknown_line"} and out.quote is None


async def test_turn_speaks_the_quote_in_character_before_the_answer():
    from sam.speech import TurnTimer
    from sam.turn import TurnRunner

    class Sink:
        def __init__(self): self.events = []
        async def speak(self, text, priority): self.events.append(("say", text))
        async def quote(self, ref): self.events.append(("quote", ref.id))
        async def navigate(self, a): pass
        async def mode_changed(self, m): pass

    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "quote_line", {"id": "picture_baaki"})])],
                   [LlmEvent(text="Traffic खुल गया, 20 minute में पहुँच जाओगे।")]])
    sink = Sink()
    await TurnRunner(llm, ToolBox(navigator=None), TurnTimer()).run("SYS", [], "traffic khul gaya!", sink)
    assert sink.events == [("quote", "picture_baaki"), ("say", "Traffic खुल गया, 20 minute में पहुँच जाओगे।")]


@respx.mock
async def test_timbre_speaks_in_a_given_voice_and_speed_and_caches_it_separately(tmp_path):
    def sse(*events):
        return "".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in events).encode()
    route = respx.post(TTS_URL).mock(return_value=httpx.Response(200, content=sse(
        ("chunk", {"audio": "AQA="}), ("complete", {"audio": ""}))))
    async with httpx.AsyncClient() as http:
        tts = TimbreTts(http, "K", GnaniMeter(tmp_path / "u.jsonl", 10), tmp_path / "c", voice="Falak", language="hi-en")
        [c async for c in tts.synthesize("मोगैम्बो खुश हुआ!", language="hi-IN", voice="Hemraj", speed=0.85)]
        [c async for c in tts.synthesize("मोगैम्बो खुश हुआ!", language="hi-IN", voice="Hemraj", speed=0.85)]
        [c async for c in tts.synthesize("मोगैम्बो खुश हुआ!")]
    bodies = [json.loads(c.request.content) for c in route.calls]
    assert [(b["voice"], b["language"], b["speed"]) for b in bodies] == [("Hemraj", "hi-IN", 0.85), ("Falak", "hi-en", 1.0)]
