"""Sam in the voice of someone the driver loves: Papa, Mummy, a friend, or themselves.

A voice is added by its owner, live: they read the consent line aloud in the app and Prisma must hear it, so a voice
can't be cloned off a random clip. Gnani's voice cloning (vachana-vc-v1) turns the recording into a speaker embedding,
kept per account until they delete it. What Sam says is then spoken with it; when cloning fails or is slow to fail,
that sentence is said in Sam's own Timbre voice, so the car is never silent.

Measured 2026-10-21 (throwaway spike): a cloned sentence comes back whole after 1.8-3.9 s (Timbre streams its first
audio in 0.3-1 s), "2 km" came out garbled while "दो किलोमीटर" was right, and uploads over ~400 KB are refused by
Gnani's firewall (16 kHz, 12 s is 384 KB).
"""
import asyncio
import hashlib
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

log = logging.getLogger(__name__)

MAX_SAMPLE_S = 12          # longer recordings are cut: Gnani refuses uploads over ~400 KB
MIN_SAMPLE_S = 5           # Gnani asks for 5-30 s of speech
SAMPLE_RATE = 16000        # what the phone records

# Read aloud by the voice's owner. Hindi in Latin letters, as the app shows it; Prisma writes it back in Devanagari.
# Simple and friendly, the same for anyone; an earlier "Main apni awaaz Sam ko de raha hoon" read like signing
# something away (2026-10-21). After the line, the owner keeps talking naturally: more speech, a better clone.
CONSENT_LINE = "Hi Sam! Tum meri awaaz use kar sakte ho. Chalo, aaj Mysuru chalte hain aur raaste mein chai peeyenge."
CONSENT_LINE_F = CONSENT_LINE
_CONSENT = ("आवाज", "awaaz", "awaz")                       # the consent itself: must be heard
_READ_ALONG = ("सैम", "sam", "मैसूर", "mysuru", "mysore", "रास्ते", "ढाबा", "dhaba", "चाय", "chai", "आराम")


def consent_heard(transcript: str) -> bool:
    """The consent words, and enough of the rest of the line to show it was read now, not a clip of someone talking."""
    heard = transcript.casefold().replace("़", "")         # आवाज़ / आवाज: Prisma writes the nukta either way
    return any(w in heard for w in _CONSENT) and sum(w in heard for w in _READ_ALONG) >= 3


# How the voice talks to the driver; Sam's words are his, the voice is theirs
RELATIONS: dict[str, tuple[str, str]] = {   # relation → (who they are to the driver, what they call them)
    "papa": ("the driver's father", "बेटा"),
    "mummy": ("the driver's mother", "बेटा"),
    "bhai": ("the driver's brother", "भाई"),
    "didi": ("the driver's elder sister", "छोटू"),
    "dost": ("the driver's close friend", "यार"),
    "me": ("the driver themself, like their own voice in their head", ""),
    "other": ("someone close to the driver", ""),
}


@dataclass(frozen=True)
class Voice:
    name: str                 # "Papa": what the driver calls it, and what the screen shows
    relation: str             # a RELATIONS key
    gender: str               # "male" | "female": Hindi verb forms follow it ("देखता हूँ" / "देखती हूँ")
    embedding: dict[str, Any] = field(repr=False)   # Gnani's speaker_embedding: {embedding, shape, dtype}
    created: float = 0.0

    @property
    def key(self) -> str:
        return hashlib.sha256(json.dumps(self.embedding, sort_keys=True).encode()).hexdigest()[:16]


def voice_note(voice: Voice | None) -> str:
    """Added to the turn's context while Sam speaks in someone's voice: their forms and their way with the driver."""
    if voice is None:
        return ""
    who, calls = RELATIONS.get(voice.relation, RELATIONS["other"])
    forms = ('masculine Hindi forms for yourself ("मैं देखता हूँ", "बता दूँगा")' if voice.gender == "male" else
             'feminine Hindi forms for yourself ("मैं देखती हूँ", "बता दूँगी")')
    line = f"Voice: you are speaking in {voice.name}'s voice ({who}), so use {forms}"
    if calls:
        line += f" and talk to the driver warmly, the way they would, sometimes calling them {calls}"
    return line + ". Stay Sam in what you know and do; never claim to be them in person."


def voices_note(voices: list[Voice], current: Voice | None) -> str:
    if not voices:
        return ""
    names = ", ".join(v.name for v in voices)
    now = current.name if current else "Sam (your own)"
    return f"Voices they added: {names}. Speaking now as: {now}. Switch with set_voice when they ask."


def _safe(part: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", part)[:64] or "_"


class VoiceStore:
    """Voices on the server's disk, one JSON file each, under the account that added them."""

    def __init__(self, root: Path):
        self._root = Path(root)

    def _dir(self, user_id: str) -> Path:
        return self._root / _safe(user_id)

    def list(self, user_id: str) -> list[Voice]:
        d = self._dir(user_id)
        if not d.is_dir():
            return []
        voices = []
        for f in sorted(d.glob("*.voice.json")):
            try:
                voices.append(Voice(**json.loads(f.read_text())))
            except (ValueError, TypeError):
                log.warning("unreadable voice file %s", f.name)
        return sorted(voices, key=lambda v: v.created)

    def get(self, user_id: str, name: str) -> Voice | None:
        wanted = name.strip().casefold()
        return next((v for v in self.list(user_id) if v.name.casefold() == wanted), None)

    def save(self, user_id: str, voice: Voice) -> None:
        d = self._dir(user_id)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{_safe(voice.name.casefold())}.voice.part"
        tmp.write_text(json.dumps(asdict(voice), ensure_ascii=False))
        tmp.rename(d / f"{_safe(voice.name.casefold())}.voice.json")

    def delete(self, user_id: str, name: str) -> bool:
        f = self._dir(user_id) / f"{_safe(name.strip().casefold())}.voice.json"
        if not f.exists():
            return False
        f.unlink()
        if self.selected(user_id) == name.strip().casefold():
            self.select(user_id, None)
        return True

    def selected(self, user_id: str) -> str | None:
        f = self._dir(user_id) / "selected"
        return f.read_text().strip() or None if f.exists() else None

    def select(self, user_id: str, name: str | None) -> None:
        d = self._dir(user_id)
        d.mkdir(parents=True, exist_ok=True)
        (d / "selected").write_text((name or "").strip().casefold())


# ---- numbers, said as words -----------------------------------------------------------------------------------------

_HI = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
       "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस "
       "सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास "
       "इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरेसठ चौंसठ पैंसठ छियासठ सड़सठ "
       "अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी "
       "बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानबे बानबे तिरानबे चौरानबे पचानबे छियानबे "
       "सत्तानबे अट्ठानबे निन्यानबे").split()
assert len(_HI) == 100
_UNITS = {"km": "किलोमीटर", "kms": "किलोमीटर", "m": "मीटर", "%": "परसेंट", "percent": "परसेंट", "min": "मिनट",
          "minute": "मिनट", "minutes": "मिनट", "hr": "घंटे", "hrs": "घंटे", "kg": "किलो", "°c": "डिग्री", "°": "डिग्री"}
_NUMBER = re.compile(r"(?<![A-Za-z0-9:.])(₹|rs\.?\s*)?(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.(\d+))?(?:\s*(kms|km|m|%|percent|minutes|minute|min"
                     r"|hrs|hr|kg)\b|(%|°c|°))?(?![\d:])", re.IGNORECASE)
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def hindi_number(n: int) -> str | None:
    if n < 100:
        return _HI[n]
    if n < 1000:
        rest = n % 100
        return f"{_HI[n // 100]} सौ" + (f" {_HI[rest]}" if rest else "")
    if n < 100_000:
        rest = n % 1000
        return f"{_HI[n // 1000]} हज़ार" + (f" {hindi_number(rest)}" if rest else "")
    return None


def _half(n: int) -> str:
    return {0: "आधा", 1: "डेढ़", 2: "ढाई"}.get(n) or f"साढ़े {_HI[n]}" if n < 100 else f"{n}.5"


def spell_numbers(text: str) -> str:
    """"2 km आगे, rating 4.3" → "दो किलोमीटर आगे, rating चार point तीन": the cloned voice garbles digits and units.
    Only for Hinglish sentences; an English one keeps its digits."""
    if not _DEVANAGARI.search(text):
        return text

    def word(m: re.Match) -> str:
        rupee, whole, frac, unit = m.group(1), m.group(2).replace(",", ""), m.group(3), m.group(4) or m.group(5)
        n = int(whole)
        if frac == "5" and n < 100:
            said = _half(n)
        elif frac:
            head, digits = hindi_number(n), " ".join(_HI[int(d)] for d in frac[:2])
            said = f"{head} point {digits}" if head else m.group(0)
        else:
            said = hindi_number(n) or whole
        if unit:
            said += " " + _UNITS[unit.lower()]
        if rupee:
            said += " रुपये"
        return said

    return _NUMBER.sub(word, text)


# ---- speaking in a voice --------------------------------------------------------------------------------------------

class Cloner(Protocol):
    sample_rate: int

    async def speak(self, text: str, embedding: dict[str, Any], key: str) -> bytes: ...


def babble(text: str, seconds: float) -> bool:
    """Far longer than the words take to say: the clone mumbled. Gnani's clone of "हम्म…" (5 letters) came back as
    5.1 s and 5.3 s of babble on a real drive, while real lines run at 12-16 letters a second (2026-11-09)."""
    return seconds > 1.2 + 0.18 * len(spell_numbers(text).strip(" .…"))


class VoicedTts:
    """Sam's speech for one session: Timbre, or the chosen voice through the cloner. A sentence is cloned as soon as
    it is queued (prepare), so it's ready by the time the one before it has played."""

    def __init__(self, timbre, cloner: Cloner | None, clone_timeout_s: float = 8.0):
        self._timbre, self._cloner, self._timeout = timbre, cloner, clone_timeout_s
        self.sample_rate = timbre.sample_rate
        self.voice: Voice | None = None
        self._ready: dict[tuple[str, str], asyncio.Task] = {}

    def use(self, voice: Voice | None) -> None:
        self.voice = voice if self._cloner else None
        for task in self._ready.values():
            task.cancel()
        self._ready.clear()

    def _cloned(self, text: str) -> asyncio.Task:
        voice = self.voice
        key = (voice.key, text)
        task = self._ready.get(key)
        if task is None:
            task = asyncio.create_task(self._cloner.speak(spell_numbers(text), voice.embedding, voice.key))
            self._ready[key] = task
            if len(self._ready) > 16:     # a hushed turn's sentences are never asked for: forget the oldest
                old_key = next(iter(self._ready))
                self._ready.pop(old_key).cancel()
        return task

    def prepare(self, text: str) -> None:
        if self.voice is not None and self._cloner is not None:
            self._cloned(text)

    async def synthesize(self, text: str, language: str | None = None, voice: str | None = None,
                         speed: float | None = None) -> AsyncIterator[bytes]:
        if self.voice is not None and voice is None and self._cloner is not None:   # a cast famous line stays Timbre
            task, key = self._cloned(text), (self.voice.key, text)
            started = time.perf_counter()
            try:
                pcm = await asyncio.wait_for(asyncio.shield(task), self._timeout)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("cloned voice failed (%s): said in Sam's own voice", e.__class__.__name__)
                pcm = None
            finally:
                if task.done():
                    self._ready.pop(key, None)
            if pcm and babble(text, len(pcm) / 2 / self._cloner.sample_rate):
                log.warning("cloned voice babbled (%.1f s for %d letters): said in Sam's own voice",
                            len(pcm) / 2 / self._cloner.sample_rate, len(text))
                pcm = None
            if pcm:
                log.info("cloned line ready after %.0f ms of waiting", (time.perf_counter() - started) * 1000)
                for i in range(0, len(pcm), 9600):
                    yield pcm[i:i + 9600]
                return
        cast = {k: v for k, v in (("language", language), ("voice", voice), ("speed", speed)) if v is not None}
        async for chunk in self._timbre.synthesize(text, **cast):
            yield chunk
