"""Selective hearing: lines overheard in Trip and Date mode, without "Hey Sam".

The phone listens for free first: a rough on-device transcript is checked against a fixed phrase list we wrote
(sam/web/phrases.json: "pasand", "birthday", "bhook"...), and only matching lines' audio comes here. Prisma transcribes it properly and
Evon double-checks with one short call: remember it (a lasting like, dislike, habit or someone's special
date), act on it (someone needs something now that a stop could fix), or ignore it.
"""
import asyncio
import logging
import re

from sam.adapters.base import LlmAdapter

log = logging.getLogger(__name__)

_PROMPT = """You overhear one line of talk inside a car in India (Hindi, English or Hinglish, maybe a rough transcript).
It was NOT said to you. Decide if Sam, the car's co-passenger, should note it. Answer with exactly one word:

want - someone in the car needs or wants something NOW that stopping somewhere could fix: food, chai, coffee,
  water, a washroom, a break or stretch, fuel, cash/ATM, medicine, a shop. This includes asking to stop or
  asking the driver to pull over for it ("driver, rukao, market dikh raha hai", "aage petrol pump hai, rukna?"),
  a need stated as a fact ("petrol light jal gayi hai", "cash khatam ho gaya", "pyaas lagi hai"), and a question
  proposing food or a stop ("kuch khaana pina hai?", "aage koi dhaba dikha?").
preference - a LASTING like, dislike, diet, habit or comfort need of someone in the car that would matter on a
  future trip: food, drink, diet, music in the car, kinds of places, breaks, car comfort ("mujhe momos bahut
  pasand hai", "main veg hi khaata hoon", "kaash yahan achhi coffee milti", "ugh ye gaana nahi",
  "pichli baar wali chai kya mast thi").
occasion - a specific person's birthday, anniversary, wedding or engagement that is coming up or has a date
  ("Riya ka birthday 14 ko hai", "mummy papa ki anniversary next week hai").
none - everything else, including:
- food or things being carried, bought, cooked, ordered or gifted, with no like/dislike and no need now
  ("mango barfi le jaana", "maine cake order kiya hai", "maa ne pakode banaye hain");
- birthdays or parties with no specific upcoming date ("kiska birthday hai?", "birthday party boring thi");
- traffic, potholes, roads, weather, work, calls, gossip, news, films, songs being sung, jokes;
- driving instructions that are not about stopping for something ("left lo", "slow chalao", "AC kam karo");
- asking someone what they LIKE ("tumhe coffee pasand hai?"): only their answer would tell.
When unsure between a category and none, answer none.

Answer with one word: want, preference, occasion or none."""
# Measured on 880 hand-labelled car lines: this wording took Evon from 62 % to 80 % of real lines caught at
# 5 % false alarms. Asking for the kind of line, not the action, is what Evon judges best.
_VERDICT = re.compile(r"\b(preference|occasion|want|none)\b")
_ACTION = {"preference": "remember", "occasion": "remember", "want": "act", "none": "ignore"}


async def judge(llm: LlmAdapter, text: str, timeout_s: float = 5.0) -> str:
    """"remember", "act" or "ignore"; anything unclear or slow is ignored, never acted on."""
    try:
        async with asyncio.timeout(timeout_s):
            parts = [e.text async for e in llm.stream(
                [{"role": "system", "content": _PROMPT}, {"role": "user", "content": text}], [])]
    except Exception as e:
        log.warning("overheard line not judged: %s", e.__class__.__name__)
        return "ignore"
    m = _VERDICT.search("".join(parts).lower())
    return _ACTION[m.group(1)] if m else "ignore"


# The few seconds after Sam speaks, the mic takes whatever is said without "Hey Sam". "theek hai", "ok thanks", a
# passenger's phone call or a song sung along got an answer (2026-10-18, the user's ask). Measured on 47 written and
# 24 held-out moments (evals/followup.py): no real request dropped (30/30); closings caught 17 of 23; talk to
# others mostly not (1 of 18) - from the words alone it reads as said to Sam, with thinking too. Without thinking:
# ~0.3 s, run beside the hint, so a follow-up waits no longer.
_FOLLOW_UP = """In a car in India, the phone's mic stays open for a few seconds after Sam (the voice assistant) speaks. People
in the car also talk to each other, take phone calls, sing along and make small sounds, and the mic hears all of it.
Sam just said: "{sam}"
The mic then heard: "{heard}"
Should Sam reply? Decide who it was said to and whether it asks for anything.
request - said TO SAM and it wants something: a request, a question, a choice, a correction, or a reply to Sam's
  question. Words like "aur koi", "kitni door", "wahan chalo", "agla gaana", or a short answer to Sam's question.
closing - said to Sam but wants nothing more: "theek hai", "ok", "thanks", "cool", "accha", "bas", "nahi bas",
  "that's all", "hmm", a laugh, or a no to what Sam offered ("rehne do", "no thanks").
other - not said to Sam: talking to someone else ("mummy", "papa", "beta", "bhai", "yaar"), a phone call, driving
  talk ("left lo"), singing, a sound like "uh".
Reply with one word: request, closing or other."""
# "answer / done / ignore" read as "Answer: done", and the first word won: everything was answered (2026-10-18)
_FOLLOW_VERDICT = re.compile(r"\b(request|closing|other)\b")
_FOLLOW_ACTION = {"request": "answer", "closing": "done", "other": "ignore"}


async def follow_up_verdict(llm: LlmAdapter, sam_said: str, heard: str, timeout_s: float = 1.5) -> str:
    """"answer", "done" or "ignore". Unsure or slow is "answer": a dropped request is worse than an extra reply."""
    try:
        async with asyncio.timeout(timeout_s):
            parts = [e.text async for e in llm.stream(
                [{"role": "user", "content": _FOLLOW_UP.format(sam=sam_said[-300:], heard=heard)}], [],
                temperature=0)]     # at 0.6 it dropped 8 real requests in 60 (2026-10-18)
    except Exception as e:
        log.warning("follow-up not judged: %s", e.__class__.__name__)
        return "answer"
    found = _FOLLOW_VERDICT.findall(re.sub(r"(?s)<think>.*?</think>", "", "".join(parts)).lower())
    return _FOLLOW_ACTION[found[-1]] if found else "answer"
