import asyncio
import base64
import json
import math
from array import array

import pytest
from fastapi.testclient import TestClient

from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm, FakeStt, FakeTts
from sam.adapters.gnani import trim_tail
from sam.voices import (Voice, VoicedTts, VoiceStore, consent_heard, hindi_number, spell_numbers, voice_note,
                        voices_note)
from test_session import make, spoken
from test_tools import StubNavigator, box, call

PAPA = Voice(name="Papa", relation="papa", gender="male", embedding={"embedding": "AAAA", "shape": [1, 768],
                                                                     "dtype": "torch.bfloat16"}, created=1.0)


# ---- consent ---------------------------------------------------------------------------------------------------------

def test_the_consent_line_read_aloud_is_accepted():
    heard = ("मैं अपनी आवाज़ सैम को दे रहा हूँ। नमस्ते! आज हम मैसूरु जा रहे हैं, रास्ते में एक अच्छा ढाबा मिलेगा, वहाँ "
             "चाय पीएँगे")
    assert consent_heard(heard)


def test_the_simple_line_as_prisma_writes_it_is_accepted():
    from sam.voices import CONSENT_LINE
    assert "awaaz" in CONSENT_LINE and "Main apni awaaz" not in CONSENT_LINE
    assert consent_heard("हाय सैम! तुम मेरी आवाज़ यूज़ कर सकते हो। चलो, आज मैसूरु चलते हैं और रास्ते में चाय पीएंगे।")
    assert consent_heard("Hi Sam, tum meri awaaz use kar sakte ho, chalo aaj Mysuru chalte hain aur raaste mein chai peeyenge")


def test_a_clip_of_someone_talking_about_something_else_is_refused():
    # what the first test recording actually held (2026-10-21): talk nearby, not the line
    assert not consent_heard("70.3 को आज 45 डेज़ बचे और आज था मेरा 1st ब्रेकअप रहा आज हम लोग थोड़ा लेट उठे थे")


def test_reading_the_trip_part_without_giving_the_voice_is_refused():
    assert not consent_heard("नमस्ते आज हम मैसूरु जा रहे हैं रास्ते में ढाबा मिलेगा वहाँ चाय पीएँगे")


# ---- numbers ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, said", [
    ("2 km आगे ढाबा है", "दो किलोमीटर आगे ढाबा है"),
    ("Fuel 40% है", "Fuel चालीस परसेंट है"),
    ("बादल हैं, 24°C", "बादल हैं, चौबीस डिग्री"),
    ("बस 1.5 घंटे और", "बस डेढ़ घंटे और"),
    ("rating 4.3 है", "rating चार point तीन है"),
    ("145 km दूर है", "एक सौ पैंतालीस किलोमीटर दूर है"),
    ("₹200 लगेंगे", "दो सौ रुपये लगेंगे"),
    ("NH48 पर हैं", "NH48 पर हैं"),               # a road's name stays
    ("6:30 बजे निकलेंगे", "6:30 बजे निकलेंगे"),   # times are left alone
    ("It is 2 km ahead", "It is 2 km ahead"),     # English keeps its digits
])
def test_numbers_are_said_as_words_for_the_cloned_voice(text, said):
    assert spell_numbers(text) == said


def test_hindi_numbers_up_to_the_ten_thousands():
    assert hindi_number(0) == "शून्य" and hindi_number(99) == "निन्यानबे"
    assert hindi_number(1200) == "एक हज़ार दो सौ" and hindi_number(100_000) is None


# ---- store -----------------------------------------------------------------------------------------------------------

def test_voices_are_kept_per_account_selected_and_deleted(tmp_path):
    store = VoiceStore(tmp_path)
    store.save("u1", PAPA)
    assert [v.name for v in store.list("u1")] == ["Papa"] and store.list("u2") == []
    assert store.get("u1", "papa") == PAPA
    store.select("u1", "Papa")
    assert store.selected("u1") == "papa"
    assert store.delete("u1", "Papa") and store.list("u1") == [] and store.selected("u1") is None
    assert not store.delete("u1", "Papa")


def test_a_user_id_cannot_reach_outside_the_voices_folder(tmp_path):
    store = VoiceStore(tmp_path / "voices")
    store.save("../../etc", PAPA)
    assert not (tmp_path / "etc").exists() and store.list("../../etc")


# ---- the persona follows the voice ----------------------------------------------------------------------------------

def test_a_fathers_voice_speaks_as_a_man_and_calls_them_beta():
    note = voice_note(PAPA)
    assert "masculine" in note and "बेटा" in note and "never claim to be them" in note
    assert voice_note(None) == ""
    assert "Papa" in voices_note([PAPA], PAPA) and voices_note([], None) == ""


# ---- speaking in the voice ------------------------------------------------------------------------------------------

class StubCloner:
    sample_rate = 16000

    def __init__(self, fail=False, delay=0.0, seconds=0.25):
        self.asked, self.fail, self.delay, self.seconds = [], fail, delay, seconds

    async def speak(self, text, embedding, key):
        self.asked.append(text)
        await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("gnani down")
        return b"\x01\x00" * int(self.sample_rate * self.seconds)


async def collect(tts, text, **kw):
    return b"".join([c async for c in tts.synthesize(text, **kw)])


async def test_sam_speaks_in_the_chosen_voice_with_numbers_as_words():
    cloner = StubCloner()
    tts = VoicedTts(FakeTts(), cloner)
    tts.use(PAPA)
    assert await collect(tts, "2 km आगे है") == b"\x01\x00" * 4000
    assert cloner.asked == ["दो किलोमीटर आगे है"]


async def test_a_sentence_queued_early_is_cloned_once():
    cloner = StubCloner(delay=0.01)
    tts = VoicedTts(FakeTts(), cloner)
    tts.use(PAPA)
    tts.prepare("हाँ बोलो")
    await collect(tts, "हाँ बोलो")
    assert cloner.asked == ["हाँ बोलो"]


async def test_when_cloning_fails_the_sentence_is_said_in_sams_own_voice():
    tts = VoicedTts(FakeTts(), StubCloner(fail=True))
    tts.use(PAPA)
    assert await collect(tts, "हाँ बोलो")           # FakeTts's beep: never silence


async def test_a_clone_too_slow_falls_back_to_sams_voice():
    tts = VoicedTts(FakeTts(), StubCloner(delay=1.0), clone_timeout_s=0.05)
    tts.use(PAPA)
    assert await collect(tts, "हाँ बोलो")


async def test_a_clone_far_longer_than_its_words_is_babble_and_said_in_sams_own_voice():
    # Gnani's clone of "हम्म…" came back as 5.1 s and 5.3 s of mumbling on a real drive (2026-11-09)
    tts = VoicedTts(FakeTts(), StubCloner(seconds=5.1))
    tts.use(PAPA)
    assert await collect(tts, "हम्म…") != b"\x01\x00" * int(16000 * 5.1)
    # a real sentence at a real pace stays in their voice
    tts = VoicedTts(FakeTts(), StubCloner(seconds=4.5))
    tts.use(PAPA)
    line = "वृंदावन का रास्ता मैप पर, तीन सौ पच्चीस किलोमीटर, लगभग साढ़े पाँच घंटे"
    assert await collect(tts, line) == b"\x01\x00" * int(16000 * 4.5)


async def test_a_famous_line_keeps_its_cast_voice():
    cloner = StubCloner()
    tts = VoicedTts(FakeTts(), cloner)
    tts.use(PAPA)
    await collect(tts, "Picture abhi baaki hai", voice="Omkar")
    assert cloner.asked == []


async def test_without_a_cloner_a_voice_cannot_be_chosen():
    tts = VoicedTts(FakeTts(), None)
    tts.use(PAPA)
    assert tts.voice is None


def test_trailing_quiet_is_cut_and_the_end_faded():
    loud = array("h", (int(8000 * math.sin(i / 5)) for i in range(16000))).tobytes()
    quiet = array("h", [30] * 16000).tobytes()
    out = trim_tail(loud + quiet, 16000)
    assert 32000 <= len(out) <= 32000 + 3 * 640
    assert abs(array("h", out)[-1]) < 300


# ---- tools ------------------------------------------------------------------------------------------------------------

async def test_set_voice_picks_an_added_voice_or_sams_own():
    toolbox, _ = box(StubNavigator())
    toolbox._voices = lambda: ["Papa"]
    voice = lambda name: ToolCall(id="c1", name="set_voice", arguments={"name": name})
    out = await toolbox.run(voice("papa"))
    assert out.voice == "Papa"
    assert (await toolbox.run(voice("Sam"))).voice == ""
    missing = await toolbox.run(voice("Mummy"))
    assert missing.voice is None and missing.result["error"] == "no_such_voice"


class StubWeather:
    async def at(self, lat, lng):
        return {"now_c": 24, "sky": "बारिश", "sky_en": "Rain", "rain_chance": 70}


async def test_suit_up_turns_trip_mode_on_and_briefs_the_road():
    from sam.modes import Mode
    nav = StubNavigator()
    toolbox, _ = box(nav)
    toolbox._weather = StubWeather()
    out = await toolbox.run(call("suit_up", destination="Hubli"))
    assert out.mode is Mode.TRIP and out.navigate is not None
    assert out.result["weather_there"]["rain_chance"] == 70 and "fuel" in out.result["note"].lower()
    assert out.brief.destination == "Hubli" and out.brief.weather == "24°C · Rain · 70% rain"


async def test_the_briefings_stop_is_out_on_the_road_not_round_the_corner():
    from sam.google_places import Place
    from sam.navigator import PlaceAhead
    nav = StubNavigator()
    near = PlaceAhead(Place("p0", "Chulha Chauki | Kalyan Nagar", (13.0, 77.6), 4.4, None), 0.0, 0)
    far = PlaceAhead(Place("p1", "Kamat Lokaruchi | Ramanagara", (12.7, 77.3), 4.2, None), 48.0, 50)

    async def find_on_route(name):
        return [near, far]
    nav.find_on_route = find_on_route
    toolbox, _ = box(nav)
    out = await toolbox.run(call("suit_up", destination="Hubli"))
    assert out.result["stop_on_the_way"]["name"] == "Kamat Lokaruchi" and out.brief.stop.km == 48.0


async def test_with_no_stop_found_sam_is_told_not_to_make_one_up():
    nav = StubNavigator()

    async def nothing(*a, **k):
        return []
    nav.find_on_route = nav.find_ahead = nothing
    toolbox, _ = box(nav)
    out = await toolbox.run(call("suit_up", destination="Hubli"))
    assert "stop_on_the_way" not in out.result and "don't suggest one" in out.result["note"]


async def test_suit_up_without_a_destination_asks_where():
    from test_tools import StubNavigator as Nav
    nav = Nav()
    nav.route = None
    toolbox, _ = box(nav)
    out = await toolbox.run(call("suit_up"))
    assert out.result["briefing"] == "no_route" and out.brief is not None


def test_suit_up_is_heard_however_prisma_writes_it():
    from sam.tools import asks_to_suit_up
    assert asks_to_suit_up("Hey Sam suit up") and asks_to_suit_up("सूट अप करो") and asks_to_suit_up("suit-up")
    assert not asks_to_suit_up("ye suit upar rakh do")


# ---- the session ------------------------------------------------------------------------------------------------------

async def test_the_chosen_voice_is_kept_announced_and_used(tmp_path):
    store = VoiceStore(tmp_path)
    store.save("u1", PAPA)
    store.select("u1", "Papa")
    cloner = StubCloner()
    llm = FakeLlm([[LlmEvent(text="हाँ बेटा, 2 गाने और सुनते हैं।")]] * 3)
    session, wire = make(llm=llm, voices=store, cloner=cloner)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    changed = next(f for f in wire.frames if isinstance(f, dict) and f["type"] == "voice.changed")
    assert changed == {"type": "voice.changed", "name": "Papa", "voices": ["Papa"]}
    await session.handle_text('{"type": "debug.text", "text": "aur gaane sunte hain"}')
    await session.idle()
    assert "दो गाने" in " ".join(cloner.asked)
    turn_context = json.dumps(llm.received[-1], ensure_ascii=False)
    assert "Papa's voice" in turn_context and "masculine" in turn_context
    await session.handle_text('{"type": "voice.set", "name": null}')
    assert wire.frames[-1] == {"type": "voice.changed", "name": None, "voices": ["Papa"]}
    assert store.selected("u1") is None
    await session.close()


async def test_suit_up_is_always_the_briefing(tmp_path):
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "suit_up", {})])],
                   *[[LlmEvent(text="Trip mode on! कहाँ चलना है?")]] * 3])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "Hey Sam, suit up"}')
    await session.idle()
    assert "suit_up" in llm.tool_choices
    assert any(isinstance(f, dict) and f["type"] == "briefing" for f in wire.frames)
    assert any(isinstance(f, dict) and f == {"type": "mode.changed", "mode": "trip"} for f in wire.frames)
    await session.close()


# ---- adding a voice over HTTP -----------------------------------------------------------------------------------------

class StubEmbedCloner(StubCloner):
    async def embed(self, pcm):
        return {"embedding": "BBBB", "shape": [1, 768], "dtype": "torch.bfloat16"}


def client(tmp_path, heard):
    from sam.app import Deps, create_app
    from sam.store import MemoryTripStore
    deps = Deps(stt=FakeStt(heard), llm=FakeLlm([]), tts=FakeTts(), store=MemoryTripStore(), routes=None,
                places=None, access_token="t" * 16, voices=VoiceStore(tmp_path), cloner=StubEmbedCloner())
    return TestClient(create_app(deps))


def body(**kw):
    pcm = array("h", (int(4000 * math.sin(i / 7)) for i in range(16000 * 8))).tobytes()
    return {"user_id": "u1", "name": "Papa", "relation": "papa", "gender": "male",
            "pcm": base64.b64encode(pcm).decode(), **kw}


AUTH = {"authorization": "Bearer " + "t" * 16}


def test_a_voice_is_added_only_when_the_consent_line_was_heard(tmp_path):
    line = "मैं अपनी आवाज़ सैम को दे रहा हूँ नमस्ते आज हम मैसूरु जा रहे हैं रास्ते में ढाबा"
    with client(tmp_path, line) as c:
        r = c.post("/voices", json=body(), headers=AUTH)
        assert r.status_code == 201 and r.json()["name"] == "Papa"
        listed = c.get("/voices", params={"user_id": "u1"}, headers=AUTH).json()
        assert listed["voices"] == [{"name": "Papa", "relation": "papa"}] and "awaaz" in listed["consent_line"]
        assert c.delete("/voices", params={"user_id": "u1", "name": "Papa"}, headers=AUTH).status_code == 204
    with client(tmp_path, "आज हम लोग थोड़ा लेट उठे थे") as c:
        r = c.post("/voices", json=body(), headers=AUTH)
        assert r.status_code == 422 and r.json()["detail"]["reason"] == "consent_not_heard"
        assert VoiceStore(tmp_path).list("u1") == []


def test_a_voice_just_added_is_sams_voice_and_can_be_picked_without_a_trip(tmp_path):
    # Papa's voice was added, but every trip after it started in Sam's own voice: nothing had picked it (2026-10-21)
    line = "Hi Sam! Tum meri awaaz use kar sakte ho. Chalo, aaj Mysuru chalte hain aur raaste mein chai peeyenge."
    with client(tmp_path, line) as c:
        assert c.post("/voices", json=body(), headers=AUTH).status_code == 201
        assert VoiceStore(tmp_path).selected("u1") == "papa"
        assert c.put("/voices/selected", json={"user_id": "u1", "name": None}, headers=AUTH).status_code == 204
        assert VoiceStore(tmp_path).selected("u1") is None
        assert c.put("/voices/selected", json={"user_id": "u1", "name": "Papa"}, headers=AUTH).status_code == 204
        assert VoiceStore(tmp_path).selected("u1") == "papa"
        assert c.put("/voices/selected", json={"user_id": "u1", "name": "Mama"}, headers=AUTH).status_code == 404
        assert c.put("/voices/selected", json={"user_id": "u1", "name": None}).status_code == 401


def test_a_stuck_gnani_answers_the_phone_in_time_and_keeps_nothing(tmp_path, monkeypatch):
    # the phone gives up after 60 s and calls it "can't reach Sam": a hung check must come back sooner, as Gnani's
    import asyncio
    import sam.app
    monkeypatch.setattr(sam.app, "VOICE_CHECK_S", 0.05)

    async def stuck(chunks, language_hint=None):
        await asyncio.sleep(5)
    with client(tmp_path, "") as c:
        c.app.state.deps.stt.transcribe = stuck
        r = c.post("/voices", json=body(), headers=AUTH)
        assert r.status_code == 502 and VoiceStore(tmp_path).list("u1") == []


def test_adding_a_voice_needs_the_token_a_real_name_and_enough_speech(tmp_path):
    with client(tmp_path, "") as c:
        assert c.post("/voices", json=body(), headers={"authorization": "Bearer nope"}).status_code == 401
        assert c.post("/voices", json=body(name="Sam"), headers=AUTH).status_code == 400
        assert c.post("/voices", json=body(pcm=base64.b64encode(b"\0" * 32000).decode()), headers=AUTH).status_code == 400


# ---- the Gnani cloner -------------------------------------------------------------------------------------------------

def _wav24(pcm: bytes) -> bytes:
    import io, wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
    return buf.getvalue()


async def test_the_cloner_asks_gnani_one_sentence_at_a_time_and_retries_a_429(tmp_path):
    import httpx
    from sam.adapters.gnani import GnaniCloner, GnaniMeter
    loud = array("h", (int(8000 * math.sin(i / 5)) for i in range(4800))).tobytes()
    busy, most, calls = 0, 0, []

    async def handler(request):
        nonlocal busy, most
        busy += 1; most = max(most, busy)
        await asyncio.sleep(0.01)
        busy -= 1
        calls.append(json.loads(request.content)["text"])
        if len(calls) == 1:
            return httpx.Response(429)
        return httpx.Response(200, content=_wav24(loud))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        cloner = GnaniCloner(http, "k", GnaniMeter(tmp_path / "usage.jsonl", 100), tmp_path / "said", retry_after_s=0)
        a, b, c = await asyncio.gather(*(cloner.speak(t, {}, "v1") for t in ("एक", "दो", "तीन")))
        assert most == 1 and a and b and c
        assert calls == ["एक", "एक", "दो", "तीन"]          # the 429 was asked again, and the order kept
        assert await cloner.speak("दो", {}, "v1") == b and len(calls) == 4   # said before: from disk


# ---- the drive for Sam's own map ----------------------------------------------------------------------------------

def test_the_phone_gets_its_route_turn_by_turn(tmp_path):
    from sam.app import Deps, create_app
    from sam.google_routes import Route, RouteNotFound, Step
    from sam.store import MemoryTripStore

    asked = []

    class Routes:
        async def compute(self, origin, destination, label, via=(), steps=False):
            asked.append((origin, destination, list(via), steps))
            if destination == (0.0, 0.0):
                raise RouteNotFound(label)
            return Route(label=label, destination=destination, distance_m=900, duration_s=180,
                         points=[(12.97, 77.59), (12.98, 77.6)],
                         steps=(Step((12.97, 77.59), 900, "TURN_RIGHT", "Turn right onto 6th Ave"),))

    deps = Deps(stt=FakeStt(""), llm=FakeLlm([]), tts=FakeTts(), store=MemoryTripStore(), routes=Routes(),
                places=None, access_token="t" * 16)
    with TestClient(create_app(deps)) as c:
        assert c.get("/route", params={"start": "12.97,77.59", "end": "12.98,77.6"}).status_code == 401
        r = c.get("/route", params={"start": "12.97,77.59", "end": "12.98,77.6", "via": ["12.975,77.595"]}, headers=AUTH)
        assert r.status_code == 200
        assert r.json() == {"distance_m": 900, "duration_s": 180, "points": [[12.97, 77.59], [12.98, 77.6]],
                            "steps": [{"lat": 12.97, "lng": 77.59, "distance_m": 900, "maneuver": "TURN_RIGHT",
                                       "instruction": "Turn right onto 6th Ave"}]}
        assert asked[-1] == ((12.97, 77.59), (12.98, 77.6), [(12.975, 77.595)], True)
        assert c.get("/route", params={"start": "x", "end": "12.98,77.6"}, headers=AUTH).status_code == 400
        assert c.get("/route", params={"start": "12.97,77.59", "end": "0,0"}, headers=AUTH).status_code == 404
