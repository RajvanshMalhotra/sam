import json

import httpx
import respx

from sam.adapters.base import ToolCall
from sam.tools import TOOLS, ToolBox
from sam.web_search import TAVILY_URL, WebSearch


@respx.mock
async def test_search_returns_a_short_answer_and_top_snippets():
    route = respx.post(TAVILY_URL).mock(return_value=httpx.Response(200, json={
        "answer": "India won by 5 wickets.",
        "results": [{"title": "Scorecard", "url": "https://x", "content": "India beat Australia " + "x" * 600},
                    {"title": "Report", "url": "https://y", "content": "Kohli 82*"}]}))
    async with httpx.AsyncClient() as http:
        found = await WebSearch(http, "tvly-KEY").search("India match result")
    sent = route.calls.last.request
    assert sent.headers["Authorization"] == "Bearer tvly-KEY"
    body = json.loads(sent.content)
    assert (body["query"], body["include_answer"], body["max_results"]) == ("India match result", True, 3)
    assert found["answer"] == "India won by 5 wickets."
    assert [r["title"] for r in found["results"]] == ["Scorecard", "Report"]
    assert len(found["results"][0]["snippet"]) <= 300   # keep Evon's context small
    assert "url" not in found["results"][0]              # nothing Sam could read out


async def test_web_search_tool_is_offered_to_evon():
    spec = next(t for t in TOOLS if t["function"]["name"] == "web_search")
    assert spec["function"]["parameters"]["required"] == ["query"]


@respx.mock
async def test_toolbox_runs_web_search():
    respx.post(TAVILY_URL).mock(return_value=httpx.Response(200, json={"answer": "28°C, clear.", "results": []}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(navigator=None, search=WebSearch(http, "tvly-KEY"))
        out = await box.run(ToolCall("c1", "web_search", {"query": "Mysuru weather"}))
    assert out.result["answer"] == "28°C, clear."


async def test_without_a_search_key_the_tool_says_so():
    out = await ToolBox(navigator=None).run(ToolCall("c1", "web_search", {"query": "news"}))
    assert out.result == {"error": "web_search_unavailable"}


@respx.mock
async def test_search_outage_becomes_an_error_result():
    respx.post(TAVILY_URL).mock(return_value=httpx.Response(502))
    async with httpx.AsyncClient() as http:
        out = await ToolBox(navigator=None, search=WebSearch(http, "k")).run(
            ToolCall("c1", "web_search", {"query": "news"}))
    assert out.result == {"error": "web_search_unavailable"}
