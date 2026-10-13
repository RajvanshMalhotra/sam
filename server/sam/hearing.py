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
