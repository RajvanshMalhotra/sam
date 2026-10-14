import asyncio

import pytest

from sam.google_places import Place
from sam.google_routes import Route, RouteNotFound
from sam.navigator import Navigator, NoGpsFix, NoRoute, UnknownPlace

ROAD = [(i / 10, 0.0) for i in range(11)]          # ~111 km straight north
ROUTE = Route(label="Testpur", destination=ROAD[-1], distance_m=111_195, duration_s=5400, points=ROAD)
AHEAD = Place("ahead", "Far Pump", (0.5, 0.0), 4.0, True)
NEAR = Place("near", "Near Pump", (0.3, 0.0), None, None)
BEHIND = Place("behind", "Old Pump", (0.1, 0.0), 3.5, True)


DESTINATIONS = {"Testpur": Place("dest", "Testpur", (1.0, 0.0), None, None, "Testpur, Test State")}


class StubRoutes:
    def __init__(self, route=ROUTE, error=None):
        self.route, self.error, self.calls = route, error, []

    async def compute(self, origin, destination, label):
        self.calls.append((destination, label))
        if self.error:
            raise self.error
        return self.route


class StubPlaces:
    def __init__(self, places=(AHEAD, NEAR, BEHIND), fail_query=None, destinations=None):
        self.places, self.fail_query = list(places), fail_query
        self.destinations = DESTINATIONS if destinations is None else destinations
        self.along_calls, self.near_calls = [], []

    async def search_along(self, query, route_points, limit=10):
        self.along_calls.append(query)
        if query == self.fail_query:
            raise RuntimeError("boom")
        return self.places

    async def search_near(self, query, center, radius_m=10_000, limit=10):
        self.near_calls.append(query)
        if query in self.destinations:
            return [self.destinations[query]]
        return self.places


async def started(places=None) -> tuple[Navigator, StubPlaces]:
    stub = places or StubPlaces()
    nav = Navigator(StubRoutes(), stub)
    nav.update_position((0.2, 0.0), 70.0)
    await nav.start("Testpur")
    return nav, stub


async def test_start_without_gps_raises():
    with pytest.raises(NoGpsFix):
        await Navigator(StubRoutes(), StubPlaces()).start("Testpur")


async def test_start_propagates_route_not_found():
    nav = Navigator(StubRoutes(error=RouteNotFound("x")), StubPlaces())
    nav.update_position((0.2, 0.0), 0.0)
    with pytest.raises(RouteNotFound):
        await nav.start("x")


async def test_find_ahead_returns_only_places_ahead_sorted_with_eta():
    nav, _ = await started()
    result = await nav.find_ahead("fuel")
    assert [r.place.id for r in result] == ["near", "ahead"]
    assert (result[0].km_ahead, result[0].minutes) == (11.1, 9)
    assert (result[1].km_ahead, result[1].minutes) == (33.4, 27)


async def test_find_ahead_reuses_cache_until_moved_20_km():
    nav, stub = await started()
    await nav.find_ahead("fuel")
    nav.update_position((0.33, 0.0), 70.0)      # snaps to the next vertex, ~11 km further
    await nav.find_ahead("fuel")
    assert stub.along_calls == ["petrol pump"]
    nav.update_position((0.5, 0.0), 70.0)       # ~33 km from the fetch point
    await nav.find_ahead("fuel")
    assert stub.along_calls == ["petrol pump", "petrol pump"]


async def test_specific_query_always_searches():
    nav, stub = await started()
    await nav.find_ahead("food", query="Kamat")
    await nav.find_ahead("food", query="Kamat")
    assert stub.along_calls == ["Kamat", "Kamat"]


async def test_without_route_searches_near_by_straight_line():
    stub = StubPlaces()
    nav = Navigator(StubRoutes(), stub)
    nav.update_position((0.22, 0.0), 0.0)       # near is 0.08°, behind 0.12°, ahead 0.28° away
    result = await nav.find_ahead("fuel")
    assert stub.near_calls == ["petrol pump"]
    assert [r.place.id for r in result] == ["near", "behind", "ahead"]


async def test_prefetch_fills_four_categories_even_if_one_fails():
    nav, stub = await started(StubPlaces(fail_query="cafe"))
    await nav.prefetch()
    assert sorted(stub.along_calls) == sorted(["petrol pump", "restaurant dhaba", "cafe", "public toilet"])
    await nav.find_ahead("fuel")
    assert stub.along_calls.count("petrol pump") == 1   # served from cache


async def test_add_stop_requires_known_place_and_route():
    nav = Navigator(StubRoutes(), StubPlaces())
    with pytest.raises(NoRoute):
        nav.add_stop("ahead")
    nav, _ = await started()
    with pytest.raises(UnknownPlace):
        nav.add_stop("ahead")                # not seen in any search yet
    await nav.find_ahead("fuel")
    assert nav.add_stop("ahead").name == "Far Pump"
    nav.add_stop("ahead")
    assert [s.id for s in nav.stops] == ["ahead"]   # no duplicates


async def test_status_reports_remaining_distance():
    with pytest.raises(NoRoute):
        Navigator(StubRoutes(), StubPlaces()).status()
    nav, _ = await started()
    assert nav.status() == {"destination": "Testpur", "remaining_km": 89, "eta_minutes": 72, "stops": []}


async def test_start_resolves_spoken_destination_to_a_named_place():
    hubballi = Place("h", "Hubballi", (15.36, 75.12), None, None, "Hubballi, Karnataka")
    routes = StubRoutes()
    nav = Navigator(routes, StubPlaces(destinations={"hubli": hubballi}))
    nav.update_position((0.2, 0.0), 0.0)
    route = await nav.start("hubli")
    assert routes.calls == [((15.36, 75.12), "Hubballi")]
    assert route.address == "Hubballi, Karnataka"


async def test_start_with_unresolvable_destination_raises_without_routing():
    routes = StubRoutes()
    nav = Navigator(routes, StubPlaces(places=[], destinations={}))
    nav.update_position((0.2, 0.0), 0.0)
    with pytest.raises(RouteNotFound):
        await nav.start("asdfgh")
    assert routes.calls == []


async def test_newer_start_wins_over_a_slower_earlier_start():
    release_old = asyncio.Event()

    class SlowOldRoutes:
        async def compute(self, origin, destination, label):
            if label == "Old":
                await release_old.wait()
            return Route(label, destination, 1000, 60, ROAD)

    places = StubPlaces(destinations={"Old": Place("o", "Old", (1.0, 0.0), None, None),
                                      "New": Place("n", "New", (0.9, 0.0), None, None)})
    nav = Navigator(SlowOldRoutes(), places)
    nav.update_position((0.2, 0.0), 0.0)
    old = asyncio.create_task(nav.start("Old"))
    await asyncio.sleep(0)
    await nav.start("New")
    release_old.set()
    await old
    assert nav.route.label == "New"


async def test_minutes_to_a_known_place_follows_the_road():
    nav, _ = await started()
    await nav.find_ahead("fuel")
    assert nav.minutes_to("ahead") == 27
    nav.update_position((0.4, 0.0), 70.0)                 # one road point (11 km) before it
    assert nav.minutes_to("ahead") == 9
    assert nav.minutes_to("near") is None                 # already passed
    with pytest.raises(UnknownPlace):
        nav.minutes_to("nowhere")


async def test_a_town_name_goes_to_the_town_not_a_business_named_after_it():
    # "Karnal" went to "SGO - Karnal", an office, the first Maps hit (2026-10-14)
    routes, places = StubRoutes(), StubPlaces()
    nav = Navigator(routes, places)
    nav.update_position((29.97, 76.88), 0)                # Kurukshetra
    await nav.start("karnal")
    (lat, lng), label = routes.calls[-1]
    assert label == "Karnal" and abs(lat - 29.69) < 0.05 and abs(lng - 76.98) < 0.05 and places.near_calls == []


def test_the_nearest_big_town_of_that_name_wins():
    from sam.towns import town_named
    assert town_named("Chandigarh", (29.97, 76.88))[1:] == (30.73629, 76.7884)     # not the one in Tripura
    assert town_named("chandigarh", (23.5, 91.3))[1:] == (23.50211, 91.33715)
    assert town_named("Mannat dhaba", (29.97, 76.88)) is None
