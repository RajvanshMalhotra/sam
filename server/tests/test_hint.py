"""Laya's quick read of a request, passed to Evon as a hint (never an order): measured 88% right first tools on
real transcripts with the hint vs 81% without, and 90% with the keyword overrides it replaces (2026-10-14)."""
import httpx
import respx

from sam.hint import ToolHint, hint_note

URL = "http://localhost:8002"


@respx.mock
async def test_a_hint_comes_back_as_a_tool_name():
    respx.post(f"{URL}/hint").mock(return_value=httpx.Response(200, json={"choice": "sights", "confidence": 0.81}))
    async with httpx.AsyncClient() as http:
        assert await ToolHint(http, URL).guess("koi thrilling jagah batao") == "find_places_to_visit"


@respx.mock
async def test_no_hint_when_the_service_is_slow_or_down():
    respx.post(f"{URL}/hint").mock(side_effect=httpx.ConnectError("down"))
    async with httpx.AsyncClient() as http:
        assert await ToolHint(http, URL).guess("x") is None
    assert await ToolHint(None, "").guess("x") is None                 # not configured


def test_the_hint_is_worded_as_a_suggestion():
    assert "use your own judgement" in hint_note("web_search") and "web_search" in hint_note("web_search")
    assert "without a tool" in hint_note("none")
