from dataclasses import dataclass
from enum import StrEnum


class Mode(StrEnum):
    SIMPLE = "simple"
    TRIP = "trip"
    DATE = "date"


@dataclass(frozen=True)
class ModeFeatures:
    trigger_phrases: bool
    proactive_suggestions: bool
    commentary: bool
    persona_hint: str


_FEATURES: dict[Mode, ModeFeatures] = {
    Mode.SIMPLE: ModeFeatures(
        False, False, False,
        "Simple mode: answer only what is asked, in one or two short sentences.",
    ),
    Mode.TRIP: ModeFeatures(
        True, True, True,
        "Trip mode: be a warm, friendly co-passenger for everyone in the car, still brief.",
    ),
    Mode.DATE: ModeFeatures(
        True, False, False,
        "Date mode: be nearly invisible. Reply in as few words as possible and never start a conversation.",
    ),
}

_ALIASES: dict[str, Mode] = {
    "simple": Mode.SIMPLE, "normal": Mode.SIMPLE, "quiet": Mode.SIMPLE,
    "trip": Mode.TRIP, "family": Mode.TRIP, "friends": Mode.TRIP,
    "date": Mode.DATE, "romantic": Mode.DATE,
}


def features(mode: Mode) -> ModeFeatures:
    return _FEATURES[mode]


def parse_mode(text: str) -> Mode | None:
    return _ALIASES.get(text.strip().lower())
