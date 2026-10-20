import asyncio
import json

from sam.adapters.base import LlmEvent
from sam.adapters.fake import FakeLlm
from sam.display import Display, needs_rendering
from test_session import make


def test_what_needs_rendering_for_each_reader():
    assert needs_rendering("Mysuru 148 km दूर है।", "hinglish")
    assert not needs_rendering("Mysuru is 148 km away.", "hinglish")
    assert needs_rendering("Mysuru 148 km दूर है।", "english")
    assert needs_rendering("Mysuru 148 km door hai, chalo.", "english")
    assert not needs_rendering("Mysuru is 148 km away.", "english")
    assert needs_rendering("Mysuru is 148 km away.", "hindi")
    assert not needs_rendering("Mysuru 148 km दूर है।", "hindi")
    assert not needs_rendering("Mysuru 148 km दूर है।", "spoken")


async def test_a_line_is_rendered_once_and_fillers_need_no_call():
    llm = FakeLlm([[LlmEvent(text="Mysuru 148 km door hai.")]])
    d = Display(llm)
    assert await d.render("Mysuru 148 km दूर है।", "hinglish") == "Mysuru 148 km door hai."
    assert await d.render("Mysuru 148 km दूर है।", "hinglish") == "Mysuru 148 km door hai."    # remembered
    assert await d.render("हम्म…", "hinglish") == "Hmm…"
    assert len(llm.received) == 1


async def test_on_failure_the_screen_keeps_the_spoken_line():
    d = Display(FakeLlm([]))             # no reply: the call fails
    assert await d.render("Mysuru 148 km दूर है।", "english") == "Mysuru 148 km दूर है।"


async def test_the_voice_goes_first_and_the_screen_copy_follows():
    llm = FakeLlm([[LlmEvent(text="Mysuru 148 km दूर है।")], [LlmEvent(text="Mysuru 148 km door hai.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1", "display": "hinglish"}')
    await session.handle_text('{"type": "debug.text", "text": "kitna door hai"}')
    await session.idle()
    await asyncio.sleep(0.05)
    frames = [f for f in wire.frames if isinstance(f, dict)]
    start = next(f for f in frames if f["type"] == "utterance.start")
    text = next(f for f in frames if f["type"] == "utterance.text")
    assert text["id"] == start["id"] and text["text"] == "Mysuru 148 km door hai."
    assert frames.index(start) < frames.index(text)
    await session.close()
