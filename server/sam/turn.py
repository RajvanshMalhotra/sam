import asyncio
import json
import logging
import re
import unicodedata
from typing import Any, Protocol

from sam.adapters.base import LlmAdapter, ToolCall
from sam.modes import Mode
from sam.protocol import Briefing, Navigate, PhoneAction, Places, Priority
from sam.persona import EXAMPLE_MARKER, EXAMPLES
from sam.references import REFERENCES, Reference
from sam.speech import SentenceSplitter, TurnTimer
from sam.speller import Speller, all_english, spoke_hinglish
from sam.tools import TOOLS, ToolBox

# said only when a lookup or Evon is actually slow, rotated so Sam never sounds like a recording
FILLERS = ["हम्म…", "एक sec…", "रुको ज़रा…", "अच्छा…", "बस एक moment…"]
REPEATED = ("You just said that in your last answer, word for word. They want something different: look it up again "
            "another way, or say in one line that you found nothing else.")
# Asked "petrol pump kahan hai", Evon sometimes said the prompt's own style sentence ("... pump 0.4 km आगे है") as if
# found, 2-4 times in 6 (2026-10-16); those sentences carry the example marker now, so they are caught and looked up
BORROWED = ("Those places and numbers are from the examples, not this trip. Look it up with your tools, or say in one "
            "line that you don't know.")
_MARKUP = re.compile(r"<tool_call>.*?(?:</tool_call>|\Z)|\{\s*\"name\"\s*:.*?\}\s*\}|</?tool_call>|<\|[^|>]*\|>"
                     r"|</?function[^>]*>", re.DOTALL)
NOT_REMINDED = "Reminder set नहीं हो पाया; जगह का नाम एक बार फिर बताइए।"
# "2 minute पहले बताऊँगा" said with no reminder set (2026-10-14): a promise only remind_before_stop can make
_PROMISES_REMINDER = re.compile(r"(?:minute|मिनट)\s*(?:पहले|pehle|pahle)|\bremind\b|याद\s*दिला", re.IGNORECASE)
# Sam's voice is a woman's; Evon sometimes slips into the masculine for herself
_FEMININE = [(re.compile("([ूऊ])([ँं])गा(?![\u0900-\u0963\u0966-\u097F])"), r"\1\2गी"),   # दूँगा, बताऊँगा; । and ॥ end a word
             (re.compile(r"(\S+)ता हूँ"), r"\1ती हूँ"), (re.compile(r"(\S+)ता हूं"), r"\1ती हूं"),
             (re.compile(r"रहा हूँ"), "रही हूँ"), (re.compile(r"गया हूँ"), "गई हूँ")]


def feminine(sentence: str) -> str:
    for pattern, repl in _FEMININE:
        sentence = pattern.sub(repl, sentence)
    return sentence


# Distances, directions and "open" are only ever Maps facts. With nothing from Maps in the conversation (Maps down,
# so Evon fell back to web search), Evon said "Krishna Cafe 3 km आगे है, खुला है" from a TripAdvisor list (2026-10-14).
NOT_FROM_MAPS = "दूरी और खुला है या नहीं, यह Maps से ही पक्का बता सकती हूँ।"
_MAPS_FACT = re.compile(r'"(?:km_ahead|km_away|distance_km|remaining_km|open_now)"')
_NEEDS_MAPS = re.compile(r"\d+(?:[.,]\d+)?\s*(?:km|किलोमीटर|kilomet)|आगे है|खुला|खुले|खुली|\bopen\b", re.IGNORECASE)
# Talking over Sam stops him and becomes the next request; one that only says "stop" needs no answer
_HUSH = re.compile(
    r"(?:(?:hey\s+)?sam|सैम|ok|okay|ओके|bas|बस|arre|अरे|yaar|यार|please|प्लीज़)?\s*"
    r"(?:stop|cancel|bas|bas\s+karo|bas\s+bas|ruko|ruk\s+jao|chup|chup\s+karo|chup\s+raho|rehne\s+do|rahne\s+do|"
    r"band\s+karo|shut\s+up|chhodo|chodo|enough|quiet|"
    r"स्टॉप|कैंसल|बस\s*करो|बस\s*बस|रुको|रुक\s*जाओ|चुप|चुप\s*करो|चुप\s*रहो|रहने\s*दो|बंद\s*करो|छोड़ो|बस)"
    r"(?:\s+(?:karo|please|yaar|यार|प्लीज़|it|now|abhi|अभी))*", re.IGNORECASE)


def is_hush(text: str) -> bool:
    words = re.sub(r"[^\w\s\u0900-\u097F]", " ", text).strip()
    return bool(words) and bool(_HUSH.fullmatch(" ".join(words.split())))


# "haan", "hmm", "achha" said while Sam talks are listening noises, not an interruption ("hai ji" is how Prisma
# writes "haan ji")
_BACKCHANNEL = re.compile(
    r"(?:(?:haan|haa|han|ha|hai|haina|na|hmm+|hm+|mm+|achha|accha|acha|ok|okay|theek\s+hai|thik\s+hai|sahi|sahi\s+hai|ji|"
    r"right|yes|yeah|yep|nice|wah|waah|cool|oh+|uh\s+huh|got\s+it|"
    r"हाँ|हां|हम्म|हम|अच्छा|ओके|ठीक\s*है|सही|सही\s*है|जी|वाह)\s*)+", re.IGNORECASE)


def is_backchannel(text: str) -> bool:
    words = re.sub(r"[^\w\s\u0900-\u097F]", " ", text).strip()
    return bool(words) and bool(_BACKCHANNEL.fullmatch(" ".join(words.split()) + " "))


# A pause after "…delhi ja raha hoon toh" is a breath, not the end. Measured on 80 Latin-script Hinglish
# requests cut where people pause (2026-10-14): this word rule answers 38/40 finished ones and holds 29/40
# unfinished ones; LiveKit's turn detector managed 31/23 (trained on Devanagari) and Evon 19/39.
_DANGLING = {"toh", "to", "aur", "ki", "ke", "ka", "ya", "jo", "jahan", "jahaan", "matlab", "but", "and", "so", "that",
             "like", "phir", "lekin", "agar", "mujhe", "ek", "sa", "se", "mein", "ko", "hum", "kya", "jab", "woh", "wala",
             "suno", "na", "the", "or", "because", "kyunki", "tab", "the", "a", "an", "of", "for", "with", "my"}
_DANGLING_PAIRS = {"you know", "i mean", "can you", "kya tum", "aur haan", "jahan pe", "jahaan pe", "jahan par", "jahaan par",
                   "jis mein", "jisme", "jismein"}


def sounds_unfinished(text: str) -> bool:
    words = re.sub(r"[^\w\s'-]", " ", text.lower()).split()
    return bool(words) and (words[-1] in _DANGLING or " ".join(words[-2:]) in _DANGLING_PAIRS)


log = logging.getLogger(__name__)
# per LLM reply: a runaway reply stops here. It was 2, and "give me the top five cafes" could never get more than
# two, whatever Evon wrote (2026-10-17, convo eval); brevity is the persona's job
MAX_SENTENCES = 5
DIDNT_HEAR = "Sorry, ठीक से सुन नहीं पाई। एक बार फिर बोलिए?"
TOO_SLOW = "इस बार जवाब आने में देर हो गई। एक बार फिर पूछिए?"
OUT_OF_LOOKUPS = ("No more lookups this turn. Answer them now from what you found; if it isn't what they asked for, "
                  "say so in one line and what they could try.")


def _norm(text: str) -> str:
    """Lower-case, punctuation and spacing removed; Hindi vowel signs kept (they are not \\w)."""
    kept = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in text)
    return " ".join(kept.lower().split())


_LINES = {_norm(r.line): r for r in REFERENCES}


class TurnSink(Protocol):
    async def speak(self, text: str, priority: Priority) -> None: ...
    async def navigate(self, action: Navigate) -> None: ...
    async def mode_changed(self, mode: Mode) -> None: ...
    async def quote(self, ref: Reference) -> None: ...
    async def phone(self, action: PhoneAction) -> None: ...
    async def show(self, places: Places) -> None: ...
    async def voice_changed(self, name: str) -> None: ...    # "" is Sam's own voice
    async def brief(self, briefing: Briefing) -> None: ...


def trim_history(history: list[dict[str, Any]], max_messages: int = 20) -> list[dict[str, Any]]:
    if len(history) <= max_messages:
        return list(history)
    tail = history[-max_messages:]
    for i, message in enumerate(tail):
        if message["role"] == "user":
            return tail[i:]
    return []


def _assistant_message(text: str, calls: list[ToolCall]) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = [
            {"id": c.id, "type": "function",
             "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)}}
            for c in calls
        ]
    return message


def _same_lookup(call: ToolCall) -> str:
    """'search{"what": "Cafe", "near": "delhi "}' and 'search{"near": "Delhi", "what": "cafe"}' are one lookup."""
    args = {k: " ".join(v.casefold().split()) if isinstance(v, str) else v
            for k, v in call.arguments.items() if v not in (None, "", [])}
    if call.name == "phone" and isinstance(args.get("action"), str):   # one note (or alarm…) a turn, however worded:
        args = {"action": args["action"]}                               # "note kar lo" saved two (2026-11-10)
    if call.name == "web_search" and isinstance(args.get("query"), str):   # same words, any order
        args["query"] = " ".join(sorted(set(args["query"].split())))
    return call.name + json.dumps(args, sort_keys=True, ensure_ascii=False)


class EarlyLookups:
    """While Evon thinks (1-2 s), a quick call without thinking guesses the lookups, and those start at once: a
    lookup Evon then asks for too is ready, or nearly. Only lookups that change nothing run early (a search, the
    web, trip status, memory); a route, a reminder, a stop or a phone action waits for Evon's own decision."""

    def __init__(self, llm: LlmAdapter, toolbox: ToolBox, messages: list[dict[str, Any]]):
        self._toolbox = toolbox
        self._started: dict[str, asyncio.Task] = {}
        self.used = 0
        self._asked: list[str] = []
        self._guess = asyncio.create_task(self._start(llm, list(messages)))

    async def _start(self, llm: LlmAdapter, messages: list[dict[str, Any]]) -> None:
        async for event in llm.stream(messages, TOOLS):
            for call in event.tool_calls:
                if self._toolbox.harmless(call):
                    self._started.setdefault(_same_lookup(call), asyncio.create_task(self._toolbox.run(call)))

    async def run(self, call: ToolCall):
        task = self._started.pop(_same_lookup(call), None)
        self._asked.append(_same_lookup(call)[:80])
        if task is None:
            return await self._toolbox.run(call)
        self.used += 1
        return await task

    def close(self) -> None:
        if self.used or self._started:
            log.info("early lookups: %d used, %d not needed; guessed %s, asked %s", self.used, len(self._started),
                     [k[:80] for k in self._started], self._asked)
        self._guess.cancel()
        for task in self._started.values():   # guessed, but not what Evon wanted
            task.cancel()


class TurnRunner:
    def __init__(self, llm: LlmAdapter, toolbox: ToolBox, timer: TurnTimer, max_tool_rounds: int = 3,
                 first_output_deadline_s: float = 1.5, speller: Speller | None = None, filler_after_s: float = 1.0,
                 early: LlmAdapter | None = None):
        self._llm = llm
        self._early = early   # a quick, unthinking model that starts lookups while llm thinks
        self._filler_after = filler_after_s
        self._next_filler = 0
        self._speller = speller
        self._toolbox = toolbox
        self._timer = timer
        self._max_rounds = max_tool_rounds
        self._deadline = first_output_deadline_s
        self._filler_spoken = False

    async def run(self, system: str, history: list[dict[str, Any]], user_text: str,
                  sink: TurnSink, context: str | None = None, force_tool: str | None = None) -> list[dict[str, Any]]:
        note = [{"role": "system", "content": context}] if context else []
        messages = [{"role": "system", "content": system}, *EXAMPLES, *note, *history,
                    {"role": "user", "content": user_text}]
        new: list[dict[str, Any]] = [messages[-1]]
        self._filler_spoken = False
        self._quoted: set[str] = set()
        self._said_not_from_maps = self._said_not_reminded = False
        self._hinglish = spoke_hinglish(user_text)
        last = next((m.get("content") or "" for m in reversed(history) if m["role"] == "assistant" and m.get("content")), "")
        self._last_answer = {_norm(x) for x in re.split(r"(?<=[.!?।])\s+", last) if x.strip()}
        self._repeated = self._spoke = self._borrowed = False
        retried = False
        # each lookup or action runs once a turn: Evon sent one alarm 3 times in a row (2026-11-10); a repeat gets the
        # first result, and what it sent to the phone or the map is not sent again
        ran: dict[str, Any] = {}
        sent: set[int] = set()
        for round_no in range(self._max_rounds + 1):
            last = round_no == self._max_rounds   # out of lookups: answer from what was found
            if last:   # with tools gone and no word why, Evon said nothing at all (2026-10-17, convo eval)
                messages.append({"role": "system", "content": OUT_OF_LOOKUPS})
            from_maps = "km" in (context or "") or any(   # this conversation only: the worked examples have Maps results
                m["role"] == "tool" and _MAPS_FACT.search(m["content"]) for m in [*history, *new])
            forced = force_tool if round_no == 0 else None
            early = EarlyLookups(self._early, self._toolbox, messages) if self._early and not last and not forced \
                else None
            try:
                text, calls = await self._stream_round(messages, sink, watch_deadline=round_no == 0,
                                                       tools=[] if last else TOOLS, tool_choice=forced,
                                                       from_maps=from_maps)
            except BaseException:
                if early:
                    early.close()
                raise
            if early and not calls:   # an answer, or a retry: nothing early is needed
                early.close()
                early = None
            if last:
                calls = []  # a model that still asks for tools is ignored, so history stays valid
            assistant = _assistant_message(text, calls)
            messages.append(assistant)
            new.append(assistant)
            if not calls and (self._repeated or self._borrowed) and not self._spoke and not retried and not last:
                # asked again for something *else*, Evon said its last answer word for word (2026-10-14)
                retried = True
                messages.pop(), new.pop()
                messages.append({"role": "system", "content": BORROWED if self._borrowed else REPEATED})
                continue
            if not calls:
                return new
            keys = [_same_lookup(c) for c in calls]
            fresh = {k: c for k, c in reversed(list(zip(keys, calls))) if k not in ran}

            async def run_once(fresh=fresh, keys=keys, early=early):
                got = await asyncio.gather(*((early or self._toolbox).run(c) for c in fresh.values()))
                ran.update(zip(fresh.keys(), got))
                return [ran[k] for k in keys]
            lookups = asyncio.ensure_future(run_once())
            if early:
                lookups.add_done_callback(lambda _, e=early: e.close())
            lookups.add_done_callback(lambda _: self._timer.mark("tools_done"))
            if not text and not self._filler_spoken:
                try:      # a quick lookup needs no filler; a slow one gets one short line
                    outcomes = await asyncio.wait_for(asyncio.shield(lookups), self._filler_after)
                except TimeoutError:
                    await self._filler(sink)
                    outcomes = await lookups
            else:
                outcomes = await lookups
            if all(o.say for o in outcomes):        # e.g. a reminder: confirmed in the result's own words, no LLM round
                for call, outcome in zip(calls, outcomes):
                    once = id(outcome) not in sent
                    sent.add(id(outcome))
                    if once and outcome.navigate:
                        await sink.navigate(outcome.navigate)
                    if once and outcome.phone:
                        await sink.phone(outcome.phone)
                    messages.append(tool_message := {"role": "tool", "tool_call_id": call.id,
                                                     "content": json.dumps(outcome.result, ensure_ascii=False)})
                    new.append(tool_message)
                    if once:
                        await sink.speak(self._in_their_language(outcome), Priority.ANSWER)
                spoken = list({id(o): o for o in outcomes}.values())
                new.append({"role": "assistant", "content": " ".join(self._in_their_language(o) for o in spoken)})
                return new
            for call, outcome in zip(calls, outcomes):
                once = id(outcome) not in sent
                sent.add(id(outcome))
                if once and outcome.navigate:
                    await sink.navigate(outcome.navigate)
                if once and outcome.phone:
                    await sink.phone(outcome.phone)
                if outcome.show:
                    await sink.show(outcome.show)
                if outcome.mode:
                    await sink.mode_changed(outcome.mode)
                if outcome.voice is not None:
                    await sink.voice_changed(outcome.voice)
                if outcome.brief:
                    await sink.brief(outcome.brief)
                if outcome.quote:
                    self._quoted.add(outcome.quote.id)
                    await sink.quote(outcome.quote)
                tool_message = {"role": "tool", "tool_call_id": call.id,
                                "content": json.dumps(outcome.result, ensure_ascii=False)}
                messages.append(tool_message)
                new.append(tool_message)
        return new  # unreachable: the last round never has tool calls

    def _in_their_language(self, outcome) -> str:
        return outcome.say_en if outcome.say_en and not self._hinglish else outcome.say

    async def _filler(self, sink: TurnSink) -> None:
        self._filler_spoken = True
        filler = FILLERS[self._next_filler % len(FILLERS)]
        self._next_filler += 1
        await sink.speak(filler, Priority.ANSWER)

    async def _stream_round(self, messages: list[dict[str, Any]], sink: TurnSink,
                            watch_deadline: bool, tools: list[dict],
                            tool_choice: str | None = None, from_maps: bool = True) -> tuple[str, list[ToolCall]]:
        splitter = SentenceSplitter()
        said: list[str] = []
        calls: list[ToolCall] = []
        first_output = asyncio.Event()

        async def say(sentence: str) -> None:
            sentence = _MARKUP.sub(" ", sentence).strip()   # Evon sometimes writes a tool call as text
            if not sentence or sentence.startswith("{") or sentence.startswith("["):
                return
            if EXAMPLE_MARKER in sentence:           # the model borrowed a place from the worked examples
                self._borrowed = True
                return
            if _norm(sentence) in self._last_answer:   # never the last answer again, word for word
                self._repeated = True
                return
            if _PROMISES_REMINDER.search(sentence):       # a set reminder is confirmed by its own result, not here
                log.info("not said, no reminder was set: %s", sentence)
                if self._said_not_reminded:
                    return
                self._said_not_reminded = True
                sentence = NOT_REMINDED
            if not from_maps and _NEEDS_MAPS.search(sentence):
                log.info("not said, no Maps data for it: %s", sentence)
                if self._said_not_from_maps:
                    return
                self._said_not_from_maps = True
                sentence = NOT_FROM_MAPS
            ref = _LINES.get(_norm(sentence))
            if ref is not None:                      # a famous line: in character, and only once per turn
                if ref.id not in self._quoted:
                    self._quoted.add(ref.id)
                    await sink.quote(ref)
                return
            if len(said) < MAX_SENTENCES:
                self._timer.mark("first_sentence_written")       # before respelling: what the speller costs
                if self._speller and self._hinglish and all_english(sentence):
                    sentence = await self._speller.to_hinglish(sentence)
                elif self._speller:
                    sentence = await self._speller.respell(sentence)
                sentence = feminine(sentence)
                self._spoke = True
                said.append(sentence)
                self._timer.mark("first_sentence")
                await sink.speak(sentence, Priority.ANSWER)

        async def filler_if_slow() -> None:
            await asyncio.sleep(self._deadline)
            if not first_output.is_set():
                await self._filler(sink)

        watchdog = asyncio.create_task(filler_if_slow()) if watch_deadline else None
        try:
            await self._consume(messages, tools, splitter, say, calls, first_output, tool_choice)
        finally:
            if watchdog:
                watchdog.cancel()
        rest = splitter.flush()
        if rest:
            await say(rest)
        # history holds only what was said aloud, so a "haan" never answers an unheard question
        return " ".join(said), calls

    async def _consume(self, messages: list[dict[str, Any]], tools: list[dict], splitter: SentenceSplitter,
                       say, calls: list[ToolCall], first_output: asyncio.Event,
                       tool_choice: str | None = None) -> None:
        async for event in self._llm.stream(messages, tools, tool_choice):
            if event.text or event.tool_calls:
                first_output.set()
            if event.text:
                self._timer.mark("llm_first_text")
                for sentence in splitter.feed(event.text):
                    await say(sentence)
            if event.tool_calls:
                self._timer.mark("tool_call")
            calls.extend(event.tool_calls)
