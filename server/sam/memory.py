"""Long-term memory across trips, limited to what a co-passenger needs ("Rohan vegetarian hai").

Mem0 (Apache 2.0), self-hosted: Evon extracts facts from what the user says (never from Sam's replies:
Mem0 would keep Sam's own suggestions and guesses as facts about the user), a local embedding model
indexes them in an on-disk Qdrant store, and the most relevant few come back before each turn.

Data minimisation, three locks deep:
1. the extractor is told to keep only trip facts (TRIP_ONLY) and ignore everything else;
2. a fixed check (keep_fact) deletes any extracted fact that is personal-but-irrelevant or sensitive
   (age, colours, money, cards, IDs, contact details, passwords...), and filters recall again;
3. exchanges containing sensitive data are never sent to the extractor at all.
Facts expire after a year; Mem0's history copy stays in RAM; the user can list and erase everything.
Nothing leaves our server and Mem0's telemetry is off. A slow or failed lookup is skipped, never waited on.
"""
import asyncio
import datetime as dt
import logging
import os
import re
from pathlib import Path
from typing import Any, Protocol

os.environ.setdefault("MEM0_TELEMETRY", "false")  # Mem0 reads this at import time and reports usage otherwise

log = logging.getLogger(__name__)
KEEP_DAYS = 365  # a fact unused for a year is gone
# Evon thinks before it extracts; at 800 tokens it sometimes ran out mid-thought and returned no JSON.
# Thinking stays on: without it Evon bundled trivia into trip facts and invented some. Runs after the reply.
EXTRACT_TOKENS = 4000

_SENSITIVE = re.compile(
    r"\b(?:\d[ -]?){13,19}\b"                      # card numbers
    r"|\b\d{4}\s?\d{4}\s?\d{4}\b"                  # Aadhaar
    r"|\b(?:otp|cvv|pin|password|passcode|pass\s*word)\b"
    r"|पासवर्ड|ओटीपी",
    re.IGNORECASE)


def is_sensitive(text: str) -> bool:
    return bool(_SENSITIVE.search(text))


# "Forget everything" is a fixed phrase, never the LLM: Evon called forget_memory for a bare "sab bhul jao"
# 2 times in 6, and once said "मैं सब भूल गई" without deleting anything. Forgetting one fact
# ("cheesecake wali baat bhool jao") still goes to Evon, which has to look up which one.
FORGOT_ALL = "ठीक है, मैंने आपके बारे में सब भुला दिया।"
_FORGET_ALL = re.compile(
    r"\b(?:sab|sab\s*kuch|sabkuch|saara|saari\s+baatein|everything)\s+(?:bhool|bhul)\s*(?:jao|jaao|ja|jaiye|jaaiye)\b"
    r"|सब\s*(?:कुछ\s*)?भूल\s*(?:जाओ|जाइए|जा)(?!\S)"
    r"|\bforget\s+(?:everything|all|about\s+me)\b"
    r"|\bmemory\s+(?:delete|clear|erase|mita|saaf)\s*(?:kar\s*do|kardo|karo|kijiye|karein|करो|कर\s*दो)?(?!\S)"
    r"|(?:मेरी\s*)?memory\s+(?:delete|clear)\s*(?:करो|कर\s*दो|कीजिए)",
    re.IGNORECASE)
_KEEP_IT = re.compile(r"(?:bhool|bhul|भूल|delete|clear)\s*\S*\s+(?:mat|nahi|nahin|मत|नहीं)\b", re.IGNORECASE)


def forgets_everything(text: str) -> bool:
    return bool(_FORGET_ALL.search(text)) and not _KEEP_IT.search(text)


TRIP_ONLY = """You are the memory of Sam, an in-car co-passenger. You only see what the user said. Keep ONLY lasting facts
about the user that will still help on a FUTURE road trip, in the user's own meaning:
- food and drink likes, dislikes and dietary needs ("vegetarian", "likes Big Chill cheesecake", "no paneer");
- travel habits (how often they like a break, kinds of places they enjoy: "likes quiet, peaceful places");
- regular companions by first name, with travel-relevant needs only ("sister Priya gets car-sick");
- places they often drive to, by name only, only if they say it is regular ("drives to Delhi every week");
- dates they explicitly ask Sam to remember (a named person's birthday or anniversary).
Never record what they want right now on this trip: a search, a hotel or dhaba they asked for, a reminder,
today's destination or route, or a question. Never add a detail they did not say. One fact per memory.
Ignore everything else, even if the user says it: age, looks, favourite colours or other trivia, opinions,
health beyond travel needs, religion, caste, politics, money, salary, bank or card details, ID numbers,
phone numbers, emails, addresses, passwords and codes. If nothing qualifies, extract nothing."""

# personal-but-irrelevant or sensitive: never kept, even if the extractor slips
_NOT_FOR_SAM = re.compile(
    r"\b(?:age|aged|\d{1,3}\s*(?:years?|yrs?)\s*old|umar|colou?rs?|religion|caste|politic\w*|salary|income|"
    r"earn\w*|lakh|crore|bank|account|ifsc|loan|card|credit|debit|upi|wallet|aadhaa?r|pan\b|passport|"
    r"phone|mobile|e-?mail|address|password|passcode|otp|cvv|pin)\b"
    r"|\b[A-Z]{5}\d{4}[A-Z]\b|\b[6-9]\d{9}\b|\S+@\S+\.\w+",
    re.IGNORECASE)


# Recalled memories are similar to the request, not necessarily about it: "User needs good dhabas on the way to
# Delhi" pulled "Delhi for a day, kya dekhein" to a food search. Framed as lasting background that is used only
# when it bears on the request (with a worked pair in persona.EXAMPLES), memories were ignored when they should be
# 98% of the time instead of 89%, and used when they should be 36% instead of 22% (2026-10-14, mem_eval).
def recall_note(memories: list[str]) -> str:
    return ("What you know about them from past trips: lasting tastes and needs, not what they are asking for now, "
            "and some may be out of date. When one bears on this request, use it without being asked: put it in the "
            "tool call (someone who loves Haldiram's gets a Haldiram's search) or mention it in a few words. "
            "Ignore the ones that don't.\n" + "\n".join(f"- {m}" for m in memories))


def keep_fact(fact: str) -> bool:
    return not (is_sensitive(fact) or _NOT_FOR_SAM.search(fact))


class Memory(Protocol):
    async def recall(self, user_id: str, query: str) -> list[str]: ...
    async def remember(self, user_id: str, user_text: str) -> None: ...
    async def note(self, user_id: str, fact: str) -> None: ...
    async def list(self, user_id: str) -> list[tuple[str, str]]: ...
    async def forget(self, user_id: str, memory_id: str | None = None) -> None: ...


class NoMemory:
    async def recall(self, user_id: str, query: str) -> list[str]:
        return []

    async def remember(self, user_id: str, user_text: str) -> None:
        return None

    async def note(self, user_id: str, fact: str) -> None:
        return None

    async def list(self, user_id: str) -> list[tuple[str, str]]:
        return []

    async def forget(self, user_id: str, memory_id: str | None = None) -> None:
        return None


class Mem0Memory:
    def __init__(self, mem0: Any, timeout_s: float = 0.5, limit: int = 5):
        self._mem0, self._timeout, self._limit = mem0, timeout_s, limit

    @classmethod
    def create(cls, *, llm_base_url: str, llm_api_key: str, llm_model: str, embed_base_url: str,
               embed_model: str, embed_dims: int, path: str) -> "Mem0Memory":
        from mem0 import AsyncMemory  # imported late: telemetry must be off first

        Path(path).mkdir(parents=True, exist_ok=True)
        return cls(AsyncMemory.from_config({
            "llm": {"provider": "openai", "config": {
                "model": llm_model, "openai_base_url": llm_base_url, "api_key": llm_api_key,
                "temperature": 0.1, "max_tokens": EXTRACT_TOKENS}},
            # no embedding_dims here: Mem0 would send it as `dimensions`, which vLLM rejects for bge-m3
            "embedder": {"provider": "openai", "config": {
                "model": embed_model, "openai_base_url": embed_base_url, "api_key": "not-needed"}},
            "vector_store": {"provider": "qdrant", "config": {
                "path": path, "on_disk": True, "collection_name": "sam", "embedding_model_dims": embed_dims}},
            "history_db_path": ":memory:",   # Mem0's change history: never a second copy on disk
            "custom_instructions": TRIP_ONLY,
        }))

    async def recall(self, user_id: str, query: str) -> list[str]:
        try:
            async with asyncio.timeout(self._timeout):
                found = await self._mem0.search(query, top_k=self._limit, filters={"user_id": user_id})
        except Exception as e:
            log.warning("memory recall skipped: %s", e.__class__.__name__)
            return []
        return [m["memory"] for m in found.get("results", []) if m.get("memory") and keep_fact(m["memory"])]

    async def remember(self, user_id: str, user_text: str) -> None:
        if is_sensitive(user_text):
            log.info("memory: not storing an exchange with sensitive data")
            return
        expires = (dt.date.today() + dt.timedelta(days=KEEP_DAYS)).isoformat()
        try:
            added = await self._mem0.add([{"role": "user", "content": user_text}],
                                         user_id=user_id, expiration_date=expires)
            for m in added.get("results", []):
                if m.get("event") in ("ADD", "UPDATE") and not keep_fact(m.get("memory", "")):
                    await self._mem0.delete(m["id"])
                    log.info("memory: dropped a fact that isn't needed for trips")
        except Exception:
            log.exception("memory: could not store an exchange")

    async def note(self, user_id: str, fact: str) -> None:
        """A fact Sam observed itself ("Stopped at Suraj Dhaba"), stored as is: there is nothing to extract."""
        if not keep_fact(fact):
            return
        expires = (dt.date.today() + dt.timedelta(days=KEEP_DAYS)).isoformat()
        try:
            await self._mem0.add([{"role": "user", "content": fact}], user_id=user_id, expiration_date=expires,
                                 infer=False)
        except Exception:
            log.exception("memory: could not store an observed fact")

    async def list(self, user_id: str) -> list[tuple[str, str]]:
        found = await self._mem0.get_all(filters={"user_id": user_id}, top_k=100)
        return [(m["id"], m["memory"]) for m in found.get("results", []) if keep_fact(m.get("memory", ""))]

    async def forget(self, user_id: str, memory_id: str | None = None) -> None:
        if memory_id is None:
            await self._mem0.delete_all(user_id=user_id)
        else:
            await self._mem0.delete(memory_id)
