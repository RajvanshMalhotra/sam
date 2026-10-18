"""Dev/test stand-ins. Never used in a demo: real speech is Gnani Prisma/Timbre."""
import copy
import math
from array import array
from collections.abc import AsyncIterator
from typing import Any

from sam.adapters.base import LlmEvent


class FakeStt:
    def __init__(self, transcript: str = ""):
        self.transcript = transcript

    async def transcribe(self, audio: AsyncIterator[bytes], language_hint: str | None = None) -> str:
        async for _ in audio:
            pass
        return self.transcript


class FakeLlm:
    def __init__(self, replies: list[list[LlmEvent]]):
        self._replies = list(replies)
        self.received: list[list[dict[str, Any]]] = []
        self.tools_seen: list[list[dict[str, Any]]] = []
        self.tool_choices: list[str | None] = []

    async def stream(self, messages, tools, tool_choice=None, think=None, temperature=0.6) -> AsyncIterator[LlmEvent]:
        self.received.append(copy.deepcopy(messages))
        self.tools_seen.append(tools)
        self.tool_choices.append(tool_choice)
        for event in self._replies.pop(0):
            yield event


class EchoLlm:
    async def stream(self, messages, tools, tool_choice=None, think=None, temperature=0.6) -> AsyncIterator[LlmEvent]:
        last_user = next(m["content"] for m in reversed(messages) if m["role"] == "user")
        yield LlmEvent(text=f"Aapne kaha: {last_user}.")


def _beep(sample_rate: int, seconds: float, freq: float = 440.0) -> bytes:
    n = int(sample_rate * seconds)
    samples = array("h", (int(8000 * math.sin(2 * math.pi * freq * i / sample_rate)) for i in range(n)))
    return samples.tobytes()  # little-endian on x86/ARM


class FakeTts:
    sample_rate = 16000

    async def synthesize(self, text: str, language: str | None = None, voice: str | None = None,
                         speed: float | None = None) -> AsyncIterator[bytes]:
        yield _beep(self.sample_rate, 0.2)
