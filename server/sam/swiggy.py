"""Swiggy's Food MCP server: restaurants and dishes near the car, by what the user wants to eat.

Maps knows where places are; Swiggy knows what they serve ("salad", "Subway") and whether they are taking
orders now. Searched at the car's own coordinates, so `distanceKm` is from the car.

Auth is the user's own Swiggy login (OAuth 2.1 + PKCE, phone and OTP in a browser), done once on the Mac by
scripts/swiggy_login.py; the token file lands in var/ on the server. Tokens last 5 days and are refreshed here.
Docs: https://mcp.swiggy.com/builders/docs
"""
import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from sam.geo import LatLng

BASE = "https://mcp.swiggy.com"
FOOD = f"{BASE}/food"
PROTOCOL = "2025-06-18"
REFRESH_BEFORE_S = 600
log = logging.getLogger(__name__)


class SwiggyUnavailable(Exception):
    """Not logged in, token refused, network trouble or a tool error: Sam falls back to Maps. Zomato's too."""


@dataclass(frozen=True)
class Restaurant:
    id: str
    name: str
    km_away: float | None
    open_now: bool | None
    rating: float | None
    area: str | None = None
    cuisines: list[str] = field(default_factory=list)
    dishes: list[str] = field(default_factory=list)   # matching dishes on its menu
    opens_at: str | None = None


class SwiggyAuth:
    """The saved login, refreshed before it runs out. Zomato's MCP logs in the same way (scripts/swiggy_login.py
    --zomato), at its own token endpoint, which takes a form rather than JSON."""
    def __init__(self, http: httpx.AsyncClient, path: Path, token_url: str = f"{BASE}/auth/token", form: bool = False):
        self._http, self._path = http, Path(path)
        self._token_url, self._form = token_url, form
        self._lock = asyncio.Lock()

    async def token(self) -> str:
        async with self._lock:
            try:
                saved = json.loads(self._path.read_text())
            except (OSError, ValueError):
                raise SwiggyUnavailable("not logged in to Swiggy") from None
            if saved.get("expires_at", 0) - time.time() < REFRESH_BEFORE_S:
                saved = await self._refresh(saved)
            return saved["access_token"]

    async def _refresh(self, saved: dict) -> dict:
        try:
            body = {"grant_type": "refresh_token", "refresh_token": saved["refresh_token"],
                    "client_id": saved.get("client_id", "swiggy-mcp")}
            resp = await self._http.post(self._token_url, timeout=10.0, **({"data": body} if self._form else {"json": body}))
            resp.raise_for_status()
            fresh = resp.json()
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise SwiggyUnavailable(f"token refresh failed: {e.__class__.__name__}") from None
        saved |= {"access_token": fresh["access_token"], "refresh_token": fresh.get("refresh_token", saved["refresh_token"]),
                  "expires_at": time.time() + fresh.get("expires_in", 3600)}
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(saved))
        os.chmod(tmp, 0o600)
        tmp.replace(self._path)
        return saved


class SwiggyFood:
    def __init__(self, http: httpx.AsyncClient, auth: SwiggyAuth):
        self._http, self._auth = http, auth
        self._sessions: dict[str, str] = {}
        self._ids = 0

    async def search(self, query: str, at: LatLng, limit: int = 5) -> list[Restaurant]:
        data = await self._call(FOOD, "search_restaurants", {"query": query, "latitude": at[0], "longitude": at[1]})
        dishes: dict[str, list[str]] = {}
        for d in data.get("dishes") or []:
            if d.get("restaurantId") and d.get("name"):
                dishes.setdefault(d["restaurantId"], []).append(d["name"])
        found = [Restaurant(
            id=str(r.get("id", "")), name=r.get("name", "Unnamed"), km_away=r.get("distanceKm"),
            open_now={"OPEN": True, "CLOSED": False, "UNAVAILABLE": False}.get(r.get("availabilityStatus", "")),
            rating=r.get("avgRating"), area=r.get("areaName"), cuisines=list(r.get("cuisines") or [])[:3],
            dishes=dishes.get(str(r.get("id")), [])[:2], opens_at=r.get("nextOpenTime"),
        ) for r in data.get("restaurants") or []]
        # open ones first, nearest first: "kaun se khule hain" is the usual question
        found.sort(key=lambda r: (r.open_now is not True, r.km_away if r.km_away is not None else 1e9))
        return found[:limit]

    async def tool(self, url: str, name: str, arguments: dict) -> dict:
        """Any tool on any of Swiggy's MCP servers (Instamart too), with this login."""
        return await self._call(url, name, arguments)

    async def _call(self, url: str, tool: str, arguments: dict) -> dict:
        token = await self._auth.token()
        try:
            if url not in self._sessions:
                await self._handshake(url, token)
            try:
                result = await self._rpc(url, token, "tools/call", {"name": tool, "arguments": arguments})
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 404:     # 404: the server dropped our session; start a new one
                    raise
                await self._handshake(url, token)
                result = await self._rpc(url, token, "tools/call", {"name": tool, "arguments": arguments})
        except (httpx.HTTPError, ValueError) as e:
            raise SwiggyUnavailable(f"{tool}: {e.__class__.__name__}") from None
        payload = _payload(result)
        if payload.get("success") is False or result.get("isError"):
            raise SwiggyUnavailable(f"{tool}: {(payload.get('error') or {}).get('message', 'error')}")
        return payload.get("data", payload)

    async def _handshake(self, url: str, token: str) -> None:
        self._sessions.pop(url, None)
        await self._rpc(url, token, "initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                                   "clientInfo": {"name": "sam", "version": "0.1"}})
        await self._rpc(url, token, "notifications/initialized", None)

    async def _rpc(self, url: str, token: str, method: str, params: dict | None) -> dict:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not method.startswith("notifications/"):
            self._ids += 1
            msg["id"] = self._ids
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": PROTOCOL}
        if url in self._sessions:
            headers["Mcp-Session-Id"] = self._sessions[url]
        resp = await self._http.post(url, json=msg, headers=headers, timeout=10.0)
        resp.raise_for_status()
        if session := resp.headers.get("mcp-session-id"):
            self._sessions[url] = session
        if "id" not in msg:
            return {}
        reply = _from_sse(resp.text, msg["id"]) if "event-stream" in resp.headers.get("content-type", "") else resp.json()
        if "error" in reply:
            raise ValueError(reply["error"].get("message", "rpc error"))
        return reply.get("result", {})


def _from_sse(text: str, rpc_id: int) -> dict:
    for line in text.splitlines():
        if line.startswith("data:"):
            event = json.loads(line.removeprefix("data:"))
            if event.get("id") == rpc_id:
                return event
    raise ValueError("no reply in event stream")


def _payload(result: dict) -> dict:
    """Swiggy wraps every result as {success, data, message}, as structured content or as JSON text; Zomato as
    {"result": ...}."""
    if isinstance(result.get("structuredContent"), dict):
        content = result["structuredContent"]
        return content["result"] if list(content) == ["result"] and isinstance(content["result"], dict) else content
    for part in result.get("content") or []:
        if part.get("type") == "text":
            try:
                parsed = json.loads(part["text"])
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
    return {}
