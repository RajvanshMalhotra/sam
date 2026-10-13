from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LlmEvent:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class SttAdapter(Protocol):
    async def transcribe(self, audio: AsyncIterator[bytes], language_hint: str | None = None) -> str: ...


class LlmAdapter(Protocol):
    def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
               tool_choice: str | None = None) -> AsyncIterator[LlmEvent]: ...  # tool_choice: a tool it must call


class TtsAdapter(Protocol):
    sample_rate: int

    def synthesize(self, text: str, language: str | None = None, voice: str | None = None,
                   speed: float | None = None) -> AsyncIterator[bytes]: ...
