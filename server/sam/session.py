import asyncio
import logging
import os
import re
import time
import uuid
import wave
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

from sam.adapters.base import ToolCall, LlmAdapter, SttAdapter, TtsAdapter
from sam.adapters.gnani import GnaniBudgetExceeded
from sam.hearing import follow_up_verdict, judge
from sam.modes import Mode, features
from sam.navigator import Navigator
from sam.persona import Journey, journey_note, system_prompt
from sam.protocol import (
    AudioEnd, Barge, BargeVerdict, Context, DebugText, ListenMore, ListenOpen, ErrorMsg, Latency, ModeChanged, Navigate, NowPlaying,
    Overheard, PhoneAction, PhoneResult, PlaceCard, PlaceChosen, Places, Priority, SetMode, Briefing, VoiceChanged, VoiceSet,
    DisplaySet, UtteranceText,
    SosRequest, Stop, Transcript, Trigger, TripEnd, TripStart, UtteranceEnd, UtteranceStart, Wake, WhatsAppTo,
    parse_phone_message,
)
from sam.endpointing import TurnEnd
from sam.geo import haversine_m
from sam.guardian import TURN_HOLD_S, MEAL_HI, Guardian, hours_said, is_no, is_yes, km_said, meal_time
from sam.pickups import Pickups, PickupWatch
from sam.taste import Taste
from sam.openreq import OpenRequest
from sam.hint import ToolHint, hint_note
from sam.speech import TurnTimer
from sam.swiggy import SwiggyFood
from sam.zomato import Zomato
from sam.store import Trip, TripStore
from sam.tools import ToolBox, asks_for_note, asks_for_reminder, asks_to_suit_up, going_to, speakable, spoken_minutes
from sam.towns import nearest_town
from sam.memory import FORGOT_ALL, Memory, NoMemory, forgets_everything
from sam.triplog import TripLog
from sam.references import Reference, casting_for
from sam.safety import DROWSY, DROWSY_HINT, SOS, is_drowsy, is_sos
from sam.speller import Speller, all_english
from sam.shopping import ShoppingLists
from sam.turn import DIDNT_HEAR, FILLERS, TOO_SLOW, TurnRunner, is_backchannel, is_hush, trim_history
from sam.visits import NEAR_M, STOPPED_KMH, VisitWatch, place_near
from sam.instamart import Instamart
from sam.voices import Cloner, Voice, VoicedTts, VoiceStore, voice_note, voices_note
from sam.weather import Weather
from sam.display import Display, needs_rendering
from sam.web_search import WebSearch
from sam.whatsapp import TwilioWhatsApp, WhatsApp, WhatsAppFailed

log = logging.getLogger(__name__)
REMINDER = "{name} बस {minutes} minute दूर है, वहाँ रुकना है।"
HOW_WAS_IT = "{name} कैसा लगा?"
SUGGESTION_TTL_S = 180.0    # an unasked line waits this long for a calm moment, then is dropped
BREAK_TTL_S = 600.0
OFFER_WINDOW_S = 60.0       # "haan" this soon after "add करूँ?" or "आ गए?" answers it
ANSWER_WINDOW_S = 60.0  # a reply this soon after "कैसा लगा?" is about that place
CONTINUE_WINDOW_S = 30.0
HOLD_WINDOW_S = 15.0
MAX_HELD_CHARS = 600   # a long monologue that keeps ending on "aur" gets answered anyway
MAX_LISTEN_S = 50.0  # the phone ends an utterance at 40 s (a 20 s cap cut long requests mid-sentence); a backstop

ANSWER_TTL_S = 30.0
RESUME_RETRY_S = 30.0
_LATENCY_REPORT = object()
_ANSWERED = object()         # an answer said outside a turn (the phone couldn't do something) is complete


# Something told for fun: Sam offers more, in fixed words, so the talk carries on without "Hey Sam". Asked in the
# prompt alone, Evon ended a joke with an offer 4 times in 9 (2026-10-21, convo eval carry_on).
_FUN = re.compile(r"(?i)joke|chutkul|चुटकुल|riddle|paheli|पहेली|kahani|kahaani|कहानी|story|shayari|शायरी|"
                  r"fun fact|interesting fact|मज़ेदार")
_MORE = re.compile(r"(?i)\b(aur|another|more|haan|han|ha|sunao|chalo|yes|ok)\b|और|हाँ|सुनाओ")
OFFER, OFFER_EN = "एक और सुनाऊँ?", "Want another one?"


def asks(line: str) -> bool:
    """Sam asked something and waits for the answer: the line ends in a question mark."""
    return line.rstrip().rstrip("\"'”’ ").endswith(("?", "？"))


ENGLISH_TURN = "They spoke English this time: answer in English."
OPEN_NOTE = ("A quick read of their words says they may want to do something without saying what kind. If the "
             "conversation doesn't already make it clear, ask them with ask_back; if it does, just do it.")


def phone_problem(msg: PhoneResult, english: bool = False) -> str:
    who = msg.who or "them"
    if msg.reason == "several":
        names = ", ".join(msg.choices)
        return f"There are {len(msg.choices)}: {names}. Which one?" if english else \
            f"{len(msg.choices)} नाम मिले: {names}। किसे {'call करूँ' if msg.action == 'call' else 'भेजूँ'}?"
    if msg.action == "play":    # the phone picked their music app, or the one they named (msg.app)
        named = msg.app
        lines = {
            "no_app": (f"{named} isn't on this phone." if named else "There's no music app on this phone.",
                       f"इस phone पर {named} नहीं है।" if named else "इस phone पर कोई music app नहीं है।"),
            "failed": (f"{named or 'The music app'} didn't play it: open it once, then ask again.",
                       f"{named or 'Music app'} में गाना नहीं चला: उसे एक बार खोलकर फिर बोलिए।"),
        }
        en, hi = lines.get(msg.reason, ("The phone couldn't do that.", "Phone से ये नहीं हो पाया।"))
        return en if english else hi
    app = "WhatsApp"
    lines = {
        "no_contact": (f"{who} isn't in your contacts.", f"Contacts में {who} नहीं मिला।"),
        "no_permission": ("I need permission for that: allow it in the Sam app.",
                          "इसके लिए permission चाहिए: Sam app में allow कर दीजिए।"),
        "no_app": ("There's no mail app on this phone.", "इस phone पर कोई mail app नहीं है।") if msg.action == "email"
                  else (f"{app} isn't on this phone.", f"इस phone पर {app} नहीं है।"),
        "failed": ("The phone couldn't do that.", "Phone से ये नहीं हो पाया।"),
    }
    en, hi = lines[msg.reason]
    return en if english else hi


class Session:
    """One phone connection. Holds only in-memory turn state; the trip lives in the TripStore."""

    def __init__(self, send_text: Callable[[str], Awaitable[None]], send_bytes: Callable[[bytes], Awaitable[None]],
                 *, stt: SttAdapter, llm: LlmAdapter, tts: TtsAdapter, store: TripStore, navigator: Navigator,
                 clock: Callable[[], float] = time.time, now: Callable[[], datetime] = datetime.now,
                 stt_timeout: float = 20.0, turn_timeout: float = 15.0, search: WebSearch | None = None,
                 memory: Memory | None = None, triplog: TripLog | None = None, food: SwiggyFood | None = None,
                 turn_end: TurnEnd | None = None, hint: ToolHint | None = None, open_request: OpenRequest | None = None,
                 turn_llm: LlmAdapter | None = None, early_lookups: bool = False, whatsapp: WhatsApp | TwilioWhatsApp | None = None, telegram=None,
                 voices: VoiceStore | None = None, cloner: Cloner | None = None, weather: Weather | None = None,
                 shopping: ShoppingLists | None = None, taste: Taste | None = None,
                 pickups: Pickups | None = None, guardian_scale: float = 1.0, meals: Zomato | None = None):
        self._send_text, self._send_bytes = send_text, send_bytes
        self._voices = voices
        self._voiced = VoicedTts(tts, cloner if voices else None)   # Sam's own voice, or one they added
        self._stt, self._llm, self._tts, self._store, self._nav = stt, llm, self._voiced, store, navigator
        self._clock, self._now = clock, now
        self._stt_timeout, self._turn_timeout = stt_timeout, turn_timeout
        self.trip: Trip | None = None
        self.mode = Mode.SIMPLE
        self.history: list[dict] = []
        self.timer = TurnTimer()
        self._memory = memory or NoMemory()
        self._remembering: asyncio.Task | None = None
        self._visits = VisitWatch(clock=clock)
        self._guardian = Guardian(clock=clock, now=now, scale=guardian_scale)   # when Sam may speak unasked; when a break is due
        self._taste, self._pickups = taste, pickups
        self._pickup_watch = PickupWatch(clock=clock)
        self.companions: list[str] = []                    # who joined, by the driver's yes at a pickup
        self._offer: tuple[str, float] | None = None       # (place_id, when) after "… add करूँ?"
        self._asked_pickup: tuple[str, float] | None = None   # (person, when) after "Priya आ गए?"
        self._suggesting: set[asyncio.Task] = set()
        self._asked_about: tuple[str, float] | None = None   # (place, when) after "कैसा लगा?"
        self._unanswered: tuple[str, float] | None = None     # a request Sam hasn't answered yet, and when
        self._held: tuple[str, float] | None = None           # a request that paused on "toh", "aur", "jahan"…
        self._turn_end = turn_end or TurnEnd(None)
        self._english = False      # the last request was in English: what Sam says on its own follows it
        self._fun = False          # the last answer was told for fun: "haan ek aur" asks for more of it
        self._hint = hint or ToolHint(None, "")
        self._open_request = open_request or OpenRequest(None)
        self._overhearing: asyncio.Task | None = None
        self._barging: asyncio.Task | None = None
        self._triplog = triplog
        self._whatsapp = whatsapp
        self._tools = ToolBox(navigator, search, memory=self._memory, food=food, llm=llm, now=now, whatsapp=whatsapp, telegram=telegram,
                              user=lambda: self.trip.user_id if self.trip else "", weather=weather,
                              voices=lambda: [v.name for v in self._voice_list()], shopping=shopping,
                              pickups=pickups, taste=taste,
                              groceries=Instamart(food) if isinstance(food, SwiggyFood) else None, meals=meals)
        self._watching: asyncio.Task | None = None
        self._songs: list[tuple[str, bool]] = []      # recent songs, newest first, and whether the newest still plays
        # the turn itself may think (turn_llm); the quick side calls (spelling, search topic, barge-in) never do
        self._runner = TurnRunner(turn_llm or llm, self._tools, self.timer, speller=Speller(llm),
                                  early=llm if turn_llm and early_lookups else None)   # lookups start while it thinks
        self._audio: asyncio.Queue | None = None
        self._audio_bytes = 0
        self._stt_deadline: asyncio.Timeout | None = None
        self._turn: asyncio.Task | None = None
        self._resume: asyncio.Task | None = None
        self._last_resume_at = float("-inf")
        self._speech: asyncio.Queue = asyncio.Queue()
        self._last_line: tuple[str, str] | None = None     # (utterance id, text) last said, for ListenOpen
        self._epoch = 0  # bumped when the user starts a new turn; the utterance being spoken stops
        self.display = "spoken"            # the language the driver reads Sam's words in (the phone says which)
        self._display = Display(llm)
        self._rendering: set[asyncio.Task] = set()
        self._speaker = asyncio.create_task(self._speaker_loop())

    # ---- inbound -------------------------------------------------------------

    async def handle_text(self, raw: str) -> None:
        try:
            msg = parse_phone_message(raw)
        except ValidationError:
            await self._send(ErrorMsg(message="bad_message"))
            return
        if isinstance(msg, TripStart):
            await self._on_trip_start(msg)
        elif self.trip is None:
            await self._send(ErrorMsg(message="send trip.start first"))
        elif isinstance(msg, Wake):
            log.info("wake: listening")
            self._audio_bytes = 0
            self._audio = asyncio.Queue()
            self._start_turn(self._listen(self._audio, follow_up=msg.follow_up))
        elif isinstance(msg, Stop):
            log.info("stopped by the user")
            self._hush()
        elif isinstance(msg, Barge):
            self._on_barge()
        elif isinstance(msg, Trigger):
            self._on_trigger(msg)
        elif isinstance(msg, AudioEnd):
            log.info("end of speech after %.1f s of audio", self._audio_bytes / 32000)
            if self._audio is not None:
                self.timer.start()
                self._audio.put_nowait(None)
                self._audio = None
                if self._stt_deadline is not None:
                    self._stt_deadline.reschedule(asyncio.get_running_loop().time() + self._stt_timeout)
        elif isinstance(msg, DebugText):
            self.timer.start()
            self._start_turn(self._run_turn(msg.text))
        elif isinstance(msg, Context):
            self._on_context(msg)
            self._guardian.update(msg.speed_kmh, msg.heading)
            await self._look_after_the_drive(msg)
            for name, minutes in self._tools.due_reminders():
                self._log("reminder_fired", place=name)
                await self.speak(REMINDER.format(name=name, minutes=minutes), Priority.ANSWER)
            if visit := self._visits.update((msg.lat, msg.lng), msg.speed_kmh, self._nav.known_places()):
                await self._on_visit(*visit)
            if self._tools.watching and (self._watching is None or self._watching.done()):
                self._watching = asyncio.create_task(self._tools.check_watches())
        elif isinstance(msg, NowPlaying):
            self._on_song(msg)
        elif isinstance(msg, PhoneResult):
            await self._on_phone_result(msg)
        elif isinstance(msg, PlaceChosen):
            await self._on_place_chosen(msg.place_id)
        elif isinstance(msg, WhatsAppTo):
            await self._whatsapp_to(msg)
        elif isinstance(msg, SetMode):
            await self.mode_changed(msg.mode)
        elif isinstance(msg, VoiceSet):
            await self.voice_changed(msg.name or "")
        elif isinstance(msg, DisplaySet):
            self.display = msg.display
        elif isinstance(msg, TripEnd):
            self._log("trip_ended")
            await self._store.end_trip(self.trip.id)
            self.trip = None

    async def handle_audio(self, chunk: bytes) -> None:
        if self._audio is not None:
            self._audio_bytes += len(chunk)
            self._audio.put_nowait(chunk)  # streamed to STT, never stored

    def _log(self, event: str, **details) -> None:
        """Trip events only (never what was said) to the tamper-evident trip log, if one is configured."""
        if self._triplog and self.trip:
            try:
                self._triplog.record(self.trip.user_id, event, **details)
            except Exception:
                log.exception("trip log write failed")

    async def _on_trip_start(self, msg: TripStart) -> None:
        self.trip = await self._store.open_trip(msg.user_id, msg.mode, msg.destination)
        self.display = msg.display
        self._log("trip_started", mode=self.trip.mode.value)
        self.mode = self.trip.mode
        await self._send(ModeChanged(mode=self.mode))
        if self._voice_list():                           # the voice they last chose, and what they can pick from
            await self.voice_changed(self._voices.selected(msg.user_id) or "")

    def _on_context(self, msg: Context) -> None:
        self._nav.update_position((msg.lat, msg.lng), msg.speed_kmh)
        if (self.trip.destination and self._nav.route is None
                and (self._resume is None or self._resume.done())
                and self._clock() - self._last_resume_at >= RESUME_RETRY_S):
            self._last_resume_at = self._clock()
            self._resume = asyncio.create_task(self._resume_route(self.trip.destination))

    async def _resume_route(self, destination: str) -> None:
        try:
            await self._nav.start(destination)
        except Exception:
            log.exception("could not rebuild route to %s", destination)
            return
        # the phone shows it too: a restarted app showed no route while the server thought it was on one, so "X ja
        # raha hoon" never routed again (2026-11-09)
        await self._send(self._tools._navigate())

    async def _on_visit(self, kind: str, place) -> None:
        """Learnt by watching, with nobody telling Sam: a stop at a place it found is remembered, and on
        driving off Sam asks once how it was (Trip mode only: Simple answers only, Date stays near-silent)."""
        if kind == "arrived":
            self._log("stop_visited")
            to = f" on the way to {self._nav.route.label}" if self._nav.route else ""
            self._remembering = asyncio.create_task(self._memory.note(self.trip.user_id, f"Stopped at {place.name}{to}"))
        elif self.mode is Mode.TRIP:
            self._asked_about = (place.name, self._clock())
            self._suggest(HOW_WAS_IT.format(name=speakable(place.name)))

    # ---- Guardian: what Sam says unasked ---------------------------------------

    def _suggest(self, text: str, ttl: float = SUGGESTION_TTL_S, then: Callable[[], None] | None = None,
                 history: bool = False) -> None:
        """An unasked line waits for a calm moment (spec §6.4): not above 90 km/h, not in a turn, not over a
        conversation, not a minute after the last line. Dropped once stale: the café is behind them by then."""
        async def wait_and_say():
            deadline = self._clock() + ttl
            while self._clock() < deadline:
                busy = (self._turn and not self._turn.done()) or self._audio is not None or not self._speech.empty()
                if self._guardian.calm() and not busy:
                    if then:
                        then()
                    if history:
                        self.history = trim_history(self.history + [{"role": "assistant", "content": text}])
                    await self.speak(text, Priority.SUGGESTION)
                    await self._speech.put(_ANSWERED)    # a question ("add करूँ?") takes the reply without "Hey Sam"
                    return
                await asyncio.sleep(1.0)
            log.info("suggestion dropped: no calm moment in %.0f s", ttl)
        task = asyncio.create_task(wait_and_say())
        self._suggesting.add(task)
        task.add_done_callback(self._suggesting.discard)

    async def _look_after_the_drive(self, msg: Context) -> None:
        """Each GPS fix: a friend's pickup, a break after hours at the wheel, a stop at meal time (Trip mode)."""
        if self._pickups and self.trip:
            if who := self._pickup_watch.update((msg.lat, msg.lng), msg.speed_kmh, self._pickups.all(self.trip.user_id)):
                self._asked_pickup = (who, self._clock())
                self._suggest(f"{who} joined?" if self._english else f"{who} आ गए?")
        if self._suggesting:
            return                                       # one unasked line at a time
        if self._guardian.break_due():
            self._guardian.nudged()
            self._spawn_offer(self._break_nudge())
        elif self.mode is Mode.TRIP and self._on_route() and self._guardian.offer_due() and meal_time(self._now()):
            self._guardian.offered()
            self._spawn_offer(self._meal_offer())

    def _on_route(self) -> bool:
        return self._nav.route is not None and not self._nav.arrived and self._nav.position is not None

    def _spawn_offer(self, coro: Coroutine) -> None:
        task = asyncio.create_task(coro)
        self._suggesting.add(task)
        task.add_done_callback(self._suggesting.discard)

    async def _stop_ahead(self, category: str, query: str | None = None) -> "PlaceAhead | None":
        """A place to stop a few km ahead: far enough to slow down for, near enough to matter."""
        if not self._on_route():
            return None
        try:
            ahead = await self._nav.find_ahead(category, query, limit=8)
        except Exception as e:
            log.info("no stop looked up: %s", e.__class__.__name__)
            return None
        ahead = [a for a in ahead if 2 <= a.km_ahead <= 30 and a.place.open_now is not False]
        good = [a for a in ahead if (a.place.rating or 0) >= 4.0]
        return (good or ahead or [None])[0]

    async def _offer_stop(self, hit, line: str) -> None:
        name = hit.place.name.split(" | ")[0].strip() or hit.place.name
        await self.show(Places(title=name, places=[PlaceCard(
            place_id=hit.place.id, name=name, lat=hit.place.location[0], lng=hit.place.location[1],
            rating=hit.place.rating, area=hit.place.address, open_now=hit.place.open_now, km=hit.km_ahead)]))
        self._suggest(line, then=lambda: setattr(self, "_offer", (hit.place.id, self._clock())), history=True)

    async def _break_nudge(self) -> None:
        """Fatigue (spec §6.4): after two hours at the wheel (ninety minutes at night), a concrete stop ahead."""
        minutes, en = self._guardian.driving_minutes, self._english
        self._log("break_nudge", minutes=minutes)
        hit = await self._stop_ahead("coffee") or await self._stop_ahead("food")
        if hit is None:
            line = (f"You've been driving {hours_said(minutes, True)}: take a short break at the next good place."
                    if en else f"{hours_said(minutes)} से drive कर रहे हैं, अगली अच्छी जगह पर थोड़ा break ले लीजिए।")
            self._suggest(line, ttl=BREAK_TTL_S)
            return
        name, km = speakable(hit.place.name.split(" | ")[0]), km_said(hit.km_ahead)
        line = (f"You've been driving {hours_said(minutes, True)}. {name} is {km} km ahead: shall I add a break there?"
                if en else f"{hours_said(minutes)} से drive कर रहे हैं। {name} {km} km आगे है, वहाँ break add करूँ?")
        await self._offer_stop(hit, line)

    async def _meal_offer(self) -> None:
        """Trip mode (spec §6.4): around a meal or chai time, one good place on the road ahead, offered once."""
        meal, category = meal_time(self._now())
        hit = await self._stop_ahead(category, None if category == "coffee" else meal)
        if hit is None:
            return
        self._log("stop_offered", kind=meal)
        name, km = speakable(hit.place.name.split(" | ")[0]), km_said(hit.km_ahead)
        rating = f", rated {hit.place.rating:g}" if hit.place.rating else ""
        rating_hi = f", rating {hit.place.rating:g}" if hit.place.rating else ""
        line = (f"It's almost {meal} time: {name} is {km} km ahead{rating}. Shall I add it as a stop?" if self._english
                else f"{MEAL_HI[meal]} का time हो रहा है: {name} {km} km आगे है{rating_hi}। Stop add करूँ?")
        await self._offer_stop(hit, line)

    async def _answer_offer(self, text: str) -> bool:
        """"haan" to "… add करूँ?" or "Priya आ गए?": done in fixed steps, no Evon turn. Anything else is a request."""
        now = self._clock()
        offer, self._offer = self._offer, None
        pickup, self._asked_pickup = self._asked_pickup, None
        if offer and now - offer[1] <= OFFER_WINDOW_S and (is_yes(text) or is_no(text)):
            if is_no(text):
                await self.speak("Okay." if self._english else "ठीक है।", Priority.ANSWER)
                return True
            out = await self._tools.run(ToolCall(id="offer", name="add_stop", arguments={"place_id": offer[0]}))
            if out.navigate is None:
                return False
            await self.navigate(out.navigate)
            name = speakable(out.result.get("added", ""))
            await self.speak(f"Added {name} as a stop." if self._english else f"{name} stop में add कर दिया।",
                             Priority.ANSWER)
            return True
        if pickup and now - pickup[1] <= OFFER_WINDOW_S and (is_yes(text) or is_no(text)):
            if is_no(text):
                await self.speak("Okay." if self._english else "ठीक है।", Priority.ANSWER)
                return True
            await self._picked_up(pickup[0])
            return True
        return False

    async def _picked_up(self, who: str) -> None:
        """v2 §7: they joined. Trip mode, and the songs the two of them played together, in Spotify."""
        if who not in self.companions:
            self.companions.append(who)
        self._log("pickup", companions=len(self.companions))
        await self.mode_changed(Mode.TRIP)
        songs = self._taste.together(self.trip.user_id, who) if self._taste and self.trip else []
        if songs:
            await self.phone(PhoneAction(action="play", query=songs[0], app="Spotify"))
            line = (f"Trip mode on! Playing what you two listen to: {songs[0]}." if self._english
                    else f"Trip mode on! आप दोनों वाले गाने चला रही हूँ: {songs[0]}।")
        else:
            line = (f"Trip mode on! I'll remember the songs you play with {who}." if self._english
                    else f"Trip mode on! {who} के साथ जो गाने बजेंगे, वो मैं याद रखूँगी।")
        await self.speak(line, Priority.ANSWER)

    # ---- turns ---------------------------------------------------------------

    def _start_turn(self, coro: Coroutine) -> None:
        self._hush()                      # a new wake interrupts the old turn
        self._turn = asyncio.create_task(coro)

    def _hush(self) -> None:
        self._epoch += 1                  # the user is talking: Sam stops mid-sentence
        if self._turn and not self._turn.done():
            self._turn.cancel()
        while not self._speech.empty():   # and nothing it queued is said afterwards
            self._speech.get_nowait()
            self._speech.task_done()

    async def _transcribe(self, queue: asyncio.Queue) -> str:
        head: list[bytes] = []

        async def chunks() -> AsyncIterator[bytes]:
            for chunk in head:
                yield chunk
            while (chunk := await queue.get()) is not None:
                yield chunk

        # the user may talk as long as the phone allows; the timeout starts once they stop (audio.end)
        try:
            async with asyncio.timeout(self._stt_timeout + MAX_LISTEN_S) as deadline:
                self._stt_deadline = deadline
                if self._audio is not queue:             # audio.end already arrived
                    deadline.reschedule(asyncio.get_running_loop().time() + self._stt_timeout)
                if self._held is not None:               # waiting for the rest of a request: silence costs no call
                    if (first := await queue.get()) is None:
                        return ""
                    head.append(first)
                return await self._stt.transcribe(chunks())
        finally:
            self._stt_deadline = None                    # a finished timer must never be moved by the next audio.end

    async def _listen(self, queue: asyncio.Queue, follow_up: bool = False) -> None:
        try:
            text = await self._transcribe(queue)
        except GnaniBudgetExceeded:
            log.warning("speech-to-text skipped: Gnani daily limit reached")
            await self._send(ErrorMsg(message="Sam's daily speech limit is used up; it resets at midnight."))
            await self._speech.put(_LATENCY_REPORT)
            return
        except Exception:
            log.exception("speech-to-text failed")
            await self.speak(DIDNT_HEAR, Priority.ANSWER)
            await self._speech.put(_LATENCY_REPORT)
            return
        self.timer.mark("stt_final")
        held, self._held = self._held, None
        said_more = bool(text.strip())
        if held and self._clock() - held[1] <= HOLD_WINDOW_S:
            text = f"{held[0]} {text}".strip()             # the rest of a request that paused mid-thought
        if not text.strip():
            return
        await self._show_heard(text)
        if said_more and len(text) < MAX_HELD_CHARS and await self._turn_end.unfinished(text):
            log.info("request paused mid-thought: listening for the rest")
            self._held = (text, self._clock())
            await self._send(ListenMore())
            return
        await self._run_turn(text, follow_up=follow_up)

    def _on_barge(self) -> None:
        """Talking over Sam: the phone has paused him; hear it out, then resume or stop. Nothing is cut yet."""
        if self._audio is not None:
            return
        log.info("barge: listening")
        self._audio_bytes = 0
        self._audio = asyncio.Queue()
        self._barging = asyncio.create_task(self._barge(self._audio))

    async def _barge(self, queue: asyncio.Queue) -> None:
        try:
            text = await self._transcribe(queue)
        except Exception as e:
            log.warning("barge not transcribed: %s", e.__class__.__name__)
            text = ""
        if not text.strip() or is_backchannel(text):
            log.info("barge: backchannel, Sam carries on")
            await self._send(BargeVerdict(verdict="resume"))
            return
        await self._show_heard(text)                      # they talked over Sam: show it was heard
        if is_hush(text):
            log.info("barge: stop")
            await self._send(BargeVerdict(verdict="stop"))
            self._hush()
            return
        await self._send(BargeVerdict(verdict="replace"))
        log.info("barge: a new request")
        self.timer.start()
        self._start_turn(self._run_turn(text))

    def _on_trigger(self, msg: Trigger) -> None:
        # the phone sends these only in Trip/Date mode while nobody is talking to Sam; this is the backstop
        if not features(self.mode).trigger_phrases or self._audio is not None:
            log.info("overheard line dropped (%s mode, listening: %s)", self.mode.value, self._audio is not None)
            return                                       # its audio is dropped too: nothing is listening
        log.info("overheard a possible %s: listening", msg.kind)
        self._audio_bytes = 0
        self._audio = asyncio.Queue()
        self._overhearing = asyncio.create_task(self._overhear(self._audio))

    async def _overhear(self, queue: asyncio.Queue) -> None:
        try:
            text = await self._transcribe(queue)
        except Exception as e:                           # nobody asked, so a failure is never apologised for
            log.warning("overheard line not transcribed: %s", e.__class__.__name__)
            return
        if not text.strip():
            return
        verdict = await judge(self._llm, text)
        if verdict == "act" and (self.mode is not Mode.TRIP or (self._turn and not self._turn.done())):
            verdict = "remember"                         # Date mode never speaks up; nor does Sam talk over himself
        log.info("overheard line: %s", verdict)
        await self._send(Overheard(text=text, verdict=verdict))
        if verdict == "remember":                        # Memory keeps only lasting trip facts; the rest is dropped
            self._remembering = asyncio.create_task(self._memory.remember(self.trip.user_id, text))
        elif verdict == "act":                           # answered as if they had asked
            self.timer.start()
            self._start_turn(self._run_turn(text))

    async def _run_turn(self, text: str, follow_up: bool = False) -> None:
        # Talking on before Sam has answered (a pause ended the request, or they talked over "हम्म…") continues
        # the same request: the second half alone ("aur sunset achha dikhe") loses the question.
        if self._unanswered and self._clock() - self._unanswered[1] <= CONTINUE_WINDOW_S:
            text = f"{self._unanswered[0]} {text}"
        self._unanswered = (text, self._clock())
        if is_sos(text):
            await self._sos()
            await self._speech.put(_LATENCY_REPORT)
            return
        if (self._offer or self._asked_pickup) and await self._answer_offer(text):
            self._unanswered = None
            await self._speech.put(_LATENCY_REPORT)
            return
        if is_hush(text):                                # "bas karo" over Sam: he already stopped
            log.info("hushed")
            await self._speech.put(_LATENCY_REPORT)
            return
        if forgets_everything(text):
            await self._forget_all()
            await self._speech.put(_LATENCY_REPORT)
            return
        try:
            system, context = system_prompt(), journey_note(self.mode, self._now(), self._journey())
            if is_drowsy(text):
                self._log("safety_alert", kind="drowsy")
                await self.speak(DROWSY, Priority.ANSWER)   # fixed words, never left to the model
                context = f"{context}\n{DROWSY_HINT}"
            # Memories stay out of this call: it picks the tool and writes the search. A memory that bears on that
            # search is folded in afterwards (ToolBox._tailored), and one their words point to ("pichli baar wala
            # dhaba") is asked for with what_i_remember. With memories in view, searches were tailored less (67% vs
            # 75%) and the tool was picked no better (94% both; 2026-10-15, three sets of 248 requests, mem_eval6).
            hint, is_open, verdict = await asyncio.gather(
                self._hint.guess(text), self._open_request.is_open(text), self._follow_up(text, follow_up))
            self.timer.mark("hint")
            if verdict != "answer":          # "theek hai", "thanks", talk to someone else: Sam stays quiet
                log.info("follow-up %s: no reply", verdict)
                self._unanswered = None
                await self._speech.put(_LATENCY_REPORT)
                return
            if hint:                                     # Laya's quick read: a suggestion, Evon decides
                context += "\n" + hint_note(hint)
            self._english = all_english(text)
            if self._english:   # the persona's "reply in English" lost to its Hinglish examples half the time
                context += "\n" + ENGLISH_TURN
            taste = self._taste.note(self.trip.user_id, self._now()) if self._taste else None
            together = f"In the car with them: {', '.join(self.companions)}." if self.companions else None
            for note in (voices_note(self._voice_list(), self._voiced.voice), voice_note(self._voiced.voice),
                         taste, together):
                if note:
                    context += "\n" + note
            async with asyncio.timeout(self._turn_timeout):
                # a reminder request: Evon must set it first, or it plans the route and then just promises it
                force = "remind_before_stop" if asks_for_reminder(text) else None   # a promise: never left to chance
                force = "phone" if not force and asks_for_note(text) else force   # a note asked for is kept
                force = "suit_up" if asks_to_suit_up(text) else force       # the briefing is the demo: always it
                # A read of the words alone, so advice, not an order: forced, "awesome chalo yahi chalte hain" after
                # Le Petit Chef was asked about a Vrindavan homestay (2026-10-17). Evon, thinking with the whole
                # conversation, decides.
                if is_open and not force:
                    log.info("open request: suggested asking back")
                    context += "\n" + OPEN_NOTE
                self._tools.said_minutes = spoken_minutes(text) if force == "remind_before_stop" else None
                self._tools.said_destination = going_to(text)
                self._tools.said_text = text      # places they name, and stops they ask for, come from their words
                new = await self._runner.run(system, trim_history(self.history), text, self, context=context,
                                             force_tool=force)
            reply = new[-1].get("content", "") if new[-1]["role"] == "assistant" else ""
            fun = bool(_FUN.search(text) or (self._fun and _MORE.search(text)))
            if fun and not asks(reply):     # also after a famous line played for it, which leaves no reply text
                offer = OFFER_EN if self._english else OFFER
                await self.speak(offer, Priority.ANSWER)
                new = new[:-1] + [{**new[-1], "content": f"{reply} {offer}"}] if reply else \
                    new + [{"role": "assistant", "content": offer}]
            self._fun = fun
            self.history = trim_history(self.history + new)
            self._unanswered = None
            if reply:   # learned in the background; never holds up the answer
                self._remembering = asyncio.create_task(self._memory.remember(self.trip.user_id, self._about(text)))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("turn failed")
            await self.speak(TOO_SLOW, Priority.ANSWER)
        await self._speech.put(_LATENCY_REPORT)

    async def _follow_up(self, text: str, follow_up: bool) -> str:
        if not follow_up:
            return "answer"
        last = next((m.get("content") or "" for m in reversed(self.history)
                     if m["role"] == "assistant" and m.get("content")), "")
        return await follow_up_verdict(self._llm, last, text)

    async def _sos(self) -> None:
        """A spoken SOS: the phone starts its countdown at once, then Sam says what happens next. No LLM turn."""
        self._log("safety_alert", kind="sos")
        await self._send(SosRequest())
        await self.speak(SOS, Priority.SAFETY)

    async def _forget_all(self) -> None:
        """Fixed phrase, no LLM turn: memory and this trip's conversation go, and nothing learning is left running."""
        if self._remembering and not self._remembering.done():
            self._remembering.cancel()                   # or a fact still being saved lands after the wipe
        self.history = []
        await self._memory.forget(self.trip.user_id)
        self._log("memory_forgotten")
        await self.speak(FORGOT_ALL, Priority.ANSWER)

    def _about(self, text: str) -> str:
        """"bahut achhi thi" means nothing to memory on its own; right after "कैसा लगा?" it is about that place."""
        asked, self._asked_about = self._asked_about, None
        if asked and self._clock() - asked[1] <= ANSWER_WINDOW_S:
            return f"About {asked[0]}: {text}"
        return text

    async def _on_phone_result(self, msg: PhoneResult) -> None:
        """The phone couldn't do it as asked. Said in Sam's voice and kept in the conversation, so "Rahul Sharma
        wala" after "do Rahul hain" calls the right one."""
        line = phone_problem(msg, english=self._english)
        log.info("phone %s: %s", msg.action, msg.reason)
        self.history = trim_history(self.history + [{"role": "assistant", "content": line}])
        await self.speak(line, Priority.ANSWER)
        await self._speech.put(_ANSWERED)              # "किसे call करूँ?": the name is the reply, no "Hey Sam"

    async def _whatsapp_to(self, msg: WhatsAppTo) -> None:
        """The contact's number for a held WhatsApp message: sent from Sam's WhatsApp, or, if it can't reach them (they
        never joined Sam's number), written on the phone for a tap on Send. Sam says which."""
        held = self._tools.take_whatsapp(msg.id)
        if held is None or self._whatsapp is None:
            return
        text, who = held
        try:
            await self._whatsapp.send(text, to=msg.number)
            log.info("whatsapp sent to a contact")
            en, hi = f"Sent it to {who} on WhatsApp.", f"{who} को WhatsApp पर भेज दिया।"
        except WhatsAppFailed as e:
            log.info("whatsapp to a contact failed: %s", e.reason)
            await self._send(PhoneAction(action="whatsapp", who=who, text=text))
            if e.reason in ("not_joined", "window_closed"):
                en = (f"{who} hasn't joined Sam's WhatsApp yet, so it's written in your WhatsApp: open the "
                      f"notification and tap Send.")
                hi = (f"{who} ने Sam का WhatsApp अभी join नहीं किया है, इसलिए message आपके WhatsApp में तैयार है: "
                      f"notification खोलकर Send दबा दीजिए।")
            else:
                en = f"Sam's WhatsApp couldn't send it, so it's written in yours: open the notification and tap Send."
                hi = "Sam के WhatsApp से नहीं गया, message आपके WhatsApp में तैयार है: notification खोलकर Send दबा दीजिए।"
        line = en if self._english else hi
        self.history = trim_history(self.history + [{"role": "assistant", "content": line}])
        await self.speak(line, Priority.ANSWER)

    def _on_song(self, msg: NowPlaying) -> None:
        song = f'"{msg.title}"' + (f" by {msg.artist}" if msg.artist else "") + (f" ({msg.app})" if msg.app else "")
        if not msg.title:
            if self._songs:
                self._songs[0] = (self._songs[0][0], False)    # paused or stopped
            return
        self._songs = [(song, msg.playing)] + [(s, False) for s, _ in self._songs if s != song][:2]
        if msg.playing and self._taste and self.trip:     # learnt for next time: what plays, when, where, with whom
            pos = self._nav.position
            here = place_near(pos, self._nav.known_places()) if pos else None
            name = here.name if here else None
            route = self._nav.route        # arrived where they drove to ("Red Fort"): that place, by its own name
            if pos and not name and route and haversine_m(pos, route.destination) <= NEAR_M:
                name = route.label
            try:
                self._taste.record(self.trip.user_id, msg.title, msg.artist, self.trip.id, self._now(),
                                   tuple(self.companions), at=pos, town=nearest_town(*pos) if pos else None,
                                   place=name, stopped=bool(pos) and self._nav.speed_kmh <= STOPPED_KMH)
            except OSError:
                log.exception("song not kept")

    def _music(self) -> tuple[str, ...]:
        """What is playing and what played before: the mood of the drive, from the songs themselves."""
        if not self._songs:
            return ()
        (newest, playing), earlier = self._songs[0], [s for s, _ in self._songs[1:]]
        lines = [f"playing {newest}" if playing else f"nothing playing now; last was {newest}"]
        if earlier:
            lines.append("before that " + ", ".join(earlier))
        return tuple(lines)

    def _journey(self) -> Journey:
        pos = self._nav.position
        town = nearest_town(*pos) if pos else None
        moving, parked, music = self._nav.speed_kmh >= 5, self._nav.parked_minutes, self._music()
        if self._nav.route is None or pos is None:
            return Journey(town, moving=moving, parked_minutes=parked, music=music)
        s = self._nav.status()
        return Journey(town, s["destination"], s["remaining_km"], s["eta_minutes"], moving=moving,
                       arrived=self._nav.arrived, stops=tuple(s["stops"]), parked_minutes=parked, music=music)

    # ---- TurnSink ------------------------------------------------------------

    async def speak(self, text: str, priority: Priority) -> None:
        if text not in FILLERS:                          # a real answer has started: the request is answered
            self._unanswered = None
        self._voiced.prepare(text)                       # a cloned voice takes 2-3 s: start it while the last plays
        await self._speech.put((text, priority, None))

    async def quote(self, ref: Reference) -> None:
        voice, language, speed = casting_for(ref)
        await self._speech.put((ref.line, Priority.ANSWER, {"voice": voice, "language": language, "speed": speed}))

    async def phone(self, action: PhoneAction) -> None:
        self._log("phone_action", action=action.action)
        await self._send(action)

    async def _on_place_chosen(self, place_id: str) -> None:
        """Tapped on the screen: the route starts here, so Sam knows where they're going, as if they had said it."""
        out = await self._tools.run(ToolCall(id="screen", name="start_navigation", arguments={"place_id": place_id}))
        if out.navigate is None:
            line = "That place isn't on the map any more." if self._english else "ये जगह अब map पर नहीं मिल रही।"
        else:
            await self.navigate(out.navigate)
            line = (out.say_en if self._english else out.say) or out.navigate.destination.label
        self.history += [{"role": "user", "content": f"(tapped {out.result.get('destination', place_id)} on the "
                                                     f"car screen)"}, {"role": "assistant", "content": line}]
        await self.speak(line, Priority.ANSWER)

    async def show(self, places: Places) -> None:
        await self._send(places)

    async def brief(self, briefing: Briefing) -> None:
        await self._send(briefing)

    def _voice_list(self) -> list[Voice]:
        if self._voices is None or self.trip is None:
            return []
        return self._voices.list(self.trip.user_id)

    async def voice_changed(self, name: str) -> None:
        """Said ("Papa ki awaaz mein bolo") or picked on the car screen: "" is Sam's own voice. Kept for next time."""
        voices = self._voice_list()
        voice = next((v for v in voices if v.name.casefold() == name.strip().casefold()), None) if name else None
        self._voiced.use(voice)
        if self._voices and self.trip:
            self._voices.select(self.trip.user_id, voice.name if voice else None)
        log.info("speaking as %s", voice.name if voice else "Sam")
        await self._send(VoiceChanged(name=voice.name if voice else None, voices=[v.name for v in voices]))

    async def navigate(self, action: Navigate) -> None:
        self._log("destination_set", destination=action.destination.label, stops=len(action.waypoints))
        await self._send(action)
        if self.trip:
            await self._store.set_destination(self.trip.id, action.destination.label)

    async def mode_changed(self, mode: Mode) -> None:
        self.mode = mode
        if self.trip:
            await self._store.set_mode(self.trip.id, mode)
        await self._send(ModeChanged(mode=mode))

    # ---- outbound ------------------------------------------------------------

    async def _speaker_loop(self) -> None:
        while True:
            item = await self._speech.get()
            try:
                if item is _LATENCY_REPORT or item is _ANSWERED:
                    # the answer is all said: a question carries the conversation on, since saying "Hey Sam" again
                    # just to answer it was a chore (2026-10-21). Only its last line counts: a joke asks things too.
                    last, self._last_line = self._last_line, None
                    if last and asks(last[1]):
                        await self._send(ListenOpen(id=last[0]))
                    if item is _ANSWERED:
                        continue
                    if self.timer.marks:
                        log.info("turn latency ms: %s", self.timer.marks)
                        await self._send(Latency(stages=dict(self.timer.marks)))
                    continue
                text, priority, cast = item
                if priority is Priority.ANSWER and self._guardian.turning:   # the road first, then the answer
                    held_until = self._clock() + TURN_HOLD_S
                    while self._guardian.turning and self._clock() < held_until:
                        await asyncio.sleep(0.5)
                self._guardian.spoke()
                uid = uuid.uuid4().hex[:8]
                epoch = self._epoch
                # the words go on the screen with the voice, not before it: a cloned line takes 3-5 s to make and sat
                # on the screen that long, silent (2026-11-09)
                stream = self._tts.synthesize(text, **(cast or {})).__aiter__()
                try:
                    first = await stream.__anext__()
                except StopAsyncIteration:
                    first = None
                except Exception:
                    log.exception("tts failed for %r", text)
                    first, stream = None, None
                if self._epoch != epoch:                       # stopped or talked over while it was being made
                    self._last_line = None
                    continue
                await self._send(UtteranceStart(id=uid, priority=priority, expires_at=self._clock() + ANSWER_TTL_S,
                                                text=text, sample_rate=self._tts.sample_rate))
                if needs_rendering(text, self.display):        # the screen's copy follows; the voice doesn't wait
                    self._later(self._show_line(uid, text, self.display))
                said: list[bytes] = []
                try:
                    if first is not None and self._epoch == epoch:
                        self.timer.mark("first_audio")
                        started = time.time()
                        said.append(first)
                        await self._send_bytes(first)
                        async for chunk in stream:
                            if self._epoch != epoch:
                                break
                            said.append(chunk)
                            await self._send_bytes(chunk)
                        _tap_voice(said, self._tts.sample_rate, started, uid)
                except Exception:
                    log.exception("tts failed for %r", text)
                await self._send(UtteranceEnd(id=uid))
                self._last_line = (uid, text) if self._epoch == epoch else None
            except Exception:
                log.exception("speaker failed")  # e.g. socket closed mid-send; keep the loop alive
            finally:
                self._speech.task_done()

    def _later(self, coro: Coroutine) -> None:
        task = asyncio.create_task(coro)
        self._rendering.add(task)
        task.add_done_callback(self._rendering.discard)

    async def _show_line(self, uid: str, text: str, lang: str) -> None:
        shown = await self._display.render(text, lang)
        if shown != text:
            await self._send(UtteranceText(id=uid, text=shown))

    async def _show_heard(self, text: str) -> None:
        """What Prisma heard, at once, then in the reading language if it reads differently (it writes Devanagari)."""
        await self._send(Transcript(text=text))
        if needs_rendering(text, self.display):
            async def later():
                shown = await self._display.render(text, self.display)
                if shown != text:
                    await self._send(Transcript(text=shown))
            self._later(later())

    async def _send(self, message: BaseModel) -> None:
        await self._send_text(message.model_dump_json())

    # ---- lifecycle -----------------------------------------------------------

    async def idle(self) -> None:
        for task in (self._overhearing, self._barging):   # either may start a turn
            if task:
                await asyncio.gather(task, return_exceptions=True)
        for task in (self._turn, self._resume, self._remembering):
            if task:
                await asyncio.gather(task, return_exceptions=True)
        while self._suggesting:                           # an offer looks a stop up, then waits for a calm moment
            await asyncio.gather(*list(self._suggesting), return_exceptions=True)
        await self._speech.join()

    async def close(self) -> None:
        tasks = [t for t in (self._turn, self._overhearing, self._barging, self._resume, self._watching, self._speaker) if t]
        tasks += list(self._rendering) + list(self._suggesting)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _tap_voice(chunks: list[bytes], sample_rate: int, started: float, uid: str) -> None:
    """SAM_VOICE_TAP=<folder>: each line Sam says, as a WAV named by the wall-clock ms it started. For demo recordings:
    the emulator's screen recorder takes no sound (2026-11-10). Off unless set."""
    folder = os.environ.get("SAM_VOICE_TAP")
    if not folder or not chunks:
        return
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        with wave.open(str(Path(folder) / f"{int(started * 1000)}-{uid}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sample_rate)
            w.writeframes(b"".join(chunks))
    except OSError:
        log.exception("voice tap failed")
