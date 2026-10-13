import asyncio
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

import httpx

from sam.adapters.base import ToolCall
from sam.google_places import CATEGORY_QUERIES
from sam.google_routes import RouteNotFound
from sam.modes import Mode, parse_mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, UnknownPlace
from sam.protocol import Navigate, NavPoint
from sam.references import REFERENCES, Reference
from sam.web_search import WebSearch


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


TOOLS: list[dict] = [
    _fn("start_navigation",
        "Start navigation to a destination the user names (city, area or place). Opens Google Maps.",
        {"destination": {"type": "string", "description": "e.g. 'Hubli' or 'Lalbagh, Bengaluru'"}},
        ["destination"]),
    _fn("find_places_ahead",
        "Find places on the road ahead (next 50 km, or nearby if no route). Use for any question about "
        "fuel, food, coffee, washrooms, ATMs, hospitals, mechanics or hotels.",
        {"category": {"type": "string", "enum": sorted(CATEGORY_QUERIES)},
         "query": {"type": "string", "description": "Optional specific name or kind, e.g. 'Kamat' or 'clean washroom'"}},
        ["category"]),
    _fn("add_stop",
        "Add a place from find_places_ahead as a stop on the route. Call only after the user said yes.",
        {"place_id": {"type": "string"}}, ["place_id"]),
    _fn("trip_status", "Distance and time remaining to the destination.", {}, []),
    _fn("set_mode", "Switch Sam's mode when the user asks.",
        {"mode": {"type": "string", "enum": [m.value for m in Mode]}}, ["mode"]),
    _fn("quote_line",
        "Say one famous line from the reference list, in character, when the moment clearly fits. "
        "Then still answer normally. Use rarely.",
        {"id": {"type": "string", "description": "A line id from the reference list, e.g. 'picture_baaki'"}},
        ["id"]),
    _fn("web_search",
        "Search the web for anything not about the road: news, cricket scores, weather, facts, "
        "opening hours or events. Answer in one or two spoken sentences.",
        {"query": {"type": "string", "description": "A short search query, e.g. 'India vs Australia score today'"}},
        ["query"]),
]



@dataclass
class ToolOutcome:
    result: dict[str, Any]
    navigate: Navigate | None = None
    mode: Mode | None = None
    quote: Reference | None = None


QUOTE_COOLDOWN_S = 300  # one famous line per five minutes at most; more gets annoying fast
_BY_ID = {r.id: r for r in REFERENCES}


def _speakable(name: str) -> str:
    """ALL-CAPS names ("CHAI AND COFFEE HOUSE") get spelled out letter by letter by Timbre."""
    return name.title() if name.isupper() else name


class ToolBox:
    def __init__(self, navigator: Navigator, search: WebSearch | None = None,
                 spawn: Callable[[Coroutine], Any] = asyncio.create_task,
                 clock: Callable[[], float] = time.monotonic):
        self._nav = navigator
        self._search = search
        self._spawn = spawn
        self._clock = clock
        self._last_quote = float("-inf")
        self._handlers = {
            "start_navigation": self._start_navigation,
            "find_places_ahead": self._find_places_ahead,
            "add_stop": self._add_stop,
            "trip_status": self._trip_status,
            "set_mode": self._set_mode,
            "web_search": self._web_search,
            "quote_line": self._quote_line,
        }

    async def run(self, call: ToolCall) -> ToolOutcome:
        handler = self._handlers.get(call.name)
        if handler is None:
            return ToolOutcome({"error": "unknown_tool"})
        if "_invalid_json" in call.arguments:
            return ToolOutcome({"error": "invalid_arguments"})
        try:
            return await handler(**call.arguments)
        except TypeError:
            return ToolOutcome({"error": "invalid_arguments"})
        except NoGpsFix:
            return ToolOutcome({"error": "no_gps_fix"})
        except RouteNotFound:
            return ToolOutcome({"error": "destination_not_found"})
        except NoRoute:
            return ToolOutcome({"error": "no_active_route"})
        except UnknownPlace:
            return ToolOutcome({"error": "unknown_place_id"})
        except httpx.HTTPError:
            return ToolOutcome({"error": "maps_unavailable"})

    def _navigate(self) -> Navigate:
        route = self._nav.route
        return Navigate(
            destination=NavPoint(lat=route.destination[0], lng=route.destination[1], label=route.label),
            waypoints=[NavPoint(lat=p.location[0], lng=p.location[1], label=p.name) for p in self._nav.stops],
        )

    async def _start_navigation(self, destination: str) -> ToolOutcome:
        route = await self._nav.start(destination)
        self._spawn(self._nav.prefetch())
        result = {"destination": route.label, "distance_km": round(route.distance_m / 1000),
                  "duration_minutes": round(route.duration_s / 60)}
        if route.address:
            result["address"] = route.address
        return ToolOutcome(result, navigate=self._navigate())

    async def _find_places_ahead(self, category: str, query: str | None = None) -> ToolOutcome:
        if category not in CATEGORY_QUERIES:
            return ToolOutcome({"error": "unknown_category"})
        found = await self._nav.find_ahead(category, query)
        if not found:
            return ToolOutcome({"places": [], "note": "nothing found ahead"})
        return ToolOutcome({"places": [
            {"place_id": a.place.id, "name": _speakable(a.place.name), "km_ahead": a.km_ahead, "minutes": a.minutes,
             "open_now": a.place.open_now, "rating": a.place.rating}
            for a in found
        ]})

    async def _add_stop(self, place_id: str) -> ToolOutcome:
        place = self._nav.add_stop(place_id)
        return ToolOutcome({"added": place.name}, navigate=self._navigate())

    async def _trip_status(self) -> ToolOutcome:
        return ToolOutcome(self._nav.status())

    async def _quote_line(self, id: str) -> ToolOutcome:
        ref = _BY_ID.get(id)
        if ref is None:
            return ToolOutcome({"error": "unknown_line"})
        if self._clock() - self._last_quote < QUOTE_COOLDOWN_S:
            return ToolOutcome({"error": "too_soon"})
        self._last_quote = self._clock()
        return ToolOutcome({"played": True, "note": "they just heard it; don't repeat the line"}, quote=ref)

    async def _web_search(self, query: str) -> ToolOutcome:
        if self._search is None:
            return ToolOutcome({"error": "web_search_unavailable"})
        try:
            return ToolOutcome(await self._search.search(query))
        except httpx.HTTPError:
            return ToolOutcome({"error": "web_search_unavailable"})

    async def _set_mode(self, mode: str) -> ToolOutcome:
        parsed = parse_mode(mode)
        if parsed is None:
            return ToolOutcome({"error": "unknown_mode"})
        return ToolOutcome({"mode": parsed.value}, mode=parsed)
