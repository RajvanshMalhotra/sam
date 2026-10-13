import json

import httpx
import respx

from sam.adapters.base import ToolCall
from sam.tools import TOOLS, ToolBox
from sam.web_search import SEARCH_URL, WebSearch


@respx.mock
async def test_search_returns_top_news_and_web_snippets_for_india():
    route = respx.post(SEARCH_URL).mock(return_value=httpx.Response(200, json={"success": True, "data": {
        "news": [{"title": "India beat Australia by 5 wickets", "url": "https://n", "snippet": "Kohli 82*",
                  "date": "2 hours ago"}],
        "web": [{"title": "Scorecard", "url": "https://x", "description": "India v Australia " + "x" * 600},
                {"title": "Report", "url": "https://y", "description": "Kohli stars"}]}}))
    async with httpx.AsyncClient() as http:
        found = await WebSearch(http, "fc-KEY").search("India match result")
    sent = route.calls.last.request
    assert sent.headers["Authorization"] == "Bearer fc-KEY"
    body = json.loads(sent.content)
    assert (body["query"], body["limit"], body["country"], body["sources"]) == ("India match result", 3, "IN", ["news", "web"])
    assert [r["title"] for r in found["results"]] == ["India beat Australia by 5 wickets", "Scorecard", "Report"]
    assert found["results"][0] == {"title": "India beat Australia by 5 wickets", "snippet": "Kohli 82*", "when": "2 hours ago"}
    assert len(found["results"][1]["snippet"]) <= 300   # keep Evon's context small
    assert all("url" not in r for r in found["results"])  # nothing Sam could read out


async def test_web_search_tool_is_offered_to_evon():
    spec = next(t for t in TOOLS if t["function"]["name"] == "web_search")
    assert spec["function"]["parameters"]["required"] == ["query"]


@respx.mock
async def test_toolbox_runs_web_search():
    respx.post(SEARCH_URL).mock(return_value=httpx.Response(200, json={"success": True, "data": {
        "web": [{"title": "Mysuru weather", "description": "28°C, clear."}]}}))
    async with httpx.AsyncClient() as http:
        box = ToolBox(navigator=None, search=WebSearch(http, "fc-KEY"))
        out = await box.run(ToolCall("c1", "web_search", {"query": "Mysuru weather"}))
    assert out.result["results"][0]["snippet"] == "28°C, clear."


async def test_without_a_search_key_the_tool_says_so():
    out = await ToolBox(navigator=None).run(ToolCall("c1", "web_search", {"query": "news"}))
    assert out.result == {"error": "web_search_unavailable"}


@respx.mock
async def test_search_outage_becomes_an_error_result():
    respx.post(SEARCH_URL).mock(return_value=httpx.Response(502))
    async with httpx.AsyncClient() as http:
        out = await ToolBox(navigator=None, search=WebSearch(http, "k")).run(
            ToolCall("c1", "web_search", {"query": "news"}))
    assert out.result == {"error": "web_search_unavailable"}
