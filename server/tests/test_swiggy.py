"""Swiggy food search over its MCP server: login token, the MCP handshake, and what Sam keeps from a result."""
import json
import time

import httpx
import pytest

from sam.swiggy import SwiggyAuth, SwiggyFood, SwiggyUnavailable

RESTAURANTS = {"success": True, "data": {"query": "salad", "restaurants": [
    {"id": "r1", "name": "Nook The Salad Cafe", "cuisines": ["Salads", "Healthy Food", "Continental", "Bowls"],
     "avgRating": 4.6, "areaName": "Sector 17", "distanceKm": 2.4, "availabilityStatus": "OPEN"},
    {"id": "r2", "name": "Subway", "cuisines": ["Salads", "Snacks"], "avgRating": 4.1, "areaName": "Pipli",
     "distanceKm": 6.0, "availabilityStatus": "CLOSED", "nextOpenTime": "11:00"},
    {"id": "r3", "name": "SUBWAY", "cuisines": ["Salads"], "avgRating": 4.0, "distanceKm": 3.1,
     "availabilityStatus": "OPEN"},
], "dishes": [{"name": "Greek Salad Bowl", "restaurantId": "r1", "price": 249},
              {"name": "Veggie Delite Salad", "restaurantId": "r3"}]}}


def token_file(tmp_path, expires_in=3600, **extra):
    path = tmp_path / "swiggy_token.json"
    path.write_text(json.dumps({"access_token": "A1", "refresh_token": "R1", "client_id": "swiggy-mcp",
                                "expires_at": time.time() + expires_in, **extra}))
    return path


class FakeSwiggy:
    """mcp.swiggy.com: a token endpoint and the Food server, speaking Streamable HTTP (JSON or SSE)."""
    def __init__(self, sse=True, result=RESTAURANTS):
        self.sse, self.result, self.requests, self.sessions = sse, result, [], 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/auth/token":
            body = json.loads(request.content)
            assert body["grant_type"] == "refresh_token" and body["refresh_token"] == "R1"
            return httpx.Response(200, json={"access_token": "A2", "refresh_token": "R2", "expires_in": 432000})
        msg = json.loads(request.content)
        if msg["method"] == "initialize":
            self.sessions += 1
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2025-06-18"}},
                                  headers={"mcp-session-id": f"s{self.sessions}"})
        if msg["method"] == "notifications/initialized":
            return httpx.Response(202)
        assert request.headers["mcp-session-id"] == f"s{self.sessions}"
        reply = {"jsonrpc": "2.0", "id": msg["id"],
                 "result": {"content": [{"type": "text", "text": json.dumps(self.result)}]}}
        if not self.sse:
            return httpx.Response(200, json=reply)
        return httpx.Response(200, text=f"event: message\ndata: {json.dumps(reply)}\n\n",
                              headers={"content-type": "text/event-stream"})


def food(tmp_path, fake, **kw):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    return SwiggyFood(http, SwiggyAuth(http, token_file(tmp_path, **kw)))


@pytest.mark.parametrize("sse", [True, False])
async def test_search_keeps_open_places_near_the_car_with_their_matching_dishes(tmp_path, sse):
    fake = FakeSwiggy(sse=sse)
    found = await food(tmp_path, fake).search("salad", (29.97, 76.88))
    call = json.loads(fake.requests[-1].content)
    assert call["params"] == {"name": "search_restaurants",
                              "arguments": {"query": "salad", "latitude": 29.97, "longitude": 76.88}}
    assert fake.requests[-1].headers["authorization"] == "Bearer A1"
    assert [(r.name, r.km_away, r.open_now, r.rating) for r in found] == [
        ("Nook The Salad Cafe", 2.4, True, 4.6), ("SUBWAY", 3.1, True, 4.0), ("Subway", 6.0, False, 4.1)]
    assert found[0].dishes == ["Greek Salad Bowl"] and found[0].cuisines == ["Salads", "Healthy Food", "Continental"]
    assert found[2].opens_at == "11:00"


async def test_the_handshake_happens_once_per_server(tmp_path):
    fake = FakeSwiggy()
    swiggy = food(tmp_path, fake)
    await swiggy.search("salad", (29.97, 76.88))
    await swiggy.search("biryani", (29.97, 76.88))
    assert fake.sessions == 1


async def test_an_expiring_token_is_refreshed_and_saved(tmp_path):
    fake = FakeSwiggy()
    swiggy = food(tmp_path, fake, expires_in=60)
    await swiggy.search("salad", (29.97, 76.88))
    assert fake.requests[-1].headers["authorization"] == "Bearer A2"
    saved = json.loads((tmp_path / "swiggy_token.json").read_text())
    assert saved["access_token"] == "A2" and saved["refresh_token"] == "R2" and saved["expires_at"] > time.time() + 400000


async def test_no_login_or_a_swiggy_error_is_unavailable_not_a_crash(tmp_path):
    http = httpx.AsyncClient(transport=httpx.MockTransport(FakeSwiggy()))
    with pytest.raises(SwiggyUnavailable):
        await SwiggyFood(http, SwiggyAuth(http, tmp_path / "missing.json")).search("salad", (29.97, 76.88))
    failing = FakeSwiggy(result={"success": False, "error": {"message": "unserviceable"}})
    with pytest.raises(SwiggyUnavailable):
        await food(tmp_path, failing).search("salad", (29.97, 76.88))


async def test_zomatos_token_is_refreshed_with_a_form_at_its_own_endpoint(tmp_path):
    seen = []

    def zomato(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"access_token": "Z2", "refresh_token": "ZR2", "expires_in": 2592000})
    http = httpx.AsyncClient(transport=httpx.MockTransport(zomato))
    auth = SwiggyAuth(http, token_file(tmp_path, expires_in=60), token_url="https://mcp-server.zomato.com/token", form=True)
    assert await auth.token() == "Z2"
    assert str(seen[0].url) == "https://mcp-server.zomato.com/token"
    assert seen[0].headers["content-type"] == "application/x-www-form-urlencoded"
    assert b"grant_type=refresh_token" in seen[0].content and b"refresh_token=R1" in seen[0].content


async def test_a_result_wrapped_in_result_is_unwrapped(tmp_path):
    class Wrapped(FakeSwiggy):
        def __call__(self, request):
            resp = super().__call__(request)
            msg = json.loads(request.content)
            if msg["method"] != "tools/call":
                return resp
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": {
                "structuredContent": {"result": {"addresses": [{"address_id": "7"}]}}, "isError": False}})
    got = await food(tmp_path, Wrapped()).tool("https://mcp-server.zomato.com/mcp", "get_saved_addresses_for_user", {})
    assert got == {"addresses": [{"address_id": "7"}]}
