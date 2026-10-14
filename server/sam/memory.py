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
# Delhi" pulled "Delhi for a day, kya dekhein" to a food search. As background the main call uses only when it bears
# on the request, they were ignored when they should be 96% of the time instead of 89% (2026-10-14, mem_eval).
# Folding one into a search is tailor_search's job: told to do it in the main call too, Evon mixed favourites into
# searches for something else ("Third Wave Coffee Starbucks" for "starbucks dhundo", 2026-10-15).
def recall_note(memories: list[str]) -> str:
    return ("What you know about them from past trips: lasting tastes and needs, not what they are asking for now, "
            "and some may be out of date. Let one shape your answer only when it bears on this request.\n"
            + "\n".join(f"- {m}" for m in memories))


# Seeing a memory isn't using it: in one pass Evon wrote "dessert" for someone who loves Big Chill cheesecake and
# "hotel" for someone travelling with a dog; relevant memories reached the search 11% of the time (2026-10-15,
# mem_eval3, 30 requests x8). One short focused call on the search Evon wrote raised that to 74%, with memories
# that don't bear on it left out 98% of the time, for about 0.4 s on searches where a taste can matter.
_TAILOR = """Sam, an in-car assistant, is about to search for {what}, with the search words: {words}
The user asked: "{text}"

What Sam knows about the user from past trips:
{facts}

If one of these facts is about the thing being searched, rewrite the search words to use it: a diet they keep, a
favourite place, brand or dish that fits what they asked for, who travels with them when finding a place to stay, or the
kinds of places they enjoy when finding places to visit. A fact about places to visit never changes a food or drink
search, and the other way round. What they asked for always comes first: never add a fact that goes against it, and
if they named a dish, place, brand or chain, keep exactly that and change it only for a diet they keep.
Reply with the new search words only (a few words, in English), or SAME if no fact is about this search."""


async def tailor_search(llm: Any, what: str, words: str | None, text: str, memories: list[str],
                        timeout_s: float = 1.5) -> str | None:
    """New search words that use a memory bearing on this search, or None to keep Evon's. Slow or unclear: None."""
    prompt = _TAILOR.format(what=what, words=words or "(none)", text=text, facts="\n".join(f"- {m}" for m in memories))
    try:
        async with asyncio.timeout(timeout_s):
            reply = "".join([e.text async for e in llm.stream([{"role": "user", "content": prompt}], [])])
    except Exception as e:
        log.info("search not tailored: %s", e.__class__.__name__)
        return None
    reply = re.sub(r"(?s)<think>.*?</think>", "", reply).strip().strip('"\'.').strip()
    if not reply or "\n" in reply or len(reply) > 60 or reply.upper().startswith("SAME"):
        return None
    return None if words and reply.casefold() == words.casefold() else reply


# When they named what they want, a favourite may narrow it only if it is that thing or sells it (Domino's for "pizza",
# never Baskin Robbins for "dosa" or Third Wave Coffee for "Starbucks"). Asked inside the rewrite, Evon got this wrong;
# asked alone, it is a plain question of fact.
_FITS = """Someone is searching for: "{words}"
Sam knows this about them: "{fact}"
Is that fact about {words} itself, or about a place or brand that sells {words}? Answer yes or no."""


async def fits(llm: Any, fact: str, words: str, timeout_s: float = 1.0) -> bool:
    try:
        async with asyncio.timeout(timeout_s):
            reply = "".join([e.text async for e in llm.stream(
                [{"role": "user", "content": _FITS.format(words=words, fact=fact)}], [])])
    except Exception as e:
        log.info("favourite not checked: %s", e.__class__.__name__)
        return False
    return re.sub(r"(?s)<think>.*?</think>", "", reply).strip().lower().startswith("yes")


def keep_fact(fact: str) -> bool:
    return not (is_sensitive(fact) or _NOT_FOR_SAM.search(fact))


# What a memory is about, tagged by Evon (thinking on) when it is saved, off the turn's critical path. A search only
# considers memories on its own topic: with every recalled memory in view, Evon wrote "sunset point aloo paratha"
# and "vegan hotel". Evon tagged 35 of 38 facts right; the misses were a topic too few or a junk fact (2026-10-15).
TOPICS = ("food", "diet", "stay", "sights", "other")
_TOPIC_PROMPT = """This is something Sam, an in-car assistant, remembers about a user: "{fact}"
What is it about? Choose every one that applies:
food - what they like to eat or drink: favourite dishes, places, brands or chains
diet - what they can or can't eat or drink: vegetarian, vegan, Jain, halal, allergies, no sugar
stay - what they need in a place to stay overnight: pets, children, someone's mobility, budget
sights - kinds of places they enjoy visiting or seeing
other - anything else (habits on the road, people, dates, plans)
Reply with the words only, comma-separated."""


class Fact(str):
    """A remembered fact; compares and prints as its text, and carries the topics it was tagged with."""
    topics: frozenset[str]

    def __new__(cls, text: str, topics=()) -> "Fact":
        fact = super().__new__(cls, text)
        fact.topics = frozenset(topics)
        return fact


async def topics_of(llm: Any, fact: str) -> list[str]:
    reply = "".join([e.text async for e in llm.stream([{"role": "user", "content": _TOPIC_PROMPT.format(fact=fact)}], [])])
    reply = re.sub(r"(?s)<think>.*?</think>", "", reply).lower()
    return sorted({w for w in re.findall(r"[a-z]+", reply) if w in TOPICS}) or ["other"]


class Memory(Protocol):
    async def recall(self, user_id: str, query: str) -> list[str]: ...
    async def about(self, user_id: str, topics: set[str]) -> list[str]: ...
    async def remember(self, user_id: str, user_text: str) -> None: ...
    async def note(self, user_id: str, fact: str) -> None: ...
    async def list(self, user_id: str) -> list[tuple[str, str]]: ...
    async def forget(self, user_id: str, memory_id: str | None = None) -> None: ...


class NoMemory:
    async def recall(self, user_id: str, query: str) -> list[str]:
        return []

    async def about(self, user_id: str, topics: set[str]) -> list[str]:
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
    def __init__(self, mem0: Any, timeout_s: float = 0.5, limit: int = 5, tagger: Any = None):
        self._mem0, self._timeout, self._limit = mem0, timeout_s, limit
        self._tagger = tagger                     # an LLM that thinks: tags are made in the background
        self._tagging: dict[str, asyncio.Task] = {}
        self._tag_slots = asyncio.Semaphore(2)    # a store saved before tags gets tagged two at a time, not all at once

    @classmethod
    def create(cls, *, llm_base_url: str, llm_api_key: str, llm_model: str, embed_base_url: str,
               embed_model: str, embed_dims: int, path: str) -> "Mem0Memory":
        from mem0 import AsyncMemory  # imported late: telemetry must be off first

        Path(path).mkdir(parents=True, exist_ok=True)
        from sam.adapters.openai_compat import OpenAICompatLlm

        tagger = OpenAICompatLlm(llm_base_url, llm_api_key, llm_model, enable_thinking=True, max_tokens=EXTRACT_TOKENS)
        return cls(tagger=tagger, mem0=AsyncMemory.from_config({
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
        facts = []
        for m in found.get("results", []):
            if not (m.get("memory") and keep_fact(m["memory"])):
                continue
            topics = (m.get("metadata") or {}).get("topics") or ()
            if not topics:
                self._tag_later(m["id"], m["memory"])     # saved before tags existed
            facts.append(Fact(m["memory"], topics))
        return facts

    async def about(self, user_id: str, topics: set[str], most: int = 8) -> list[str]:
        """Every kept fact on these topics, newest first: a search needs "is vegetarian" even when "kuch khaane ko
        batao" doesn't sound like it, so this goes by topic, not by similarity to the request."""
        try:
            async with asyncio.timeout(self._timeout):
                found = await self._mem0.get_all(filters={"user_id": user_id}, top_k=200)
        except Exception as e:
            log.warning("memory topic lookup skipped: %s", e.__class__.__name__)
            return []
        facts = []
        for m in found.get("results", []):
            if not (m.get("memory") and keep_fact(m["memory"])):
                continue
            tagged = (m.get("metadata") or {}).get("topics") or ()
            if not tagged:
                self._tag_later(m["id"], m["memory"])
            elif topics.intersection(tagged):
                facts.append((m.get("updated_at") or m.get("created_at") or "", m["memory"], tagged))
        return [Fact(f, t) for _, f, t in sorted(facts, reverse=True)[:most]]

    def _tag_later(self, memory_id: str, fact: str) -> None:
        if self._tagger is not None and memory_id not in self._tagging:
            self._tagging[memory_id] = asyncio.create_task(self._tag(memory_id, fact))

    async def _tag(self, memory_id: str, fact: str) -> None:
        if self._tagger is None:
            return
        try:
            async with self._tag_slots:
                topics = await topics_of(self._tagger, fact)
            await asyncio.to_thread(self._mem0.vector_store.update, memory_id, None, {"topics": topics})
        except Exception as e:
            log.warning("memory: could not tag a fact: %s", e.__class__.__name__)
            self._tagging.pop(memory_id, None)          # tried again on a later recall

    async def remember(self, user_id: str, user_text: str) -> None:
        if is_sensitive(user_text):
            log.info("memory: not storing an exchange with sensitive data")
            return
        expires = (dt.date.today() + dt.timedelta(days=KEEP_DAYS)).isoformat()
        try:
            added = await self._mem0.add([{"role": "user", "content": user_text}],
                                         user_id=user_id, expiration_date=expires)
            for m in added.get("results", []):
                if m.get("event") not in ("ADD", "UPDATE"):
                    continue
                if not keep_fact(m.get("memory", "")):
                    await self._mem0.delete(m["id"])
                    log.info("memory: dropped a fact that isn't needed for trips")
                else:
                    await self._tag(m["id"], m["memory"])
        except Exception:
            log.exception("memory: could not store an exchange")

    async def note(self, user_id: str, fact: str) -> None:
        """A fact Sam observed itself ("Stopped at Suraj Dhaba"), stored as is: there is nothing to extract."""
        if not keep_fact(fact):
            return
        expires = (dt.date.today() + dt.timedelta(days=KEEP_DAYS)).isoformat()
        try:
            added = await self._mem0.add([{"role": "user", "content": fact}], user_id=user_id,
                                         expiration_date=expires, infer=False)
            for m in (added or {}).get("results", []):
                if m.get("id"):
                    await self._tag(m["id"], m.get("memory") or fact)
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
