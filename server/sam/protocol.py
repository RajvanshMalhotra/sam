from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

from sam.modes import Mode


# ---- phone → server -------------------------------------------------------

class TripStart(BaseModel):
    type: Literal["trip.start"] = "trip.start"
    user_id: str = Field(min_length=1, max_length=64)
    mode: Mode = Mode.SIMPLE
    destination: str | None = None
    # the language Sam's words are shown in; "spoken" (older phones, tests) shows them as said
    display: Literal["english", "hindi", "hinglish", "spoken"] = "spoken"


class TripEnd(BaseModel):
    type: Literal["trip.end"] = "trip.end"


class Wake(BaseModel):
    type: Literal["event.wake"] = "event.wake"
    follow_up: bool = False   # heard in the seconds after Sam spoke, without "Hey Sam": may not be for Sam


class Stop(BaseModel):
    """The user said "stop" / "बस करो" over Sam: he goes quiet, and no new turn starts."""
    type: Literal["event.stop"] = "event.stop"


class Barge(BaseModel):
    """The user started talking over Sam. The phone pauses Sam's audio and streams theirs, then audio.end;
    the server answers with barge.verdict: resume (a "haan", "hmm") or stop."""
    type: Literal["event.barge"] = "event.barge"


class Trigger(BaseModel):
    """Overheard without "Hey Sam" (Trip/Date mode): the phone's rough transcript matched one of our phrases.
    Its audio follows, then audio.end; the rough transcript stays on the phone."""
    type: Literal["event.trigger"] = "event.trigger"
    kind: Literal["preference", "want", "occasion"]


class AudioEnd(BaseModel):
    type: Literal["audio.end"] = "audio.end"


class Context(BaseModel):
    type: Literal["context"] = "context"
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    speed_kmh: float = Field(ge=0)
    heading: float = 0.0
    is_parked: bool = False


class DebugText(BaseModel):
    type: Literal["debug.text"] = "debug.text"
    text: str = Field(min_length=1, max_length=500)


class SetMode(BaseModel):
    type: Literal["mode.set"] = "mode.set"
    mode: Mode


class NowPlaying(BaseModel):
    """What the phone is playing (title and artist from the media app), sent when it changes. Sam reads the mood of
    the drive from the song itself; no audio is analysed for it."""
    type: Literal["now_playing"] = "now_playing"
    title: str = Field(default="", max_length=200)
    artist: str = Field(default="", max_length=200)
    app: str = Field(default="", max_length=100)
    playing: bool = True


class WhatsAppTo(BaseModel):
    """The number of the contact a held WhatsApp message is for, found on the phone (contacts never leave it)."""
    type: Literal["whatsapp.to"] = "whatsapp.to"
    id: str = Field(max_length=16)
    number: str = Field(max_length=24)


class PhoneResult(BaseModel):
    """A phone action that couldn't be done as asked: no such contact, several of them (choices), no permission,
    or no app for it. Sam says so; a done action sends nothing."""
    type: Literal["phone.result"] = "phone.result"
    action: str = Field(max_length=20)
    reason: Literal["no_contact", "several", "no_permission", "no_app", "failed"]
    who: str = Field(default="", max_length=80)
    choices: list[str] = Field(default_factory=list, max_length=5)
    app: str = Field(default="", max_length=40)     # play: the music app it went to


class PlaceChosen(BaseModel):
    """A place tapped on the car screen, from the last places shown: Sam starts the route there."""
    type: Literal["place.chosen"] = "place.chosen"
    place_id: str = Field(max_length=300)


class VoiceSet(BaseModel):
    """A voice picked on the car screen: one the driver added (by name), or Sam's own (None)."""
    type: Literal["voice.set"] = "voice.set"
    name: str | None = Field(default=None, max_length=40)


class DisplaySet(BaseModel):
    """The driver changed the language Sam's words are shown in."""
    type: Literal["display.set"] = "display.set"
    display: Literal["english", "hindi", "hinglish", "spoken"]


PhoneMessage = Annotated[
    Union[TripStart, TripEnd, Wake, Stop, Barge, Trigger, AudioEnd, Context, DebugText, SetMode, NowPlaying,
          PhoneResult, PlaceChosen, VoiceSet, DisplaySet, WhatsAppTo],
    Field(discriminator="type"),
]
_phone_adapter: TypeAdapter[PhoneMessage] = TypeAdapter(PhoneMessage)


def parse_phone_message(raw: str) -> PhoneMessage:
    return _phone_adapter.validate_json(raw)


# ---- server → phone -------------------------------------------------------

class Priority(StrEnum):
    SAFETY = "safety"
    ANSWER = "answer"
    SUGGESTION = "suggestion"
    COMMENTARY = "commentary"


class NavPoint(BaseModel):
    lat: float
    lng: float
    label: str


class UtteranceStart(BaseModel):
    type: Literal["utterance.start"] = "utterance.start"
    id: str
    priority: Priority
    expires_at: float | None  # unix seconds; phone drops the utterance after this
    text: str
    sample_rate: int


class UtteranceText(BaseModel):
    """The screen's copy of a line Sam is saying, in the driver's reading language; it replaces utterance.start's
    text. Sent a moment after the line starts, so the voice never waits for it."""
    type: Literal["utterance.text"] = "utterance.text"
    id: str
    text: str


class UtteranceEnd(BaseModel):
    type: Literal["utterance.end"] = "utterance.end"
    id: str


class ListenOpen(BaseModel):
    """Sam's answer is all said and its last line (id) asked something ("एक और सुनाऊँ?"): once it has played, the
    phone takes the reply without "Hey Sam". The turn it starts is a follow-up, judged before it is answered."""
    type: Literal["listen.open"] = "listen.open"
    id: str


class Navigate(BaseModel):
    type: Literal["navigate"] = "navigate"
    destination: NavPoint
    waypoints: list[NavPoint]
    path: list[tuple[float, float]] = []  # the route's shape, thinned; the test page drives along it


class PlaceCard(BaseModel):
    place_id: str
    name: str
    lat: float
    lng: float
    rating: float | None = None
    area: str | None = None
    open_now: bool | None = None
    km: float | None = None   # from the car, or along the road ahead


class Places(BaseModel):
    """What a search found, for the car screen: Sam names one or two, the screen shows them all to tap."""
    type: Literal["places"] = "places"
    title: str = Field(default="", max_length=80)
    places: list[PlaceCard]


class Briefing(BaseModel):
    """"Hey Sam, suit up": the trip at a glance for the car screen, while Sam says it."""
    type: Literal["briefing"] = "briefing"
    destination: str | None = None
    km: int | None = None
    eta_minutes: int | None = None
    weather: str | None = None          # "28°C · Light rain · 60% rain"
    stop: PlaceCard | None = None       # a chai or food stop on the way


class VoiceChanged(BaseModel):
    """Whose voice Sam speaks in now (None: his own) and the voices this account has, for the car screen."""
    type: Literal["voice.changed"] = "voice.changed"
    name: str | None = None
    voices: list[str] = []


class ModeChanged(BaseModel):
    type: Literal["mode.changed"] = "mode.changed"
    mode: Mode


class ListenMore(BaseModel):
    """The request stopped mid-thought ("…ja raha hoon toh"): keep listening, without "Hey Sam", a little longer."""
    type: Literal["listen.more"] = "listen.more"


class BargeVerdict(BaseModel):
    """What talking over Sam meant: "resume" (a backchannel; Sam carries on where he paused), "stop" ("bas karo":
    nothing else follows yet) or "replace" (a new request, answered next)."""
    type: Literal["barge.verdict"] = "barge.verdict"
    verdict: Literal["resume", "stop", "replace"]


class PhoneAction(BaseModel):
    """Do it with the phone itself: call (who: a contact's name or a number, looked up on the phone; contacts never
    leave it), play (query, in their music app; app when they named one), pause / resume / next / previous (the media app playing), alarm (hour,
    minute, text as its label), timer (seconds, text), calendar (start as local 'YYYY-MM-DDTHH:MM', minutes, text as
    the title) or note (text); shopping (items: the list, shown in a notification)."""
    type: Literal["phone.action"] = "phone.action"
    action: Literal["call", "play", "pause", "resume", "next", "previous", "alarm", "timer", "calendar", "note",
                    "open_link", "whatsapp", "shopping", "email"]
    who: str | None = Field(default=None, max_length=80)
    url: str | None = Field(default=None, max_length=600)   # open_link: shown as a notification to tap, never opened
                                                             # over the road while they drive
    query: str | None = Field(default=None, max_length=120)
    app: str | None = Field(default=None, max_length=40)
    # whatsapp to a contact through Sam's own WhatsApp (Twilio): the phone answers with the contact's number under this
    # id (whatsapp.to), and the server sends what it holds for it; without it, the phone writes it for a tap on Send
    send_id: str | None = Field(default=None, max_length=16)
    subject: str | None = Field(default=None, max_length=140)   # email: written in their mail app for a tap on Send
    items: list[str] = Field(default_factory=list, max_length=30)   # shopping: the whole list, after the change
    text: str = ""
    hour: int | None = Field(default=None, ge=0, le=23)
    minute: int | None = Field(default=None, ge=0, le=59)
    seconds: int | None = Field(default=None, gt=0)
    start: str | None = None
    minutes: int | None = Field(default=None, gt=0)


class SosRequest(BaseModel):
    """The driver asked for help by voice: the phone starts its cancellable SOS countdown."""
    type: Literal["sos.request"] = "sos.request"


class ErrorMsg(BaseModel):
    type: Literal["error"] = "error"
    message: str


class Transcript(BaseModel):
    """What Prisma heard, so the phone or test page can show it."""
    type: Literal["debug.transcript"] = "debug.transcript"
    text: str


class Overheard(BaseModel):
    """What Sam made of a line it overheard (event.trigger), so the test page can show it."""
    type: Literal["debug.overheard"] = "debug.overheard"
    text: str
    verdict: Literal["remember", "act", "ignore"]


class Latency(BaseModel):
    type: Literal["debug.latency"] = "debug.latency"
    stages: dict[str, int]  # milliseconds since end of user speech
