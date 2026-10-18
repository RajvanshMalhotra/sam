import json
from collections.abc import AsyncIterator
from typing import Any

import httpx2
from openai import AsyncOpenAI

from sam.adapters.base import LlmEvent, ToolCall


class OpenAICompatLlm:
    """Evon v3.3 behind vLLM/SGLang (or Gnani's hosted endpoint) via the OpenAI chat API."""

    def __init__(self, base_url: str, api_key: str, model: str,
                 enable_thinking: bool = False, max_tokens: int = 300,
                 http_client: httpx2.AsyncClient | None = None, thinking_budget: int | None = None):
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=10.0, max_retries=1,
                                   http_client=http_client)
        self._model = model
        self._enable_thinking = enable_thinking
        self._max_tokens = max_tokens
        self._thinking_budget = thinking_budget   # vLLM ends the thinking after this many tokens

    async def stream(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
                     tool_choice: str | None = None, think: bool | None = None,
                     temperature: float = 0.6) -> AsyncIterator[LlmEvent]:
        # The last, tool-less round only words what was found: thinking there planned another search it couldn't
        # make, and said nothing at all (2026-10-17, convo eval). A judge without tools asks to think (think=True).
        thinking = (self._enable_thinking and bool(tools)) if think is None else (think and self._enable_thinking)
        async for event in self._stream(messages, tools, tool_choice, thinking, temperature):
            yield event

    async def _stream(self, messages, tools, tool_choice, think: bool, temperature: float = 0.6) -> AsyncIterator[LlmEvent]:
        stream = await self._open(messages, tools, tool_choice, think, temperature)
        reasoned = reasoned_chars = 0
        partial: dict[int, dict[str, str]] = {}
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            extra = delta.model_extra or {}
            if thought := extra.get("reasoning") or extra.get("reasoning_content"):
                reasoned += 1
                reasoned_chars += len(thought)
                continue
            # a chunk is a token on a quiet server, several under load: count both ways (3+ characters a token; at 4,
            # a cut-off one slipped through and was spoken, 2026-10-17)
            cut = reasoned >= self._thinking_budget - 1 or reasoned_chars >= self._thinking_budget * 3 \
                if self._thinking_budget else False
            if think and cut and not partial:
                # cut off at the budget, Evon carries on reasoning in the reply, and that would be spoken
                # ("Starbucks, Indian Coffee House... Hmm. Maybe another search?"): this round again, no thinking
                await stream.close()
                async for event in self._stream(messages, tools, tool_choice, False, temperature):
                    yield event
                return
            if delta.content:
                yield LlmEvent(text=delta.content)
            for tc in delta.tool_calls or []:
                slot = partial.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["args"] += tc.function.arguments
        if partial:
            yield LlmEvent(tool_calls=_calls(partial))

    async def _open(self, messages, tools, tool_choice, think: bool, temperature: float = 0.6):
        kwargs: dict[str, Any] = {}
        if tools:
            kwargs["tools"] = tools
        if tool_choice:
            kwargs["tool_choice"] = {"type": "function", "function": {"name": tool_choice}}
        return await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=True,
            temperature=temperature,
            top_p=0.95,
            max_tokens=self._max_tokens,
            extra_body={"chat_template_kwargs": {"enable_thinking": think},
                        **({"thinking_token_budget": self._thinking_budget} if think and self._thinking_budget else {})},
            **kwargs,
        )


def _calls(partial: dict[int, dict[str, str]]) -> list[ToolCall]:
    calls = []
    for index in sorted(partial):
        slot = partial[index]
        try:
            args = json.loads(slot["args"] or "{}")
            if not isinstance(args, dict):
                args = {"_invalid_json": slot["args"]}
        except json.JSONDecodeError:
            args = {"_invalid_json": slot["args"]}
        calls.append(ToolCall(id=slot["id"] or f"call_{index}", name=slot["name"], arguments=args))
    return calls
