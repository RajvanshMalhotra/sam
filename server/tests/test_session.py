import asyncio
import json

from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm, FakeStt, FakeTts
import httpx

from sam.google_places import Place
from sam.google_routes import Route
from sam.modes import Mode
from sam.navigator import Navigator
from sam.session import Session
from sam.protocol import Priority
from sam.store import MemoryTripStore
from sam.turn import DIDNT_HEAR, TOO_SLOW

ROAD = [(i / 10, 0.0) for i in range(11)]
ROUTE = Route("Hubli", (1.0, 0.0), 111_195, 5400, ROAD)


class StubRoutes:
    def __init__(self):
        self.calls = []

    async def compute(self, origin, destination, label):
        self.calls.append(label)
        return ROUTE


class FlakyRoutes(StubRoutes):
    """Fails the first `failures` calls (e.g. right after a tunnel drop)."""
    def __init__(self, failures=1):
        super().__init__()
        self.failures = failures

    async def compute(self, origin, destination, label):
        self.calls.append(label)
        if self.failures:
            self.failures -= 1
            raise httpx.ConnectError("network down")
        return ROUTE


class StubPlaces:
    async def search_along(self, query, route_points, limit=10):
        return []

    async def search_near(self, query, center, radius_m=10_000, limit=10):
        return [Place("h", query, (1.0, 0.0), None, None)]


class Wire:
    def __init__(self):
        self.frames: list[dict | bytes] = []

    async def text(self, raw: str):
        self.frames.append(json.loads(raw))

    async def binary(self, data: bytes):
        self.frames.append(data)

    def types(self):
        return [f["type"] if isinstance(f, dict) else "<pcm>" for f in self.frames]


def make(llm=None, stt=None, store=None, routes=None, tts=None, **kw):
    wire = Wire()
    kw.setdefault("clock", lambda: 1000.0)
    session = Session(
        wire.text, wire.binary,
        stt=stt or FakeStt(), llm=llm or FakeLlm([]), tts=tts or FakeTts(),
        store=store or MemoryTripStore(), navigator=Navigator(routes or StubRoutes(), StubPlaces()),
        **kw,
    )
    return session, wire


def spoken(wire):
    return [f["text"] for f in wire.frames if isinstance(f, dict) and f["type"] == "utterance.start"]


class BrokenStt:
    async def transcribe(self, audio, language_hint="hi-IN"):
        async for _ in audio:
            pass
        raise RuntimeError("prisma down")


class HangingStt:
    async def transcribe(self, audio, language_hint="hi-IN"):
        await asyncio.sleep(3600)


class HangingLlm:
    async def stream(self, messages, tools, tool_choice=None):
        await asyncio.sleep(3600)
        yield None


async def test_trip_start_announces_mode():
    session, wire = make()
    await session.handle_text('{"type": "trip.start", "user_id": "u1", "mode": "trip"}')
    assert wire.frames == [{"type": "mode.changed", "mode": "trip"}]
    await session.close()


async def test_messages_before_trip_start_are_rejected():
    session, wire = make()
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text("not json")
    assert [f["message"] for f in wire.frames] == ["send trip.start first", "bad_message"]
    await session.close()


async def test_a_question_lets_the_reply_come_without_hey_sam():
    # "एक और सुनाऊँ?" after a joke: the phone listens for the answer; after a plain answer it waits for "Hey Sam"
    async def ends(reply, said="ek joke sunao"):
        session, wire = make(llm=FakeLlm([[LlmEvent(text=reply)]]))
        await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
        await session.handle_text(json.dumps({"type": "debug.text", "text": said}))
        await session.idle()
        await session.close()
        said = [f for f in wire.frames if isinstance(f, dict) and f.get("type") in ("utterance.end", "listen.open")]
        return [f["type"] for f in said], said[-1]["id"] == said[-2]["id"] if len(said) > 1 else None
    # only the answer's last line, the offer, opens the mic; the joke's own question doesn't
    assert await ends("Teacher ne pucha, homework kahan hai? Main bola, ghar pe aaram kar raha hai. एक और सुनाऊँ?") \
        == (["utterance.end"] * 3 + ["listen.open"], True)
    assert await ends("Petrol pump paas mein hai.", "petrol pump?") == (["utterance.end"], None)


async def test_after_a_joke_sam_offers_another_in_fixed_words():
    # asked only in the prompt, Evon ended a joke with an offer 4 times in 9 (2026-10-21)
    async def said(request, reply, fun_before=False):
        session, wire = make(llm=FakeLlm([[LlmEvent(text=reply)]]))
        await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
        session._fun = fun_before
        await session.handle_text(json.dumps({"type": "debug.text", "text": request}))
        await session.idle()
        await session.close()
        lines = [f["text"] for f in wire.frames if isinstance(f, dict) and f.get("type") == "utterance.start"]
        opened = any(isinstance(f, dict) and f.get("type") == "listen.open" for f in wire.frames)
        return lines[-2:], session.history[-1]["content"], opened, session._fun
    joke = "Doctor bola, aapko aaram chahiye. Main bola, isiliye toh aaya hoon!"
    punch = "Main bola, isiliye toh aaya hoon!"         # said a sentence at a time: the last two lines
    assert await said("ek joke sunao", joke) == ([punch, "एक और सुनाऊँ?"], f"{joke} एक और सुनाऊँ?", True, True)
    # "haan ek aur" after a joke wants more of it; an answer that already offered gets no second offer
    offered = "Pappu bola, kal se jaldi uthunga। एक और सुनाऊँ?"
    assert (await said("haan ek aur", offered, fun_before=True))[0][-1] == "एक और सुनाऊँ?"
    assert (await said("haan ek aur", offered, fun_before=True))[1] == offered
    assert (await said("haan ek aur", joke, fun_before=True))[0] == [punch, "एक और सुनाऊँ?"]
    # anything else gets no offer, and ends the jokes
    assert await said("petrol pump kahan hai", "Petrol pump paas mein hai.", fun_before=True) == \
        (["Petrol pump paas mein hai."], "Petrol pump paas mein hai.", False, False)


def test_a_line_asks_when_it_ends_in_a_question_mark():
    from sam.session import asks
    assert asks("एक और सुनाऊँ?") and asks("Want another one? ") and asks('"Ek aur?"')
    assert not asks("Arijit Singh चला रही हूँ।") and not asks("Kya baat hai! Mazaa aa gaya.")


async def test_reconnect_resumes_the_same_trip():
    store = MemoryTripStore()
    first, _ = make(store=store)
    await first.handle_text('{"type": "trip.start", "user_id": "u1", "destination": "Hubli"}')
    await first.close()
    second, _ = make(store=store)
    await second.handle_text('{"type": "trip.start", "user_id": "u1"}')
    assert second.trip.id == first.trip.id and second.trip.destination == "Hubli"
    await second.close()


async def test_debug_text_turn_streams_utterance_then_latency():
    session, wire = make(llm=FakeLlm([[LlmEvent(text="Petrol pump paas mein hai.")]]))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "petrol pump?"}')
    await session.idle()
    assert wire.types() == ["mode.changed", "utterance.start", "<pcm>", "utterance.end", "debug.latency"]
    start = wire.frames[1]
    assert (start["text"], start["priority"], start["expires_at"], start["sample_rate"]) == (
        "Petrol pump paas mein hai.", "answer", 1030.0, 16000)
    assert {"llm_first_text", "first_sentence", "first_audio"} <= set(wire.frames[-1]["stages"])
    assert [m["role"] for m in session.history] == ["user", "assistant"]
    await session.close()


async def test_a_line_shows_on_screen_only_once_its_voice_is_ready():
    # a cloned line took 3-5 s to make while its words already sat on the screen (2026-11-09)
    class SlowTts:
        sample_rate = 16000
        ready = False

        async def synthesize(self, text, language=None, voice=None, speed=None):
            await asyncio.sleep(0.05)
            SlowTts.ready = True
            yield b"\x01\x00" * 160

    wire, shown_when_ready = Wire(), []

    async def text(raw):
        if '"utterance.start"' in raw:
            shown_when_ready.append(SlowTts.ready)
        await wire.text(raw)
    session = Session(text, wire.binary, stt=FakeStt(), llm=FakeLlm([[LlmEvent(text="Lalbagh teen kilometre door hai.")]]),
                      tts=SlowTts(), store=MemoryTripStore(), navigator=Navigator(StubRoutes(), StubPlaces()),
                      clock=lambda: 1000.0)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "lalbagh kitni door?"}')
    await session.idle()
    assert shown_when_ready == [True]
    assert wire.types()[1:4] == ["utterance.start", "<pcm>", "utterance.end"]
    await session.close()


async def test_voice_turn_uses_transcript_and_never_keeps_audio():
    llm = FakeLlm([[LlmEvent(text="Theek hai.")]])
    session, wire = make(llm=llm, stt=FakeStt("chai kahan milegi"))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert llm.received[0][-1] == {"role": "user", "content": "chai kahan milegi"}
    assert "stt_final" in wire.frames[-1]["stages"]
    assert not any(isinstance(v, (bytes, bytearray)) for v in vars(session).values())
    await session.close()


async def test_empty_transcript_after_wake_stays_silent():
    session, wire = make(stt=FakeStt(""))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert wire.types() == ["mode.changed"]
    await session.close()


async def test_navigation_is_sent_and_destination_saved():
    store = MemoryTripStore()
    llm = FakeLlm([
        [LlmEvent(text="Chalo, Hubli. "), LlmEvent(tool_calls=[ToolCall("c1", "start_navigation", {"destination": "Hubli"})])],
        [LlmEvent(text="111 km hai.")],
    ])
    session, wire = make(llm=llm, store=store)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.2, "lng": 0.0, "speed_kmh": 0}')
    await session.handle_text('{"type": "debug.text", "text": "Hubli chalo"}')
    await session.idle()
    nav = next(f for f in wire.frames if isinstance(f, dict) and f["type"] == "navigate")
    assert nav["destination"]["label"] == "Hubli"
    assert (await store.open_trip("u1", Mode.SIMPLE, None)).destination == "Hubli"
    await session.close()


async def test_resumed_trip_rebuilds_route_on_first_gps_fix():
    store, routes = MemoryTripStore(), StubRoutes()
    await store.open_trip("u1", Mode.SIMPLE, "Hubli")
    session, wire = make(store=store, routes=routes)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.2, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    await session.handle_text('{"type": "context", "lat": 0.3, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    assert routes.calls == ["Hubli"]
    # and the phone is given it: a restarted app showed no route while the server thought it was on one (2026-11-09)
    sent = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "navigate"]
    assert len(sent) == 1 and sent[0]["destination"]["label"] == "Hubli"
    await session.close()


async def test_stt_failure_asks_to_repeat_instead_of_silence():
    session, wire = make(stt=BrokenStt())
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert spoken(wire) == [DIDNT_HEAR]
    await session.close()


async def test_a_used_up_speech_budget_is_reported_as_such_not_as_mishearing():
    # with Gnani's daily cap reached, "Sorry, didn't hear" after every "Hey Sam" sent the user hunting for mic bugs
    from sam.adapters.gnani import GnaniBudgetExceeded

    class CappedStt:
        async def transcribe(self, audio, language_hint="hi-IN"):
            raise GnaniBudgetExceeded("Gnani daily limit of 150 calls reached")

    session, wire = make(stt=CappedStt())
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert spoken(wire) == []                       # speaking needs the same budget
    errors = [f["message"] for f in wire.frames if isinstance(f, dict) and f["type"] == "error"]
    assert errors and "limit" in errors[0]
    await session.close()


async def test_stt_timeout_asks_to_repeat():
    session, wire = make(stt=HangingStt(), stt_timeout=0.05)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert spoken(wire) == [DIDNT_HEAR]
    await session.close()


async def test_hung_llm_turn_times_out_with_a_clear_apology():
    session, wire = make(llm=HangingLlm(), turn_timeout=0.1)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "petrol?"}')
    await session.idle()
    assert spoken(wire) == [TOO_SLOW]
    await session.close()


async def test_failed_route_rebuild_is_retried_after_30_seconds():
    now = [1000.0]
    store, routes = MemoryTripStore(), FlakyRoutes(failures=1)
    await store.open_trip("u1", Mode.SIMPLE, "Hubli")
    session, _ = make(store=store, routes=routes, clock=lambda: now[0])
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    for t in (1000.0, 1010.0, 1040.0):
        now[0] = t
        await session.handle_text('{"type": "context", "lat": 0.2, "lng": 0.0, "speed_kmh": 60}')
        await session.idle()
    assert routes.calls == ["Hubli", "Hubli"]
    assert session._nav.route is not None
    await session.close()


class SlowTts:
    """Half a second of audio per sentence, in 10 ms pieces, like Timbre streaming."""
    sample_rate = 16000

    async def synthesize(self, text, language=None):
        for _ in range(50):
            await asyncio.sleep(0.01)
            yield b"\x00\x00" * 160


async def test_hey_sam_while_sam_is_talking_cuts_him_off():
    llm = FakeLlm([[LlmEvent(text="Pehla lamba jawab hai. Doosra lamba jawab hai.")]])
    session, wire = make(llm=llm, tts=SlowTts())
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "kuch batao"}')
    await asyncio.sleep(0.1)                       # mid-way through the first sentence
    await session.handle_text('{"type": "event.wake"}')
    pcm_at_wake = wire.types().count("<pcm>")
    await asyncio.sleep(0.3)
    assert wire.types().count("<pcm>") <= pcm_at_wake + 1
    assert spoken(wire) == ["Pehla lamba jawab hai."]
    assert wire.types()[-1] == "utterance.end"
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    await session.close()


async def test_voice_turn_shows_what_sam_heard():
    session, wire = make(stt=FakeStt("Mysuru kitna door hai"), llm=FakeLlm([[LlmEvent(text="140 km.")]]))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    heard = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "debug.transcript"]
    assert heard == [{"type": "debug.transcript", "text": "Mysuru kitna door hai"}]
    await session.close()


async def test_a_long_question_is_not_cut_off_by_the_transcription_timeout():
    """The timeout covers transcription after the user stops, not how long they talk."""
    session, wire = make(stt=FakeStt("Delhi ja rahe hain, raaste mein chai aur parathe"),
                         llm=FakeLlm([[LlmEvent(text="ठीक है।")]]), stt_timeout=0.2)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    for _ in range(5):                                   # half a second of talking, past the 0.2 s timeout
        await session.handle_audio(b"\x00\x01" * 1600)
        await asyncio.sleep(0.1)
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert DIDNT_HEAR not in spoken(wire)
    assert spoken(wire) == ["ठीक है।"]
    await session.close()


async def test_a_sleepy_driver_is_told_to_stop_before_anything_else():
    from sam.safety import DROWSY
    llm = FakeLlm([[LlmEvent(text="Deepak Tea Stall पास में है।")]])
    session, wire = make(stt=FakeStt("yaar mujhe neend aa rahi hai"), llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert spoken(wire) == [DROWSY, "Deepak Tea Stall पास में है।"]
    assert any("sleepy" in m["content"] for m in llm.received[0] if m["role"] == "system")
    await session.close()


async def test_a_spoken_sos_starts_the_phone_countdown_without_asking_evon():
    from sam.safety import SOS
    llm = FakeLlm([])
    session, wire = make(stt=FakeStt("accident ho gaya, madad bhejo"), llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    types = wire.types()
    assert types.index("sos.request") < types.index("utterance.start")   # the countdown starts first
    start = next(f for f in wire.frames if isinstance(f, dict) and f["type"] == "utterance.start")
    assert (start["text"], start["priority"]) == (SOS, "safety")
    assert llm.received == []
    await session.close()


async def test_talk_about_an_emergency_exit_is_an_ordinary_turn():
    llm = FakeLlm([[LlmEvent(text="Peeche ki taraf hai.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "emergency exit kahan hai?"}')
    await session.idle()
    assert "sos.request" not in wire.types()
    assert spoken(wire) == ["Peeche ki taraf hai."]
    await session.close()


async def test_due_reminders_are_spoken_as_the_car_moves():
    session, wire = make()
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    session._tools.due_reminders = lambda: [("Mannat Sitara", 5)]
    await session.handle_text('{"type": "context", "lat": 12.9, "lng": 77.5, "speed_kmh": 60}')
    await session.idle()
    assert any("Mannat Sitara" in t and "5" in t for t in spoken(wire))
    await session.close()


async def test_memories_stay_out_of_the_main_call_and_what_they_said_is_remembered_afterwards():
    # the main call picks the tool; a memory reaches a search only through the tailoring step
    from test_memory import FakeMem0
    from sam.memory import Mem0Memory
    mem0 = FakeMem0(["Likes masala chai, not filter coffee"])
    llm = FakeLlm([[LlmEvent(text="Deepak Tea Stall 1 km आगे है, masala chai वहाँ मिलेगी।")]])
    session, wire = make(llm=llm, memory=Mem0Memory(mem0))
    await session.handle_text('{"type": "trip.start", "user_id": "rajvansh"}')
    await session.handle_text('{"type": "debug.text", "text": "chai kahan milegi?"}')
    await session.idle()
    context = "\n".join(m["content"] for m in llm.received[0] if m["role"] == "system")
    assert "Likes masala chai" not in context
    assert mem0.added == [([{"role": "user", "content": "chai kahan milegi?"}], "rajvansh")]
    await session.close()


async def test_trip_events_are_logged_but_never_what_was_said(tmp_path):
    from sam.triplog import TripLog
    log = TripLog(tmp_path, b"k" * 32)
    session, wire = make(stt=FakeStt("yaar mujhe neend aa rahi hai"), llm=FakeLlm([[LlmEvent(text="ठीक है।")]]),
                         triplog=log)
    await session.handle_text('{"type": "trip.start", "user_id": "rajvansh"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    await session.handle_text('{"type": "trip.end"}')
    text = next(tmp_path.glob("*.jsonl")).read_text()
    events = [json.loads(l)["event"] for l in text.splitlines()]
    assert events == ["trip_started", "safety_alert", "trip_ended"]
    assert "neend" not in text and "rajvansh" not in text
    assert TripLog.verify(next(tmp_path.glob("*.jsonl")), b"k" * 32) is None
    await session.close()


async def test_evon_is_told_which_town_the_car_is_in():
    llm = FakeLlm([[LlmEvent(text="Brahma Sarovar.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 29.9695, "lng": 76.8783, "speed_kmh": 0}')
    await session.handle_text('{"type": "debug.text", "text": "ghoomne layak kya hai?"}')
    await session.idle()
    notes = [m["content"] for m in llm.received[0] if m["role"] == "system"]
    assert any("near Thanesar, Kurukshetra district, Haryana" in n for n in notes)
    await session.close()


async def test_a_reminder_request_makes_evon_set_the_reminder_first():
    # left to choose, Evon set up the route and then promised the reminder without setting it (0/10)
    llm = FakeLlm([[LlmEvent(text="ठीक है।")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "Mannat aane se 10 minute pehle bata dena"}')
    await session.idle()
    assert llm.tool_choices[0] == "remind_before_stop"
    await session.handle_text('{"type": "debug.text", "text": "Delhi chalo"}')
    await session.idle()
    assert llm.tool_choices[1] is None
    await session.close()


async def test_the_session_hands_the_spoken_minutes_to_the_toolbox():
    session, wire = make(llm=FakeLlm([[LlmEvent(text="ठीक है।")], [LlmEvent(text="ठीक है।")]]))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "Mannat se dus minute pehle bata dena"}')
    await session.idle()
    assert session._tools.said_minutes == 10
    await session.handle_text('{"type": "debug.text", "text": "Delhi chalo"}')
    await session.idle()
    assert session._tools.said_minutes is None
    await session.close()


class Tick:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


async def visit_suraj_dhaba(mode, answer=None):
    """The car parks two minutes at a dhaba Sam found, then drives off."""
    from test_memory import FakeMem0
    from sam.memory import Mem0Memory
    mem0, clock = FakeMem0(), Tick()
    llm = FakeLlm([[LlmEvent(text="अरे वाह!")]])
    session, wire = make(llm=llm, memory=Mem0Memory(mem0), clock=clock)
    await session.handle_text(json.dumps({"type": "trip.start", "user_id": "rajvansh", "mode": mode}))
    await session.handle_text('{"type": "context", "lat": 1.0, "lng": 0.0, "speed_kmh": 0}')
    await session._nav.find_ahead("food", "Suraj Dhaba")          # Sam found it earlier in the trip
    clock.t += 130
    await session.handle_text('{"type": "context", "lat": 1.0, "lng": 0.0, "speed_kmh": 0}')
    await session.handle_text('{"type": "context", "lat": 1.001, "lng": 0.0, "speed_kmh": 40}')
    if answer:
        await session.idle()                                       # they hear the question, then answer
        clock.t += 10
        await session.handle_text(json.dumps({"type": "debug.text", "text": answer}))
    await session.idle()
    await asyncio.sleep(0)
    await session.close()
    return mem0, wire


async def test_a_stop_at_a_place_sam_found_is_remembered_without_anyone_saying_so():
    mem0, wire = await visit_suraj_dhaba("simple")
    assert ([{"role": "user", "content": "Stopped at Suraj Dhaba"}], "rajvansh") in mem0.added
    assert spoken(wire) == []                      # Simple mode: watched, never asked


async def test_in_trip_mode_sam_asks_how_it_was_and_files_the_answer_under_that_place():
    mem0, wire = await visit_suraj_dhaba("trip", answer="chai bahut achhi thi")
    assert "Suraj Dhaba कैसा लगा?" in spoken(wire)
    assert ([{"role": "user", "content": "About Suraj Dhaba: chai bahut achhi thi"}], "rajvansh") in mem0.added


async def test_forget_everything_wipes_memory_without_asking_evon():
    # Evon called forget_memory for a bare "sab bhul jao" 2 times in 6 and once said "मैं सब भूल गई"
    # without deleting anything (2026-10-14), so a privacy request is a fixed phrase, like SOS
    from sam.memory import FORGOT_ALL, NoMemory

    class Recording(NoMemory):
        forgot: list = []

        async def forget(self, user_id, memory_id=None):
            self.forgot.append((user_id, memory_id))

    memory, llm = Recording(), FakeLlm([[LlmEvent(text="Achha.")]])
    session, wire = make(llm=llm, memory=memory)
    await session.handle_text('{"type": "trip.start", "user_id": "rajvansh"}')
    await session.handle_text('{"type": "debug.text", "text": "mujhe momos pasand hai"}')
    await session.idle()
    await session.handle_text('{"type": "debug.text", "text": "sab bhul jao"}')
    await session.idle()
    assert memory.forgot == [("rajvansh", None)]
    assert spoken(wire)[-1] == FORGOT_ALL and len(llm.received) == 1
    assert session.history == []                       # this trip's talk goes too
    await session.close()


async def test_stop_while_sam_talks_silences_him_and_starts_no_turn():
    # the page heard "बस करो" / "stop" over Sam: the answer and everything queued after it stop, nothing new starts
    gate = asyncio.Event()

    class SlowLlm(FakeLlm):
        async def stream(self, messages, tools=None, tool_choice=None):
            yield LlmEvent(text="Pehli baat. ")
            await gate.wait()
            yield LlmEvent(text="Doosri baat.")

    llm = SlowLlm([])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "kuch batao"}')
    await asyncio.sleep(0.05)
    await session.handle_text('{"type": "event.stop"}')
    gate.set()
    await session.idle()
    assert "Doosri baat." not in spoken(wire)
    assert session._turn is None or session._turn.done()
    await session.close()


async def test_bas_karo_said_over_sam_ends_quietly_without_asking_evon():
    # any voice over Sam stops him and becomes the next request; "bas karo" alone needs no answer
    llm = FakeLlm([])
    for said in ["bas karo", "Stop.", "रुको", "Sam, rehne do", "cancel"]:
        session, wire = make(stt=FakeStt(said), llm=llm)
        await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
        await session.handle_text('{"type": "event.wake"}')
        await session.handle_text('{"type": "audio.end"}')
        await session.idle()
        assert spoken(wire) == [], said
        await session.close()
    assert llm.received == []


async def test_a_real_request_starting_with_ruko_is_still_answered():
    llm = FakeLlm([[LlmEvent(text="Theek hai.")]])
    session, wire = make(stt=FakeStt("ruko, pehle chai ki jagah batao"), llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "event.wake"}')
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()
    assert spoken(wire) == ["Theek hai."]
    await session.close()


async def test_talking_on_before_sam_has_answered_continues_the_same_request():
    # a long request cut at a pause, then "aur sunset achha ho": the second part alone lost the question (2026-10-14)
    gate = asyncio.Event()

    class Llm(FakeLlm):
        async def stream(self, messages, tools=None, tool_choice=None):
            self.received.append([dict(m) for m in messages])
            if len(self.received) == 1:
                await gate.wait()                       # still thinking when they carry on
            yield LlmEvent(text="Jyotisar dekh lijiye.")

    llm = Llm([])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "Kurukshetra mein koi peaceful jagah batao"}')
    await asyncio.sleep(0.05)
    await session.handle_text('{"type": "debug.text", "text": "aur sunset achha dikhe"}')
    await session.idle()
    asked = lambda: [next(x["content"] for x in reversed(m) if x["role"] == "user")      # not the speller's calls
                     for m in llm.received if m[0]["content"].startswith("You are Sam")]
    assert asked()[-1] == "Kurukshetra mein koi peaceful jagah batao aur sunset achha dikhe"
    assert spoken(wire) == ["Jyotisar dekh lijiye."]
    await session.handle_text('{"type": "debug.text", "text": "dhanyavaad"}')   # answered: a fresh request
    await session.idle()
    assert asked()[-1] == "dhanyavaad"
    await session.close()


class Talking(FakeLlm):
    """Sam is mid-answer: the first sentence is out, the second waits until the test lets it go."""
    def __init__(self, later=()):
        super().__init__([])
        self.gate, self.later, self.turns = asyncio.Event(), list(later), 0

    async def stream(self, messages, tools=None, tool_choice=None):
        self.received.append([dict(m) for m in messages])
        if not messages[0]["content"].startswith("You are Sam"):
            yield LlmEvent(text=messages[-1]["content"])              # the speller: unchanged
            return
        self.turns += 1
        if self.turns > 1:
            yield LlmEvent(text=self.later.pop(0))
            return
        yield LlmEvent(text="Pehli baat. ")
        await self.gate.wait()
        yield LlmEvent(text="Doosri baat.")


async def barge(said, later=()):
    llm = Talking(later)
    session, wire = make(stt=FakeStt(said), llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "kuch batao"}')
    await asyncio.sleep(0.05)
    await session.handle_text('{"type": "event.barge"}')
    await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_text('{"type": "audio.end"}')
    await asyncio.sleep(0.05)
    llm.gate.set()
    await session.idle()
    verdicts = [f["verdict"] for f in wire.frames if isinstance(f, dict) and f["type"] == "barge.verdict"]
    return session, wire, verdicts


async def test_a_backchannel_over_sam_lets_him_carry_on():
    for said in ["haan", "Hmm.", "achha achha", "ok", "हाँ जी", "theek hai"]:
        session, wire, verdicts = await barge(said)
        assert verdicts == ["resume"], said
        assert spoken(wire) == ["Pehli baat.", "Doosri baat."], said
        await session.close()


async def test_stop_over_sam_ends_him_and_nothing_new_starts():
    session, wire, verdicts = await barge("bas karo")
    assert verdicts == ["stop"] and "Doosri baat." not in spoken(wire)
    await session.close()


async def test_a_real_request_over_sam_replaces_his_answer():
    session, wire, verdicts = await barge("ruko, pehle chai ki jagah batao", later=["Chai 2 minute pe hai."])
    assert verdicts == ["replace"]
    assert "Doosri baat." not in spoken(wire) and spoken(wire)[-1] == "Chai 2 minute pe hai."
    await session.close()


class SeqStt:
    def __init__(self, *said):
        self.said, self.calls = list(said), 0

    async def transcribe(self, audio, language_hint=None):
        async for _ in audio:
            pass
        self.calls += 1
        return self.said.pop(0)


async def ask(session, audio=True):
    await session.handle_text('{"type": "event.wake"}')
    if audio:
        await session.handle_audio(b"\x01\x00" * 512)
    await session.handle_text('{"type": "audio.end"}')
    await session.idle()


def sam_heard(llm):
    return [m[-1]["content"] for m in llm.received if m[0]["content"].startswith("You are Sam")]


async def test_a_request_that_stops_on_toh_waits_for_the_rest():
    llm = FakeLlm([[LlmEvent(text="Raaste mein Haveli hai.")]])
    session, wire = make(stt=SeqStt("yaar main delhi ja raha hoon toh", "raaste mein achha dhaba batao"), llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await ask(session)
    assert "listen.more" in wire.types() and llm.received == []
    await ask(session)
    assert sam_heard(llm) == ["yaar main delhi ja raha hoon toh raaste mein achha dhaba batao"]
    await session.close()


async def test_if_they_say_nothing_more_the_held_request_is_answered():
    llm = FakeLlm([[LlmEvent(text="Kaunsi jagah?")]])
    stt = SeqStt("koi aisi jagah batao jahan")
    session, wire = make(stt=stt, llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await ask(session)
    await ask(session, audio=False)                     # the page heard nothing more
    assert sam_heard(llm) == ["koi aisi jagah batao jahan"] and stt.calls == 1   # no speech-to-text for silence
    await session.close()


async def test_a_finished_request_is_answered_at_once():
    llm = FakeLlm([[LlmEvent(text="Haan.")]])
    session, wire = make(stt=SeqStt("chai kahan milegi"), llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await ask(session)
    assert "listen.more" not in wire.types() and sam_heard(llm) == ["chai kahan milegi"]
    await session.close()


async def test_what_was_said_over_sam_is_shown():
    session, wire, verdicts = await barge("ruko, pehle chai ki jagah batao", later=["Chai 2 minute pe hai."])
    shown = [f["text"] for f in wire.frames if isinstance(f, dict) and f["type"] == "debug.transcript"]
    assert "ruko, pehle chai ki jagah batao" in shown
    await session.close()


async def test_hai_ji_is_a_backchannel_too():
    # Prisma writes "haan ji" as "hai ji"; it stopped Sam and was answered as a request (2026-10-14)
    for said in ["hai ji", "haan ji", "ji", "hai na", "accha ji", "hai"]:
        session, wire, verdicts = await barge(said)
        assert verdicts == ["resume"], said
        await session.close()


async def test_the_tools_hear_this_turns_words():
    # said_text was never set, so "Brahmasarovar gaya" was never excluded and asked-for stops were dropped (2026-10-14)
    llm = FakeLlm([[LlmEvent(text="Theek hai.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "delhi chalo raaste mein dhaba chahiye"}')
    await session.idle()
    assert session._tools.said_text == "delhi chalo raaste mein dhaba chahiye"
    await session.close()


async def test_a_tool_hint_is_a_suggestion_and_nothing_is_forced_for_places():
    # the forced places search answered "Delhi ke liye kya dekhein" with Kurukshetra; Evon chooses, with a hint
    class Hint:
        async def guess(self, text):
            return "find_places_to_visit"

    llm = FakeLlm([[LlmEvent(text="Theek hai.")]])
    session, wire = make(llm=llm, hint=Hint())
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "i am going to delhi for a day, good spots and sunsets"}')
    await session.idle()
    notes = [m["content"] for m in llm.received[0] if m["role"] == "system"]
    assert any("suggests the find_places_to_visit tool; use your own judgement" in n for n in notes)
    assert llm.tool_choices[0] is None
    await session.close()


async def test_the_song_playing_reaches_evon_with_the_request():
    llm = FakeLlm([[LlmEvent(text="Chalo!")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "now_playing", "title": "Excuses", "artist": "AP Dhillon", "app": "Spotify"}')
    await session.handle_text('{"type": "now_playing", "title": "Brown Munde", "artist": "AP Dhillon", "app": "Spotify"}')
    await session.handle_text('{"type": "debug.text", "text": "mandir dikhao"}')
    await session.idle()
    notes = "\n".join(m["content"] for m in llm.received[0] if m["role"] == "system")
    assert 'Music: playing "Brown Munde" by AP Dhillon (Spotify); before that "Excuses" by AP Dhillon (Spotify).' in notes
    await session.close()


async def test_a_phone_action_is_sent_to_the_phone():
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "phone", {"action": "timer", "minutes": 5, "text": "chai"})])],
                   [LlmEvent(text="5 minute का timer लगा दिया।")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "paanch minute ka timer laga do"}')
    await session.idle()
    sent = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action"]
    assert sent and sent[0]["action"] == "timer" and sent[0]["seconds"] == 300
    await session.close()


async def test_an_open_request_is_advice_to_ask_back_and_evon_decides():
    # "shaam ko kahin chalte hain" went to a dhaba search, so a sure "open" suggests asking. Forced, it asked about a
    # Vrindavan homestay when "chalo yahi chalte hain" meant the restaurant just suggested (2026-10-17).
    from sam.openreq import OpenRequest
    from sam.session import OPEN_NOTE
    question = "कुछ खाने का मन है या कहीं घूमने का?"
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "ask_back", {"question": question})])],
                   [LlmEvent(text="Chalo!")]])
    session, wire = make(llm=llm, open_request=OpenRequest(None, scorer=lambda t: 0.87 if "kahin chal" in t else 0.02))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "shaam ko kahin chalte hain"}')
    await session.idle()
    assert question in spoken(wire)
    notes = lambda i: " ".join(m["content"] for m in llm.received[i] if m["role"] == "system")
    assert llm.tool_choices[0] is None and OPEN_NOTE in notes(0)
    await session.handle_text('{"type": "debug.text", "text": "biryani khani hai"}')
    await session.idle()
    assert OPEN_NOTE not in notes(1)
    await session.close()


def test_a_call_the_phone_couldnt_place_is_explained_in_their_language():
    from sam.protocol import PhoneResult
    from sam.session import phone_problem
    several = PhoneResult(action="call", reason="several", who="Rahul", choices=["Rahul Sharma", "Rahul Gupta"])
    assert phone_problem(several) == "2 नाम मिले: Rahul Sharma, Rahul Gupta। किसे call करूँ?"
    assert phone_problem(PhoneResult(action="call", reason="no_contact", who="Mummy"), english=True) == \
        "Mummy isn't in your contacts."
    # a song goes to their own music app: what's said names it, never a hardcoded Spotify
    assert phone_problem(PhoneResult(action="play", reason="no_app", app="YouTube Music"), english=True) == \
        "YouTube Music isn't on this phone."
    assert phone_problem(PhoneResult(action="play", reason="failed", app="Spotify")) == \
        "Spotify में गाना नहीं चला: उसे एक बार खोलकर फिर बोलिए।"


async def test_a_closing_heard_after_sam_spoke_gets_no_reply():
    # "theek hai" in the seconds after Sam spoke was answered (2026-10-18): the follow-up is judged first
    llm = FakeLlm([[LlmEvent(text="closing")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session._run_turn("theek hai", follow_up=True)
    await session.idle()
    assert spoken(wire) == [] and len(llm.received) == 1 and "theek hai" in llm.received[0][0]["content"]
    await session.close()


async def test_a_request_heard_after_sam_spoke_is_answered():
    llm = FakeLlm([[LlmEvent(text="request")], [LlmEvent(text="हाँ, Mannat Dhaba अच्छा है।")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session._run_turn("aur koi dhaba", follow_up=True)
    await session.idle()
    assert "हाँ, Mannat Dhaba अच्छा है।" in spoken(wire)
    await session.close()


async def test_places_found_go_to_the_screen_and_a_tapped_one_starts_the_route():
    llm = FakeLlm([
        [LlmEvent(tool_calls=[ToolCall("c1", "search", {"what": "cafe"})])],
        *[[LlmEvent(text="Pass mein ek cafe hai.")]] * 4,    # the answer, and the search's own topic question
    ])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.99, "lng": 0.0, "speed_kmh": 0}')
    await session.handle_text('{"type": "debug.text", "text": "koi cafe batao"}')
    await session.idle()
    shown = next(f for f in wire.frames if isinstance(f, dict) and f["type"] == "places")
    assert shown["places"][0]["place_id"] == "h" and shown["places"][0]["lat"] == 1.0
    await session.handle_text('{"type": "place.chosen", "place_id": "h"}')
    await session.idle()
    nav = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "navigate"]
    assert nav and nav[-1]["destination"]["lat"] == 1.0
    assert "Hubli" in spoken(wire)[-1]                       # Sam says it, and knows it for the next question
    assert session.history[-1]["role"] == "assistant"
    await session.close()


async def test_a_tapped_place_sam_never_found_is_said_not_crashed():
    session, wire = make()
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "place.chosen", "place_id": "nowhere"}')
    await session.idle()
    assert "map" in spoken(wire)[-1] and not any(f.get("type") == "navigate" for f in wire.frames if isinstance(f, dict))
    await session.close()


# ---- WhatsApp to a contact from Sam's own number (Twilio) ------------------------------------------------------------

class SamsWhatsApp:
    reaches_contacts = True

    def __init__(self, fail=None):
        self.sent, self.fail = [], fail

    async def send(self, text, to=None):
        from sam.whatsapp import WhatsAppFailed
        if self.fail:
            raise WhatsAppFailed(self.fail)
        self.sent.append((to, text))


async def held_for_priya(session):
    from sam.adapters.base import ToolCall
    out = await session._tools.run(ToolCall(id="1", name="send_whatsapp",
                                            arguments={"to": "Priya", "text": "10 minute mein pahunch raha hoon"}))
    return out.phone.send_id


async def test_the_phone_answers_with_the_number_and_sams_whatsapp_sends_it_once():
    wa = SamsWhatsApp()
    session, wire = make(whatsapp=wa)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    send_id = await held_for_priya(session)
    for _ in range(2):                                     # a repeated reply sends nothing more
        await session.handle_text(json.dumps({"type": "whatsapp.to", "id": send_id, "number": "98765 00000"}))
    await session.idle()
    assert wa.sent == [("98765 00000", "10 minute mein pahunch raha hoon")]
    assert spoken(wire)[-1] == "Priya को WhatsApp पर भेज दिया।"
    await session.close()


async def test_someone_who_never_joined_gets_it_written_on_the_phone_and_sam_says_why():
    session, wire = make(whatsapp=SamsWhatsApp(fail="not_joined"))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    send_id = await held_for_priya(session)
    await session.handle_text(json.dumps({"type": "whatsapp.to", "id": send_id, "number": "98765 00000"}))
    await session.idle()
    tap = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action"]
    assert tap and tap[-1]["action"] == "whatsapp" and tap[-1]["who"] == "Priya" and not tap[-1].get("send_id")
    assert "join" in spoken(wire)[-1] and "Send" in spoken(wire)[-1]
    await session.close()


async def test_the_same_phone_action_asked_twice_in_one_turn_happens_once():
    # Evon sent one alarm 3 times in a row, which would set three alarms (2026-11-10)
    note = {"action": "note", "text": "hotel checkout 11 baje"}
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "phone", note), ToolCall("c2", "phone", dict(note))])],
                   [LlmEvent(tool_calls=[ToolCall("c3", "phone", note | {"text": "User wants: hotel checkout 11"})])],
                   [LlmEvent(text="Note kar liya.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "note kar lo hotel checkout 11 baje"}')
    await session.idle()
    sent = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action"]
    assert len(sent) == 1 and sent[0]["action"] == "note"
    await session.close()


async def test_a_note_asked_for_is_a_note_even_with_a_time_in_it():
    # "note kar lo … 11 baje" became an alarm (2026-11-10)
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "phone", {"action": "alarm", "time": "11:00",
                                                                     "text": "hotel checkout"})])],
                   [LlmEvent(text="Ho gaya.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "note kar lo hotel ka checkout 11 baje hai"}')
    await session.idle()
    sent = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action"]
    assert [s["action"] for s in sent] == ["note"] and "11" in sent[0]["text"]
    await session.close()


async def test_a_note_keeps_its_time():
    # "kal subah 6 baje Prem Mandir": the 6 o'clock went into the time field and out of the note (2026-11-10)
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "phone", {"action": "note", "time": "06:00",
                                                                     "text": "Prem Mandir jaana hai"})])],
                   [LlmEvent(text="Note kar liya.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "note kar lo kal subah 6 baje prem mandir jaana hai"}')
    await session.idle()
    sent = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action"]
    assert sent[0]["action"] == "note" and "06:00" in sent[0]["text"] and "Prem Mandir" in sent[0]["text"]
    await session.close()


async def test_a_note_followed_by_an_alarm_for_it_saves_one_note():
    # "note kar lo … 6 baje": a note, then an alarm for the same thing, made two notes (2026-11-10)
    llm = FakeLlm([[LlmEvent(tool_calls=[ToolCall("c1", "phone", {"action": "note", "text": "Prem Mandir"})])],
                   [LlmEvent(tool_calls=[ToolCall("c2", "phone", {"action": "alarm", "time": "06:00",
                                                                     "text": "Prem Mandir"})])],
                   [LlmEvent(text="Ho gaya.")]])
    session, wire = make(llm=llm)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "note kar lo kal 6 baje prem mandir"}')
    await session.idle()
    sent = [f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action"]
    assert [s["action"] for s in sent] == ["note"]
    await session.close()


async def test_with_a_voice_tap_each_spoken_line_is_kept_with_when_it_started(tmp_path, monkeypatch):
    # demo recordings: the emulator's screen recorder takes no sound (2026-11-10)
    monkeypatch.setenv("SAM_VOICE_TAP", str(tmp_path))
    session, wire = make()
    await session.speak("Namaste", Priority.ANSWER)
    await session.idle()
    kept = list(tmp_path.glob("*.wav"))
    assert len(kept) == 1 and kept[0].stat().st_size > 1000
    assert int(kept[0].name.split("-")[0]) > 1_700_000_000_000      # wall-clock ms the line started
    await session.close()
