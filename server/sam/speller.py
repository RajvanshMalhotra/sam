"""Spelling pass before Timbre: Hindi written in Latin letters is rewritten in Devanagari.

Timbre pronounces from spelling, and romanized Hindi is ambiguous ("the" → था instead of थे, measured
by synthesizing and re-transcribing). Evon is asked to write mixed script, but when a sentence still
has romanized Hindi, a short extra Evon call fixes only the spelling. Facts are never touched, and on
any failure the original sentence is spoken.
"""
import asyncio
import logging
import re

from sam.adapters.base import LlmAdapter

# common Hindi words as people type them in Latin letters; one hit means the sentence needs respelling
# (words that are also English — the, to, do, me, minute — are left out so English sentences skip the pass)
ROMAN_HINDI = frozenset("""
hai hain ho tha thi hoga hogi hoge ka ki ke ko se mein par pe tak bhi toh aur ya nahi nahin
kya kaun kahan kab kyun kaise kitna kitni kitne yahan wahan abhi bas ek teen chaar paanch aage peeche
door paas raha rahi rahe karo karna kar chalo chalte chal dekh dekho dekhta lagbhag ghanta wala wali
acha accha theek thik haan ji arre yaar bhai mera meri mere tera teri tumhara aap aapka hum humara gaya gayi
""".split())
_WORD = re.compile(r"[A-Za-z']+")
log = logging.getLogger(__name__)
_PROMPT = ("Rewrite the user's sentence for a Hindi speech engine: write every Hindi word in Devanagari; keep "
           "English words, names, brands and numbers exactly as they are. Do not add, remove or change meaning. "
           "Output only the rewritten sentence.")


_HINGLISH_PROMPT = (   # with worked examples: without them Evon handed most sentences back unchanged (18/18 vs ~2/6)
    "Translate the user's English sentence into spoken Hinglish, the way a friendly woman from Delhi talks: the "
    "grammar and everyday words in Hindi written in Devanagari (दूर, आगे, यहीं, अच्छा, है), while place names, "
    "brands, numbers and units (km, rating, minute) stay exactly as written in Latin letters. Keep every fact; add "
    "nothing. Output only the sentence.\n"
    "Example: 'Kunti Ghat 5 km away, very peaceful.' -> 'Kunti Ghat 5 km दूर है, बहुत शांत जगह है।'\n"
    "Example: 'Sethi Dhaba is right here, rating 3.8.' -> 'Sethi Dhaba यहीं पास में है, rating 3.8।'")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def spoke_hinglish(text: str) -> bool:
    return bool(_DEVANAGARI.search(text)) or needs_respelling(text)


def all_english(sentence: str) -> bool:
    return not _DEVANAGARI.search(sentence) and not needs_respelling(sentence) and len(_WORD.findall(sentence)) >= 3


def needs_respelling(sentence: str) -> bool:
    return any(w.lower() in ROMAN_HINDI for w in _WORD.findall(sentence))


class Speller:
    def __init__(self, llm: LlmAdapter, timeout_s: float = 1.5, hinglish_timeout_s: float = 3.0):
        self._llm, self._timeout, self._hinglish_timeout = llm, timeout_s, hinglish_timeout_s

    async def to_hinglish(self, sentence: str) -> str:
        """They spoke Hinglish and Evon answered in English (after English web results): say it their way.
        A note in the prompt didn't help (10 vs 9 of 30 sentences still English, 2026-10-14), so this rewrite is the
        fix; it gets longer than respelling because Evon slows down when the shared GPU is busy."""
        out = await self._rewrite(_HINGLISH_PROMPT, sentence, 3, self._hinglish_timeout)
        return await self.respell(out) if out != sentence else out   # Evon often answers in Latin letters

    async def respell(self, sentence: str) -> str:
        if not needs_respelling(sentence):
            return sentence
        return await self._rewrite(_PROMPT, sentence, 2, self._timeout)

    async def _rewrite(self, prompt: str, sentence: str, most: int, timeout_s: float) -> str:
        try:
            async with asyncio.timeout(timeout_s):
                parts = [e.text async for e in self._llm.stream(
                    [{"role": "system", "content": prompt}, {"role": "user", "content": sentence}], [])]
        except Exception as e:
            log.warning("rewrite skipped (%s), said as written: %s", e.__class__.__name__, sentence[:60])
            return sentence
        out = "".join(parts).strip()
        # a rewrite is about as long as the sentence; anything else is the model going off-script
        return out if out and len(out) <= most * len(sentence) + 10 else sentence
