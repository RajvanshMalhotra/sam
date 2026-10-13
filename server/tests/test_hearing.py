"""Selective hearing: lines overheard without "Hey Sam" (event.trigger), and the phrase list that picks them."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from sam.adapters.base import LlmEvent
from sam.adapters.fake import FakeLlm, FakeStt
from sam.hearing import judge
from sam.memory import Mem0Memory
from test_memory import FakeMem0
from test_session import make, spoken

SERVER = Path(__file__).resolve().parents[1]
TRIGGER = '{"type": "event.trigger", "kind": "preference"}'


class CountingStt(FakeStt):
    def __init__(self, transcript=""):
        super().__init__(transcript)
        self.calls = 0

    async def transcribe(self, audio, language_hint=None):
        self.calls += 1
        return await super().transcribe(audio, language_hint)


async def overhear(session, mode: str):
    await session.handle_text(f'{{"type": "trip.start", "user_id": "rajvansh", "mode": "{mode}"}}')
    await session.handle_text(TRIGGER)
    await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()


def overheard(wire):
    return [(f["text"], f["verdict"]) for f in wire.frames if isinstance(f, dict) and f["type"] == "debug.overheard"]


async def test_simple_mode_never_listens_to_overheard_lines():
    stt, mem0 = CountingStt("mujhe momos pasand hai"), FakeMem0()
    session, wire = make(stt=stt, memory=Mem0Memory(mem0))
    await overhear(session, "simple")
    assert stt.calls == 0 and mem0.added == [] and wire.types() == ["mode.changed"]   # not even transcribed
    await session.close()


async def test_a_preference_is_remembered_silently():
    mem0 = FakeMem0()
    session, wire = make(stt=FakeStt("mujhe momos bahut pasand hai"), llm=FakeLlm([[LlmEvent(text="preference")]]),
                         memory=Mem0Memory(mem0))
    await overhear(session, "trip")
    assert mem0.added == [([{"role": "user", "content": "mujhe momos bahut pasand hai"}], "rajvansh")]
    assert spoken(wire) == [] and overheard(wire) == [("mujhe momos bahut pasand hai", "remember")]
    await session.close()


async def test_a_want_in_trip_mode_is_answered_as_if_asked():
    llm = FakeLlm([[LlmEvent(text="want")], [LlmEvent(text="Aage 3 km pe dhaba hai, rukein?")]])
    session, wire = make(stt=FakeStt("bhook lagi hai"), llm=llm)
    await overhear(session, "trip")
    assert llm.received[1][-1] == {"role": "user", "content": "bhook lagi hai"}
    assert spoken(wire) == ["Aage 3 km pe dhaba hai, rukein?"]
    await session.close()


async def test_date_mode_never_speaks_up_and_only_remembers():
    mem0 = FakeMem0()
    session, wire = make(stt=FakeStt("chalo chai peete hain"), llm=FakeLlm([[LlmEvent(text="want")]]),
                         memory=Mem0Memory(mem0))
    await overhear(session, "date")
    assert spoken(wire) == [] and len(mem0.added) == 1
    assert overheard(wire) == [("chalo chai peete hain", "remember")]
    await session.close()


async def test_ordinary_talk_is_dropped():
    mem0 = FakeMem0()
    session, wire = make(stt=FakeStt("traffic bahut hai aaj"), llm=FakeLlm([[LlmEvent(text="none")]]),
                         memory=Mem0Memory(mem0))
    await overhear(session, "trip")
    assert mem0.added == [] and spoken(wire) == []
    await session.close()


async def test_a_failed_transcription_of_an_overheard_line_stays_silent():
    class BrokenStt:
        async def transcribe(self, audio, language_hint=None):
            raise RuntimeError("prisma down")

    session, wire = make(stt=BrokenStt())
    await overhear(session, "trip")
    assert wire.types() == ["mode.changed"]          # nobody asked, so no "didn't hear you"
    await session.close()


async def test_an_unclear_verdict_is_ignored_never_acted_on():
    assert await judge(FakeLlm([[LlmEvent(text="Hmm, hard to say.")]]), "kuch bhi") == "ignore"
    assert await judge(FakeLlm([[LlmEvent(text="Preference.")]]), "kuch bhi") == "remember"
    assert await judge(FakeLlm([[LlmEvent(text="occasion")]]), "kuch bhi") == "remember"
    assert await judge(FakeLlm([[LlmEvent(text="want")]]), "kuch bhi") == "act"
    assert await judge(FakeLlm([[LlmEvent(text="none")]]), "kuch bhi") == "ignore"


PHRASES = json.loads((SERVER / "sam/web/phrases.json").read_text())
HEARD = [   # rough transcripts as Vosk writes them → what the page should do
    ("mujhe momos bahut pasand hai", "preference"), ("मुझे मोमोज बहुत पसंद है", "preference"),
    ("kaash yahan achhi coffee milti", "preference"), ("main vegetarian hoon", "preference"),
    ("मैं लव करता हूँ चीज़केक", "preference"),
    ("yaar bhook lagi hai", "want"), ("भूख लगी है", "want"), ("washroom jaana hai", "want"),
    ("petrol light jal gayi", "want"), ("driver thoda aage roko", "want"),
    ("priya ka birthday 14 ko hai", "occasion"), ("प्रिया का बर्थडे नेक्स्ट वीक है", "occasion"),
    ("mummy papa ki anniversary hai", "occasion"),
    ("traffic bahut hai aaj", "none"), ("kal office mein meeting hai", "none"), ("left lo yahan se", "none"),
    ("हाँ ठीक है", "none"), ("lovely weather", "none"), ("पलवल आ गया", "none"),
]


def python_kind(text):
    for kind in ("occasion", "want", "preference"):         # the same order as hearing.js
        if re.search("|".join(PHRASES[kind]), text, re.IGNORECASE):
            return kind
    return "none"


@pytest.mark.parametrize("text,kind", HEARD)
def test_the_phrase_list_picks_likes_needs_and_dates_and_lets_ordinary_talk_be(text, kind):
    assert python_kind(text) == kind


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_matches_phrases_exactly_like_python():
    script = """
import { Hearing } from "%s";
import { readFileSync } from "node:fs";
const h = new Hearing(JSON.parse(readFileSync("%s", "utf8")));
console.log(JSON.stringify(JSON.parse(process.argv[1]).map((t) => h.classify(t).kind)));
""" % ((SERVER / "sam/web/hearing.js").as_uri(), SERVER / "sam/web/phrases.json")
    texts = [t for t, _ in HEARD]
    out = subprocess.run(["node", "--input-type=module", "-e", script, json.dumps(texts)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [python_kind(t) for t in texts]
