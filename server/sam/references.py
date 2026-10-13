"""Famous lines Sam can drop in when a moment fits (data/references.json), and who should say them.

Timbre has no emotion or pitch controls, so a line's delivery is cast: a voice from the Timbre
catalog plus a speed (0.85–1.15). Dominant villain lines go to Hemraj, slowed down, and so on.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path

MOMENTS = frozenset({
    "greeting", "goodbye", "trip_start", "arrival", "new_place", "long_drive", "traffic_jam", "traffic_clear",
    "wrong_turn", "bad_road", "breakdown", "parking", "petrol", "food", "chai", "drinks", "waiting", "night",
    "rain", "hills", "crowded_car", "friends", "family", "romance", "photo", "victory", "plan_worked",
    "celebration", "motivation", "decision", "deal", "tired", "sad", "scary",
})

# delivery → script → (voice, speed); voices from the Timbre v2.5 catalog
CASTING: dict[str, dict[str, tuple[str, float]]] = {
    "villain":  {"hi": ("Hemraj", 0.85), "en": ("Girish", 0.9),  "ta": ("Vedika", 0.9)},
    "hero":     {"hi": ("Omkar", 0.95),  "en": ("Girish", 1.0),  "ta": ("Vedika", 1.0)},
    "dramatic": {"hi": ("Vikrant", 0.85), "en": ("Shlok", 0.9),  "ta": ("Brinda", 0.9)},
    "comic":    {"hi": ("Jalaj", 1.05),  "en": ("Shlok", 1.05),  "ta": ("Noopur", 1.05)},
    "romantic": {"hi": ("Yashvi", 0.9),  "en": ("Trupti", 0.95), "ta": ("Trisha", 0.95)},
    "wise":     {"hi": ("Roopesh", 0.9), "en": ("Devika", 0.9),  "ta": ("Vedika", 0.9)},
    "excited":  {"hi": ("Omkar", 1.1),   "en": ("Girish", 1.1),  "ta": ("Noopur", 1.1)},
}
_LANGUAGE = {"hi": "hi-IN", "en": "en-IN", "ta": "ta-IN"}


@dataclass(frozen=True)
class Reference:
    id: str
    line: str
    source: str
    kind: str
    year: int
    who: str
    delivery: str
    moments: tuple[str, ...]


def _script(text: str) -> str:
    if re.search(r"[஀-௿]", text):
        return "ta"
    return "hi" if re.search(r"[ऀ-ॿ]", text) else "en"


def casting_for(ref: Reference) -> tuple[str, str, float]:
    """(voice, language, speed) for speaking this line in character."""
    script = _script(ref.line)
    voice, speed = CASTING[ref.delivery][script]
    return voice, _LANGUAGE[script], speed


REFERENCES: list[Reference] = [
    Reference(**{**r, "moments": tuple(r["moments"])})
    for r in json.loads((Path(__file__).parent / "data" / "references.json").read_text())
]
