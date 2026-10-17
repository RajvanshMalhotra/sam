import json

import httpx2

from sam.adapters.openai_compat import OpenAICompatLlm

BASE = "http://evon.test/v1"


def sse(*chunks: dict) -> bytes:
    lines = []
    for delta in chunks:
        lines.append("data: " + json.dumps({
            "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "model",
            "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
        }))
    lines.append("data: [DONE]")
    return ("\n\n".join(lines) + "\n\n").encode()


def llm_replying(body: bytes) -> tuple[OpenAICompatLlm, list]:
    """The openai SDK speaks httpx2, so requests are intercepted with an httpx2 MockTransport."""
    seen: list = []

    def handler(request):
        seen.append(request)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return OpenAICompatLlm(base_url=BASE, api_key="k", model="model", http_client=client), seen


async def test_streams_text_deltas_and_disables_thinking():
    llm, seen = llm_replying(sse({"role": "assistant", "content": "Petrol pump "}, {"content": "6 km par hai."}))
    events = [e async for e in llm.stream([{"role": "user", "content": "petrol?"}], tools=[])]
    assert [e.text for e in events] == ["Petrol pump ", "6 km par hai."]
    body = json.loads(seen[-1].content)
    assert body["stream"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "tools" not in body


async def test_assembles_streamed_tool_call_arguments():
    llm, seen = llm_replying(sse(
        {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                         "function": {"name": "find_places_ahead", "arguments": ""}}]},
        {"tool_calls": [{"index": 0, "function": {"arguments": '{"category": '}}]},
        {"tool_calls": [{"index": 0, "function": {"arguments": '"fuel"}'}}]},
    ))
    tools = [{"type": "function", "function": {"name": "find_places_ahead", "parameters": {"type": "object"}}}]
    events = [e async for e in llm.stream([{"role": "user", "content": "petrol?"}], tools=tools)]
    calls = events[-1].tool_calls
    assert len(calls) == 1
    assert (calls[0].id, calls[0].name, calls[0].arguments) == ("call_1", "find_places_ahead", {"category": "fuel"})
    assert json.loads(seen[-1].content)["tools"] == tools


async def test_malformed_tool_arguments_are_flagged_not_raised():
    llm, _ = llm_replying(sse({"tool_calls": [{"index": 0, "id": "c", "type": "function",
                                     "function": {"name": "trip_status", "arguments": "{oops"}}]}))
    events = [e async for e in llm.stream([{"role": "user", "content": "kitna door?"}], tools=[])]
    assert events[-1].tool_calls[0].arguments == {"_invalid_json": "{oops"}


async def test_a_tool_can_be_required_by_name():
    llm, seen = llm_replying(sse({"role": "assistant", "content": ""}))
    tools = [{"type": "function", "function": {"name": "remind_before_stop", "parameters": {}}}]
    _ = [e async for e in llm.stream([{"role": "user", "content": "x"}], tools=tools, tool_choice="remind_before_stop")]
    body = json.loads(seen[-1].content)
    assert body["tool_choice"] == {"type": "function", "function": {"name": "remind_before_stop"}}
    _ = [e async for e in llm.stream([{"role": "user", "content": "x"}], tools=tools)]
    assert "tool_choice" not in json.loads(seen[-1].content)


def thinking_llm(*bodies: bytes, budget: int = 3) -> tuple[OpenAICompatLlm, list]:
    seen: list = []
    replies = list(bodies)

    def handler(request):
        seen.append(request)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=replies.pop(0))

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return OpenAICompatLlm(base_url=BASE, api_key="k", model="model", http_client=client, enable_thinking=True,
                           thinking_budget=budget), seen


TOOLS = [{"type": "function", "function": {"name": "search", "parameters": {"type": "object"}}}]


async def test_thinking_is_capped_and_never_spoken():
    llm, seen = thinking_llm(sse({"reasoning": "They want a pump."}, {"content": "Pump 2 km आगे है।"}), budget=10)
    events = [e async for e in llm.stream([{"role": "user", "content": "petrol?"}], tools=TOOLS)]
    assert [e.text for e in events] == ["Pump 2 km आगे है।"]
    body = json.loads(seen[-1].content)
    assert body["chat_template_kwargs"] == {"enable_thinking": True} and body["thinking_token_budget"] == 10


async def test_the_last_round_without_tools_does_not_think():
    # thinking there planned a search it couldn't make, and said nothing (2026-10-17)
    llm, seen = thinking_llm(sse({"content": "Kuch nahi mila."}))
    [e async for e in llm.stream([{"role": "user", "content": "dhaba?"}], tools=[])]
    body = json.loads(seen[-1].content)
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and "thinking_token_budget" not in body


async def test_a_round_cut_off_at_the_budget_is_asked_again_without_thinking():
    # cut off mid-thought, Evon went on reasoning in the reply, which would have been spoken
    cut = sse({"reasoning": "a"}, {"reasoning": "b"}, {"reasoning": "c"}, {"content": "Hmm, maybe another search"})
    llm, seen = thinking_llm(cut, sse({"content": "Starbucks 0.3 km पर है।"}))
    events = [e async for e in llm.stream([{"role": "user", "content": "coffee?"}], tools=TOOLS)]
    assert [e.text for e in events] == ["Starbucks 0.3 km पर है।"]
    assert json.loads(seen[-1].content)["chat_template_kwargs"] == {"enable_thinking": False}
