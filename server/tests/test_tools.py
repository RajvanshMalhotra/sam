import httpx

from dataclasses import replace

from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.google_routes import Route, RouteNotFound
from sam.modes import Mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, PlaceAhead
from sam.tools import TOOLS, ToolBox

ROAD = [(i / 10, 0.0) for i in range(11)]
ROUTE = Route("Hubli", (1.0, 0.0), 111_195, 5400, ROAD)
PUMP = Place("p1", "HP Pump", (0.5, 0.0), 4.2, True)


class StubNavigator:
    """Implements the slice of Navigator that ToolBox uses."""
    def __init__(self, error=None):
        self.error, self.route, self.stops, self.prefetched = error, None, [], 0

    async def start(self, destination_text):
        if self.error:
            raise self.error
        self.route = ROUTE
        return ROUTE

    async def prefetch(self):
        self.prefetched += 1

    async def find_ahead(self, category, query=None, limit=3):
        if self.error:
            raise self.error
        return [PlaceAhead(PUMP, 33.4, 27)]

    def add_stop(self, place_id):
        if self.route is None:
            raise NoRoute()
        self.stops.append(PUMP)
        return PUMP

    def status(self):
        if self.route is None:
            raise NoRoute()
        return {"destination": "Hubli", "remaining_km": 89, "eta_minutes": 72, "stops": []}


def box(nav):
    spawned = []
    return ToolBox(nav, spawn=lambda coro: spawned.append(coro)), spawned


def call(name, **args):
    return ToolCall(id="c1", name=name, arguments=args)


def test_tool_specs_are_well_formed():
    names = {t["function"]["name"] for t in TOOLS}
    assert names == {"start_navigation", "find_places_ahead", "add_stop", "trip_status", "set_mode", "web_search", "quote_line", "remind_before_stop", "what_i_remember", "forget_memory"}
    assert all(t["type"] == "function" and "parameters" in t["function"] for t in TOOLS)


async def test_start_navigation_returns_summary_navigate_action_and_prefetches():
    toolbox, spawned = box(StubNavigator())
    out = await toolbox.run(call("start_navigation", destination="Hubli"))
    assert out.result == {"destination": "Hubli", "distance_km": 111, "duration_minutes": 90}
    assert out.navigate.destination.label == "Hubli" and out.navigate.waypoints == []
    assert len(spawned) == 1
    for coro in spawned:
        coro.close()


async def test_no_gps_fix_becomes_error_result():
    toolbox, _ = box(StubNavigator(error=NoGpsFix()))
    out = await toolbox.run(call("find_places_ahead", category="fuel"))
    assert out.result["error"] == "no_gps_fix" and out.navigate is None


async def test_destination_not_found_sends_no_navigation():
    toolbox, spawned = box(StubNavigator(error=RouteNotFound("xyz")))
    out = await toolbox.run(call("start_navigation", destination="xyz"))
    assert out.result["error"] == "destination_not_found"
    assert out.navigate is None and spawned == []


async def test_maps_outage_becomes_error_result():
    toolbox, _ = box(StubNavigator(error=httpx.ConnectError("down")))
    out = await toolbox.run(call("find_places_ahead", category="fuel"))
    assert out.result["error"] == "maps_unavailable"


async def test_find_places_lists_ids_for_follow_up_add_stop():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("find_places_ahead", category="fuel"))
    assert out.result["places"][0] == {
        "place_id": "p1", "name": "HP Pump", "km_ahead": 33.4, "minutes": 27, "open_now": True, "rating": 4.2,
    }


async def test_unknown_category_is_rejected():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("find_places_ahead", category="spaceport"))
    assert out.result["error"] == "unknown_category"


async def test_add_stop_returns_navigate_with_waypoint():
    nav = StubNavigator()
    toolbox, spawned = box(nav)
    await toolbox.run(call("start_navigation", destination="Hubli"))
    for coro in spawned:
        coro.close()
    out = await toolbox.run(call("add_stop", place_id="p1"))
    assert out.result == {"added": "HP Pump"}
    assert [w.label for w in out.navigate.waypoints] == ["HP Pump"]


async def test_add_stop_without_route_is_error():
    toolbox, _ = box(StubNavigator())
    assert (await toolbox.run(call("add_stop", place_id="p1"))).result["error"] == "no_active_route"


async def test_set_mode_returns_mode():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("set_mode", mode="date"))
    assert out.mode is Mode.DATE and out.result == {"mode": "date"}
    assert (await toolbox.run(call("set_mode", mode="turbo"))).result["error"] == "unknown_mode"


async def test_bad_arguments_and_unknown_tools_do_not_raise():
    toolbox, _ = box(StubNavigator())
    assert (await toolbox.run(ToolCall("c", "trip_status", {"_invalid_json": "{oops"}))).result["error"] == "invalid_arguments"
    assert (await toolbox.run(call("start_navigation", wrong="x"))).result["error"] == "invalid_arguments"
    assert (await toolbox.run(call("launch_rockets"))).result["error"] == "unknown_tool"
    assert (await toolbox.run(call("__init__"))).result["error"] == "unknown_tool"


async def test_start_navigation_names_the_resolved_address():
    nav = StubNavigator()

    async def start(destination_text):
        nav.route = replace(ROUTE, label="Hubballi", address="Hubballi, Karnataka")
        return nav.route

    nav.start = start
    toolbox, spawned = box(nav)
    out = await toolbox.run(call("start_navigation", destination="hubli"))
    assert out.result["destination"] == "Hubballi" and out.result["address"] == "Hubballi, Karnataka"
    for coro in spawned:
        coro.close()


async def test_shouty_place_names_are_spoken_as_words_not_letters():
    class ShoutyNavigator(StubNavigator):
        async def find_ahead(self, category, query=None, limit=3):
            return [PlaceAhead(replace(PUMP, name="CHAI AND COFFEE HOUSE"), 1.0, 2),
                    PlaceAhead(replace(PUMP, id="p2", name="HP Pump"), 2.0, 3)]
    toolbox, _ = box(ShoutyNavigator())
    out = await toolbox.run(call("find_places_ahead", category="coffee"))
    assert [p["name"] for p in out.result["places"]] == ["Chai And Coffee House", "HP Pump"]
