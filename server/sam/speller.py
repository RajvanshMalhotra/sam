"""Spelling pass before Timbre: Hindi written in Latin letters is rewritten in Devanagari.

Timbre pronounces from spelling, and romanized Hindi is ambiguous ("the" → था instead of थे, measured
by synthesizing and re-transcribing). Evon is asked to write mixed script, but when a sentence still
has romanized Hindi, a short extra Evon call fixes only the spelling. Facts are never touched, and on
any failure the original sentence is spoken.
"""
import asyncio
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
_PROMPT = ("Rewrite the user's sentence for a Hindi speech engine: write every Hindi word in Devanagari; keep "
           "English words, names, brands and numbers exactly as they are. Do not add, remove or change meaning. "
           "Output only the rewritten sentence.")


def needs_respelling(sentence: str) -> bool:
    return any(w.lower() in ROMAN_HINDI for w in _WORD.findall(sentence))


class Speller:
    def __init__(self, llm: LlmAdapter, timeout_s: float = 1.5):
        self._llm, self._timeout = llm, timeout_s

    async def respell(self, sentence: str) -> str:
        if not needs_respelling(sentence):
            return sentence
        try:
            async with asyncio.timeout(self._timeout):
                parts = [e.text async for e in self._llm.stream(
                    [{"role": "system", "content": _PROMPT}, {"role": "user", "content": sentence}], [])]
        except Exception:
            return sentence
        out = "".join(parts).strip()
        # a respelling is about as long as the sentence; anything else is the model going off-script
        return out if out and len(out) <= 2 * len(sentence) + 10 else sentence
