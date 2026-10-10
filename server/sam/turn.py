import asyncio
import json
from typing import Any, Protocol

from sam.adapters.base import LlmAdapter, ToolCall
from sam.modes import Mode
from sam.protocol import Navigate, Priority
from sam.speech import SentenceSplitter, TurnTimer
from sam.tools import SLOW_TOOLS, TOOLS, ToolBox

FILLER = "Ek second, dekhta hoon."
GIVE_UP = "Sorry, abhi nahi ho paaya."


class TurnSink(Protocol):
    async def speak(self, text: str, priority: Priority) -> None: ...
    async def navigate(self, action: Navigate) -> None: ...
    async def mode_changed(self, mode: Mode) -> None: ...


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


class TurnRunner:
    def __init__(self, llm: LlmAdapter, toolbox: ToolBox, timer: TurnTimer, max_tool_rounds: int = 3):
        self._llm = llm
        self._toolbox = toolbox
        self._timer = timer
        self._max_rounds = max_tool_rounds

    async def run(self, system: str, history: list[dict[str, Any]], user_text: str,
                  sink: TurnSink) -> list[dict[str, Any]]:
        messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": user_text}]
        new: list[dict[str, Any]] = [messages[-1]]
        for round_no in range(self._max_rounds + 1):
            text, calls = await self._stream_round(messages, sink)
            if calls and round_no == self._max_rounds:
                calls = []  # out of tool budget: drop the calls so history stays valid
                assistant = _assistant_message(text, calls)
                messages.append(assistant)
                new.append(assistant)
                await sink.speak(GIVE_UP, Priority.ANSWER)
                return new
            assistant = _assistant_message(text, calls)
            messages.append(assistant)
            new.append(assistant)
            if not calls:
                return new
            if round_no == 0 and not text and any(c.name in SLOW_TOOLS for c in calls):
                await sink.speak(FILLER, Priority.ANSWER)
            outcomes = await asyncio.gather(*(self._toolbox.run(c) for c in calls))
            for call, outcome in zip(calls, outcomes):
                if outcome.navigate:
                    await sink.navigate(outcome.navigate)
                if outcome.mode:
                    await sink.mode_changed(outcome.mode)
                tool_message = {"role": "tool", "tool_call_id": call.id,
                                "content": json.dumps(outcome.result, ensure_ascii=False)}
                messages.append(tool_message)
                new.append(tool_message)
        return new  # unreachable: the last round always returns above

    async def _stream_round(self, messages: list[dict[str, Any]], sink: TurnSink) -> tuple[str, list[ToolCall]]:
        splitter = SentenceSplitter()
        parts: list[str] = []
        calls: list[ToolCall] = []
        async for event in self._llm.stream(messages, TOOLS):
            if event.text:
                self._timer.mark("llm_first_text")
                parts.append(event.text)
                for sentence in splitter.feed(event.text):
                    self._timer.mark("first_sentence")
                    await sink.speak(sentence, Priority.ANSWER)
            calls.extend(event.tool_calls)
        rest = splitter.flush()
        if rest:
            self._timer.mark("first_sentence")
            await sink.speak(rest, Priority.ANSWER)
        return "".join(parts), calls
