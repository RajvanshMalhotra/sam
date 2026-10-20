"""What the screen shows of Sam's words, in the language the driver chose to read: English, Hindi or Hinglish.

Sam speaks mixed Devanagari and English, because the speech engine pronounces from spelling. Reading is different:
many drivers read Hindi fastest in Roman letters, the way they text ("Mysuru 148 km door hai"), some want English,
some Devanagari. The voice never waits for this: the line is spoken as it is, and the screen's copy follows a moment
later. On any failure the screen keeps the spoken line.
"""
import asyncio
import logging
import re
from typing import Literal

log = logging.getLogger(__name__)

Lang = Literal["english", "hindi", "hinglish"]
LANGS = ("english", "hindi", "hinglish")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN_WORD = re.compile(r"[A-Za-z]{2,}")

FILLERS = {"हम्म…": "Hmm…", "एक sec…": "Ek sec…", "रुको ज़रा…": "Ruko zara…", "अच्छा…": "Achha…", "बस एक moment…": "Bas ek moment…"}
FILLERS_EN = {"हम्म…": "Hmm…", "एक sec…": "One sec…", "रुको ज़रा…": "Just a moment…", "अच्छा…": "Okay…", "बस एक moment…": "Just a moment…"}

_PROMPTS = {
    "hinglish": ("Rewrite the user's sentence in Hinglish written only in Roman letters, the way people in India text: "
                 "Hindi words spelled simply in English letters (door, aage, baarish, chalo), English words, names, "
                 "numbers and units unchanged. Keep every fact; add nothing. Output only the sentence.\n"
                 "Example: 'Mysuru 148 km दूर है, लगभग ढाई घंटे।' -> 'Mysuru 148 km door hai, lagbhag dhaai ghante.'"),
    "english": ("Translate the user's sentence into short, natural English. Keep names, numbers and units exactly. "
                "Keep every fact; add nothing. Output only the sentence.\n"
                "Example: 'बेटा, Mysuru 148 km दूर है।' -> 'Mysuru is 148 km away.'"),
    "hindi": ("Translate the user's sentence into simple Hindi written in Devanagari, keeping place names, brand names, "
              "numbers and units in Latin letters as they are. Keep every fact; add nothing. Output only the sentence.\n"
              "Example: 'Mysuru is 148 km away.' -> 'Mysuru 148 km दूर है।'"),
}


def needs_rendering(text: str, lang: str) -> bool:
    """Whether the spoken line reads wrong in this language as it is."""
    devanagari = bool(_DEVANAGARI.search(text))
    if lang == "hinglish":
        return devanagari
    if lang == "english":
        return devanagari or _looks_roman_hindi(text)
    if lang == "hindi":
        return not devanagari and len(_LATIN_WORD.findall(text)) >= 3
    return False


def _looks_roman_hindi(text: str) -> bool:
    from sam.speller import needs_respelling
    return needs_respelling(text)


class Display:
    """Renders lines for the screen with a quick Evon call, remembering what it has already rendered."""

    def __init__(self, llm, timeout_s: float = 3.0):
        self._llm, self._timeout = llm, timeout_s
        self._done: dict[tuple[str, str], str] = {}

    async def render(self, text: str, lang: str) -> str:
        if lang not in LANGS or not needs_rendering(text, lang):
            return text
        if lang in ("hinglish", "english"):
            table = FILLERS if lang == "hinglish" else FILLERS_EN
            if text in table:
                return table[text]
        key = (lang, text)
        if key in self._done:
            return self._done[key]
        try:
            async with asyncio.timeout(self._timeout):
                parts = [e.text async for e in self._llm.stream(
                    [{"role": "system", "content": _PROMPTS[lang]}, {"role": "user", "content": text}], [])]
        except Exception as e:
            log.warning("screen text not rendered (%s), shown as spoken", e.__class__.__name__)
            return text
        out = "".join(parts).strip().strip("'\"")
        if not out or len(out) > 3 * len(text) + 20:          # off-script: show what was said
            return text
        self._done[key] = out
        if len(self._done) > 500:
            self._done.pop(next(iter(self._done)))
        return out
