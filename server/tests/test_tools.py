import asyncio
import httpx
import pytest

from dataclasses import replace

from sam.adapters.base import ToolCall
from sam.google_places import Place
from sam.google_routes import Route, RouteNotFound
from sam.modes import Mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, PlaceAhead
from sam.tools import SONG_NONE, TOOLS, ToolBox

ROAD = [(i / 10, 0.0) for i in range(11)]
ROUTE = Route("Hubli", (1.0, 0.0), 111_195, 5400, ROAD)
PUMP = Place("p1", "HP Pump", (0.5, 0.0), 4.2, True)


class StubNavigator:
    """Implements the slice of Navigator that ToolBox uses."""
    def __init__(self, error=None):
        self.error, self.route, self.stops, self.prefetched = error, None, [], 0
        self.position = None
        self.arrived = False
        self.parked_minutes = None
        self.progress_km = 0.0
        self.searched_near: list = []

    async def find_near(self, query, radius_km=60, limit=8, center=None):
        if self.error:
            raise self.error
        self.searched_near.append((query, center))
        return [(PUMP, 1.2)]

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

    def place(self, place_id):
        return PUMP

    def known_places(self):
        return [PUMP]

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
    assert names == {"start_navigation", "search", "phone", "call", "music", "shopping_list", "open_booking", "send_whatsapp", "send_email", "send_telegram", "ask_back", "add_stop", "trip_status", "set_mode", "set_voice", "suit_up", "web_search", "quote_line", "remind_before_stop", "what_i_remember", "forget_memory", "save_pickup", "song_memory", "order_groceries", "place_grocery_order", "order_food", "place_food_order"}
    assert all(t["type"] == "function" and "parameters" in t["function"] for t in TOOLS)


async def test_start_navigation_returns_summary_navigate_action_and_prefetches():
    toolbox, spawned = box(StubNavigator())
    out = await toolbox.run(call("start_navigation", destination="Hubli"))
    assert out.result == {"destination": "Hubli", "distance_km": 111, "duration_minutes": 90}
    assert out.navigate.destination.label == "Hubli" and out.navigate.waypoints == []
    assert out.navigate.path == ROAD          # the test page drives the car along it
    assert len(spawned) == 1
    for coro in spawned:
        coro.close()


async def test_no_gps_fix_becomes_error_result():
    toolbox, _ = box(StubNavigator(error=NoGpsFix()))
    out = await toolbox.run(call("search", what="fuel"))
    assert out.result["error"] == "no_gps_fix" and out.navigate is None


async def test_destination_not_found_sends_no_navigation():
    toolbox, spawned = box(StubNavigator(error=RouteNotFound("xyz")))
    out = await toolbox.run(call("start_navigation", destination="xyz"))
    assert out.result["error"] == "destination_not_found"
    assert out.navigate is None and spawned == []


async def test_maps_outage_becomes_error_result():
    toolbox, _ = box(StubNavigator(error=httpx.ConnectError("down")))
    out = await toolbox.run(call("search", what="fuel"))
    assert out.result["error"] == "maps_unavailable"


async def test_find_places_lists_ids_for_follow_up_add_stop():
    nav = StubNavigator()
    nav.route = ROUTE
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="fuel"))
    assert out.result["places"][0] == {
        "place_id": "p1", "name": "HP Pump", "km_ahead": 33.4, "minutes": 27, "open_now": True, "rating": 4.2,
    }


async def test_any_kind_of_place_is_searched_as_asked_and_an_empty_one_is_rejected():
    # a road-needs list made Evon file "aage koi mandir" as a hospital or washroom search (2026-10-16)
    class Asked(StubNavigator):
        async def find_ahead(self, category, query=None, limit=3):
            self.asked = (category, query)
            return [PlaceAhead(PUMP, 3.0, 4)]
    nav = Asked()
    nav.route = ROUTE
    toolbox, _ = box(nav)
    await toolbox.run(call("search", what="temple"))
    assert nav.asked == ("", "temple")
    await toolbox.run(call("search", what="toilet"))
    assert nav.asked == ("washroom", None)                 # Maps' own words for a road need
    out = await toolbox.run(call("search", what=" "))
    assert out.result["error"] == "invalid_arguments"


async def test_around_the_car_once_arrived_or_parked_along_the_route_while_driving():
    nav = StubNavigator()
    nav.route = ROUTE
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="temple"))
    assert nav.searched_near == [] and "km_ahead" in out.result["places"][0]       # driving: the road ahead
    nav.arrived = True                                       # checked in at the hotel: "aage" is no longer the road
    out = await toolbox.run(call("search", what="temple"))
    assert nav.searched_near == [("temple", None)] and out.result["places"][0]["km_away"] == 1.2
    nav.arrived, nav.parked_minutes = False, 25               # parked a while on the way: around the car too
    await toolbox.run(call("search", what="temple"))
    assert len(nav.searched_near) == 2


async def test_around_another_town_searches_there():
    nav = StubNavigator()
    nav.route = ROUTE
    toolbox, _ = box(nav)
    toolbox._locate = lambda near: asyncio.sleep(0, (30.73, 76.78))
    out = await toolbox.run(call("search", what="hotel", near="Chandigarh"))
    assert nav.searched_near == [("hotel", (30.73, 76.78))]
    assert out.result["near"] == "Chandigarh" and "area" in out.result["places"][0]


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
    nav = ShoutyNavigator()
    nav.route = ROUTE
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="coffee"))
    assert [p["name"] for p in out.result["places"]] == ["Chai And Coffee House", "HP Pump"]


async def test_tool_calls_are_logged_only_when_switched_on(caplog):
    # SAM_LOG_TOOLS turns this on for testing; by default the server keeps no conversation content in its logs
    import logging
    from sam.app import log_tools
    toolbox, _ = box(StubNavigator())
    with caplog.at_level(logging.INFO):
        log_tools(False)
        await toolbox.run(call("set_mode", mode="date"))
        assert "set_mode" not in caplog.text
        log_tools(True)
        await toolbox.run(call("set_mode", mode="date"))
    assert 'tool set_mode({"mode": "date"}) -> {"mode": "date"}' in caplog.text


async def test_naming_a_destination_while_asking_for_places_starts_the_route_and_searches_along_it():
    # Evon picks find_places_ahead for "Delhi ja raha hoon, raaste mein dhabe" but fills in where they're going
    nav = StubNavigator()
    toolbox, spawned = box(nav)
    out = await toolbox.run(call("search", what="food", destination="Hubli"))
    assert nav.route is ROUTE and len(spawned) == 1                       # route started, corridor prefetched
    assert out.navigate.destination.label == "Hubli"
    assert out.result["route"] == {"destination": "Hubli", "distance_km": 111, "duration_minutes": 90}
    assert out.result["places"][0]["name"] == "HP Pump"
    for coro in spawned:
        coro.close()


async def test_the_same_destination_again_does_not_restart_the_route():
    nav = StubNavigator()
    toolbox, spawned = box(nav)
    await toolbox.run(call("start_navigation", destination="Hubli"))
    await toolbox.run(call("remind_before_stop", place_id="p1"))
    out = await toolbox.run(call("search", what="food", destination="hubli"))
    assert out.navigate is None and "route" not in out.result and len(spawned) == 1
    assert toolbox._reminders == {"p1": 5}                                 # the reminder survives
    for coro in spawned:
        coro.close()


async def test_places_near_the_car_need_no_destination():
    nav = StubNavigator()
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="fuel"))
    assert nav.route is None and out.navigate is None and "route" not in out.result


async def test_a_destination_maps_cannot_find_is_reported_not_searched_near_the_car():
    toolbox, _ = box(StubNavigator(error=RouteNotFound("Atlantis")))
    out = await toolbox.run(call("search", what="food", destination="Atlantis"))
    assert out.result == {"error": "destination_not_found"}


def test_one_search_finds_every_kind_of_place():
    # three place tools made Evon guess where we drew the lines (2026-10-16)
    names = [t["function"]["name"] for t in TOOLS]
    assert "search" in names and not {"find_places", "find_food", "find_places_to_visit"} & set(names)


async def test_each_place_says_what_kind_it_is_so_a_business_matching_the_words_is_seen_for_what_it_is():
    # "peaceful jagah" once matched "Peaceful Yoga Academy"; Evon now sees it is a gym and can pass on it
    nav = StubNavigator()

    async def find_near(query, radius_km=60, limit=8, center=None):
        return [(Place("y", "Peaceful Yoga Academy", (0, 0), 4.9, None, types=("point_of_interest", "gym")), 1.0)]
    nav.find_near = find_near
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="peaceful place"))
    assert out.result["places"][0]["kind"] == "gym"


async def test_an_outing_is_never_a_cafe_or_a_motel_that_matched_the_words():
    # "thrilling places" offered "Thrilling 22", a cafe, and "haunted places" a motel, on a real drive (2026-11-09)
    nav = StubNavigator()

    async def find_near(query, radius_km=60, limit=8, center=None):
        return [(Place("c", "Thrilling 22", (0, 0), 4.9, None, types=("cafe", "food")), 1.0),
                (Place("m", "Motel Banyan", (0, 0), 4.3, None, types=("motel", "lodging")), 2.0),
                (Place("f", "Morni Fort", (0, 0), 4.4, None, types=("historical_landmark", "tourist_attraction")), 3.0)]
    nav.find_near = find_near
    toolbox, _ = box(nav)
    for asked in ("thrilling places", "haunted places", "ghumne ki jagah"):
        out = await toolbox.run(call("search", what=asked))
        assert [p["name"] for p in out.result["places"]] == ["Morni Fort"], asked
    out = await toolbox.run(call("search", what="cafe"))                    # asked for one: it stays
    assert "Thrilling 22" in [p["name"] for p in out.result["places"]]


async def test_the_town_the_car_is_already_in_is_not_a_destination():
    # told the car is near Thanesar, Evon filled destination="Thanesar" for "petrol pump paas mein?" and
    # "Kurukshetra mein shaant jagah" -- a route to where you already are
    for town in ("Thanesar", "kurukshetra"):
        nav = StubNavigator()
        nav.position = (29.9695, 76.8783)
        toolbox, spawned = box(nav)
        out = await toolbox.run(call("search", what="fuel", destination=town))
        assert nav.route is None and out.navigate is None and "route" not in out.result and not spawned
        assert out.result["places"]


def test_a_long_route_is_thinned_for_the_phone_but_keeps_both_ends():
    from sam.tools import thin
    road = [(i / 10000, 0.0) for i in range(5001)]
    path = thin(road)
    assert len(path) <= 400 and path[0] == road[0] and path[-1] == road[-1]


class StubSwiggy:
    def __init__(self, found=(), error=None):
        self.found, self.error, self.asked = list(found), error, []

    async def search(self, query, at, limit=5):
        self.asked.append((query, at))
        if self.error:
            raise self.error
        return self.found


async def test_food_around_the_car_comes_from_maps_and_swiggy_together():
    # Swiggy knows menus and what is open; Maps also has the dhaba in the hills that Swiggy never will
    from sam.swiggy import Restaurant
    nav = StubNavigator()
    nav.position = (29.97, 76.88)
    swiggy = StubSwiggy([Restaurant("r1", "SUBWAY", 3.1, True, 4.0, "Pipli", ["Salads"], ["Veggie Delite Salad"]),
                         Restaurant("r2", "Nook", 6.0, False, 4.6, opens_at="11:00")])
    tools = ToolBox(nav, food=swiggy)
    out = await tools.run(call("search", what="food"))
    assert swiggy.asked == [("food", (29.97, 76.88))] and out.result["places"][0]["name"] == "HP Pump"
    assert out.result["restaurants"][0] == {"name": "Subway", "area": "Pipli", "km_away": 3.1, "open_now": True,
                                           "rating": 4.0, "serves": ["Salads"], "dishes": ["Veggie Delite Salad"],
                                           "from": "Swiggy"}
    assert out.result["restaurants"][1]["opens_at"] == "11:00"


async def test_swiggy_is_left_out_on_the_road_and_for_things_that_are_not_food():
    from sam.swiggy import SwiggyUnavailable
    nav = StubNavigator()
    nav.position, nav.route = (29.97, 76.88), ROUTE
    swiggy = StubSwiggy()
    await ToolBox(nav, food=swiggy).run(call("search", what="food"))           # driving: Maps along the road
    nav.route = None
    await ToolBox(nav, food=swiggy).run(call("search", what="washroom"))
    assert swiggy.asked == []
    out = await ToolBox(nav, food=StubSwiggy(error=SwiggyUnavailable("not logged in"))).run(call("search", what="food"))
    assert out.result["places"][0]["name"] == "HP Pump" and "restaurants" not in out.result


@pytest.mark.parametrize("text,place", [
    ("yaar mein delhi ja raha hoon toh beech mein badhiya dhaba batana", "delhi"),
    ("hum chandigarh ja rahe hain raaste mein chai", "chandigarh"),
    ("kurukshetra university jaana hai, kuch khaane ko", "kurukshetra university"),
    ("Mysuru chalo", "Mysuru"),
    ("ghar ja raha hoon", None), ("bhook lagi hai", None), ("aage chalo", None), ("washroom jaana hai", None),
    # a kind of place, not a place: "thrilling places lekar" was routed to a homestay (2026-11-09)
    ("mujhe thrilling places lekar chalo", None), ("kahin ghumne le chalo", None),
    ("koi achhi jagah le chalo", None), ("adventure wali jagah chalna hai", None),
    ("mujhe starbucks le chalo", "starbucks"), ("Lalbagh lekar chalo", "Lalbagh"),
])
def test_where_they_said_they_are_going(text, place):
    from sam.tools import going_to
    assert going_to(text) == place


async def test_a_stop_search_starts_the_route_they_named_in_the_same_breath():
    # "mein delhi ja raha hoon ... dhaba batana": Evon searched near the car and never started Delhi (2026-10-14)
    nav = StubNavigator()
    toolbox, spawned = box(nav)
    toolbox.said_destination = "Hubli"
    out = await toolbox.run(call("search", what="biryani"))
    assert out.result["route"]["destination"] == "Hubli" and out.navigate is not None
    assert "menu" in out.result["note"]
    for coro in spawned:
        coro.close()


class VisitNavigator(StubNavigator):
    def __init__(self, found):
        super().__init__()
        self.position, self.found, self.asked = (29.96, 76.83), found, []

    async def find_near(self, query, radius_km=60, limit=8, center=None):
        self.asked.append(query)
        found = self.found.get(query.replace("tourist attractions", "").replace("tourist attraction", "").strip(), [])
        self.known = {**getattr(self, "known", {}), **{p.id: p for p, _ in found}}
        return found

    def place(self, place_id):
        return self.known[place_id]


def sight(name, km, rating=4.5):
    return (Place(name.lower().replace(" ", "_"), name, (0.0, 0.0), rating, None, f"{name}, Haryana"), km)


async def test_places_they_have_been_to_are_left_out():
    # "kal brahmasaravar gaya, aur aisi jagah batao": Evon recommended Brahma Sarovar twice (2026-10-14)
    nav = VisitNavigator({"places to visit": [sight("Brahma Sarovar", 2.1), sight("Jyotisar", 8.4)]})
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="places to visit", exclude=["Brahmasarovar"]))
    assert [p["name"] for p in out.result["places"]] == ["Jyotisar"] and out.result["places"][0]["km_away"] == 8.4


async def test_places_already_suggested_are_left_out_by_their_id():
    # "three more": Evon passed the place_ids it had just read out, and got the same five again (2026-10-17)
    sandoz = (Place("ChIJczQDUH_9DDkR", "Cafe Sandoz", (0.0, 0.0), 4.8, True, "CP, Delhi"), 0.3)
    nav = VisitNavigator({"cafe": [sandoz, sight("Diggin", 4.1)]})
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="cafe", exclude=["ChIJczQDUH_9DDkR"]))
    assert [p["name"] for p in out.result["places"]] == ["Diggin"]


async def test_nothing_found_is_said_plainly():
    nav = VisitNavigator({"lake": [sight("Brahma Sarovar", 2.1)]})
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="lake", exclude=["Brahma Sarovar"]))
    assert out.result["places"] == [] and "nothing found" in out.result["note"]


async def test_a_set_reminder_carries_its_own_confirmation():
    nav = StubNavigator()
    toolbox, spawned = box(nav)
    await toolbox.run(call("start_navigation", destination="Hubli"))
    toolbox.said_minutes = 10
    out = await toolbox.run(call("remind_before_stop", place_id="p1", minutes_before=2))
    assert out.result["minutes_before"] == 10 and out.say == "HP Pump से 10 minute पहले बता दूँगी।"
    for coro in spawned:
        coro.close()


async def test_wahin_chalo_goes_to_the_place_sam_just_suggested():
    # "chalo chalte vahin pe" after Raja Karn Ka Kila was suggested: places-to-visit had no ids, so Evon routed
    # to "Thanesar", the town the car was already in (2026-10-14)
    nav = VisitNavigator({"ruins": [sight("Raja Karn Ka Kila", 1.7)]})
    nav.started_at = []

    async def start_at(place):
        nav.started_at.append(place.name)
        nav.route = ROUTE
        return replace(ROUTE, label=place.name)
    nav.start_at = start_at
    toolbox, spawned = box(nav)
    found = await toolbox.run(call("search", what="ruins"))
    place_id = found.result["places"][0]["place_id"]
    out = await toolbox.run(call("start_navigation", place_id=place_id))
    assert nav.started_at == ["Raja Karn Ka Kila"] and out.result["destination"] == "Raja Karn Ka Kila"
    for coro in spawned:
        coro.close()


async def test_the_town_the_car_is_in_is_not_where_they_want_to_go():
    nav = StubNavigator()
    nav.position = (29.97, 76.83)                          # Thanesar
    toolbox, _ = box(nav)
    out = await toolbox.run(call("start_navigation", destination="Thanesar"))
    assert out.result["error"] == "already_there" and nav.route is None


async def test_a_search_can_be_somewhere_other_than_where_the_car_is():
    # "I'm going to Delhi for a day, what to visit": the search could only look around the car (Kurukshetra)
    from sam.google_places import Place as P
    nav = VisitNavigator({})
    asked = []

    async def find_near(query, radius_km=60, limit=8, center=None):
        asked.append((query, center))
        return [(P("lg", "Lodhi Garden", (28.59, 77.22), 4.6, None, "Lodhi Rd, New Delhi", ("park",)), 1.2)]
    nav.find_near = find_near
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="sunset point", near="Delhi"))
    assert asked and all(c is not None and abs(c[0] - 28.65) < 0.1 for _, c in asked)
    assert out.result["places"][0] == {"place_id": "lg", "name": "Lodhi Garden", "kind": "park",
                                       "area": "Lodhi Rd, New Delhi", "open_now": None, "rating": 4.6}
    assert out.result["near"] == "Delhi"


async def test_asking_back_speaks_the_question_as_written():
    toolbox, _ = box(StubNavigator())
    out = await toolbox.run(call("ask_back", question="कुछ खाने का मन है या कहीं घूमने का?"))
    assert out.say == "कुछ खाने का मन है या कहीं घूमने का?"
    assert (await toolbox.run(call("ask_back", question=" "))).result["error"] == "invalid_arguments"


class NoRouteThere(StubNavigator):
    async def start(self, destination_text):
        raise RouteNotFound(destination_text)


async def test_a_route_that_cant_be_found_never_sinks_the_search():
    # "mujhe star bucks jaana hai": no route to "star bucks", and the search for Starbucks failed with it (2026-10-17)
    nav = NoRouteThere()
    toolbox, _ = box(nav)
    toolbox.said_destination = "star bucks"
    out = await toolbox.run(call("search", what="Starbucks"))
    assert out.result["route"]["error"] == "destination_not_found" and out.result["places"]


async def test_a_route_is_confirmed_in_english_too():
    toolbox, spawned = box(StubNavigator())
    out = await toolbox.run(call("start_navigation", destination="Hubli"))
    assert "का रास्ता" in out.say and out.say_en.startswith("Route to Hubli")
    for coro in spawned:
        coro.close()


def test_only_lookups_that_change_nothing_may_start_early():
    toolbox, _ = box(StubNavigator())
    assert toolbox.harmless(call("search", what="cafe")) and toolbox.harmless(call("web_search", query="score"))
    assert not toolbox.harmless(call("start_navigation", destination="Hubli"))
    assert not toolbox.harmless(call("remind_before_stop", place="Starbucks"))
    toolbox.said_destination = "Delhi"          # "Delhi ja raha hoon, dhaba batao": this search starts the route
    assert not toolbox.harmless(call("search", what="dhaba"))


async def test_a_search_puts_what_it_found_on_the_car_screen():
    nav = VisitNavigator({"cafe": [sight("Blue Tokai", 1.2), sight("Big Chill", 2.0, rating=4.4)]})
    out = await ToolBox(nav).run(call("search", what="cafe"))
    assert out.show.title == "cafe"
    assert [(c.name, c.rating, c.area, c.km) for c in out.show.places] == [
        ("Blue Tokai", 4.5, "Blue Tokai, Haryana", 1.2), ("Big Chill", 4.4, "Big Chill, Haryana", 2.0)]


@pytest.mark.parametrize("minutes,hi,en", [
    (45, "45 minute", "45 minutes"), (60, "1 घंटा", "1 hour"), (325, "5 घंटे 25 minute", "5 h 25 min"),
    (120, "2 घंटे", "2 hours"),
])
def test_a_long_drive_is_said_in_hours(minutes, hi, en):
    # "325 km, लगभग 325 minute" on a real drive to Vrindavan (2026-11-09)
    from sam.tools import trip_time
    assert trip_time(minutes) == (hi, en)


async def test_googles_daily_limit_is_said_as_that_not_as_a_place_that_doesnt_exist():
    # every route was "destination_not_found" once Google's daily quota ran out (429), 2026-11-10
    import httpx
    nav = StubNavigator()

    async def start(destination):
        raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "https://routes.googleapis.com"),
                                    response=httpx.Response(429))
    nav.start = start
    toolbox, _ = box(nav)
    out = await toolbox.run(call("start_navigation", destination="Vrindavan"))
    assert out.result["error"] == "maps_busy"


async def test_an_outing_keeps_sights_ahead_of_shops():
    # "thrilling places" became "places to visit" and a print shop came back with the sights (2026-11-10)
    nav, asked = StubNavigator(), []

    async def find_near(query, radius_km=60, limit=8, center=None):
        asked.append(query)
        return [(Place("p", "SR Kotla Prints", (0, 0), 4.5, None, types=("store", "point_of_interest")), 2.6),
                (Place("q", "Purana Qila", (0, 0), 4.4, None, types=("historical_landmark", "tourist_attraction")), 1.4),
                (Place("k", "Adventure Island", (0, 0), 4.2, None, types=("amusement_park",)), 9.0)]
    nav.find_near = find_near
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="places to visit"))
    # the print shop goes; which sight suits the moment (a fort at 3 am, a park by day) is Evon's to choose
    assert [p["name"] for p in out.result["places"]] == ["Purana Qila", "Adventure Island"]


async def test_a_place_under_a_kilometre_is_given_in_metres():
    # "India Gate 0 km" for a place 50 m away (2026-11-10)
    nav = StubNavigator()

    async def find_near(query, radius_km=60, limit=8, center=None):
        return [(Place("g", "India Gate", (0, 0), 4.6, None, types=("tourist_attraction",)), 0.05)]
    nav.find_near = find_near
    toolbox, _ = box(nav)
    place = (await toolbox.run(call("search", what="india gate"))).result["places"][0]
    assert place.get("metres_away") == 50 and "km_away" not in place


async def test_what_is_open_now_comes_first_and_closed_places_are_marked():
    # at 3 am a closed theme park led the answer for "thrilling" (2026-11-10): the hour decides what's on offer
    nav = StubNavigator()

    async def find_near(query, radius_km=60, limit=8, center=None):
        return [(Place("a", "Adventure Island", (0, 0), 4.2, False, types=("amusement_park",)), 1.0),
                (Place("m", "Malcha Mahal", (0, 0), 4.1, None, types=("historical_landmark",)), 5.8),
                (Place("k", "Khooni Darwaza", (0, 0), 4.0, True, types=("historical_landmark",)), 2.3)]
    nav.find_near = find_near
    toolbox, _ = box(nav)
    out = await toolbox.run(call("search", what="thrilling"))
    assert [p["name"] for p in out.result["places"]] == ["Khooni Darwaza", "Malcha Mahal", "Adventure Island"]
    assert "closed" in out.result["choose"].lower()


class IdeasLlm:
    """Answers the "which places do these results name" question; records it."""
    def __init__(self, reply):
        self.reply, self.asked = reply, []

    async def stream(self, messages, tools, tool_choice=None):
        from sam.adapters.base import LlmEvent
        self.asked.append(messages[-1]["content"])
        yield LlmEvent(text=self.reply)


class Web:
    def __init__(self):
        self.queries = []

    async def search(self, query):
        self.queries.append(query)
        return {"results": [{"title": "Haunted places in Delhi to visit at night",
                             "snippet": "Malcha Mahal, an abandoned hunting lodge in the Ridge forest; Khooni Darwaza."}]}


async def test_a_mood_asks_the_web_for_ideas_then_finds_them_on_maps():
    # Maps matched "thrilling" in names (a cafe); the web knows Malcha Mahal is haunted (2026-11-10)
    from datetime import datetime
    nav, web = StubNavigator(), Web()
    nav.position = (28.6129, 77.2295)
    malcha = Place("m", "Malcha Mahal", (28.59, 77.17), 4.1, None, types=("historical_landmark",))

    async def find_near(query, radius_km=60, limit=8, center=None):
        if "malcha" in query.lower():
            return [(malcha, 5.8)]
        return [(Place("a", "Adventure Island", (0, 0), 4.2, False, types=("amusement_park",)), 14.5)]
    nav.find_near = find_near
    llm = IdeasLlm("Malcha Mahal | abandoned, haunted hunting lodge in the forest\nSome Place Not On Maps | x")
    toolbox = ToolBox(nav, web, llm=llm, now=lambda: datetime(2026, 11, 10, 3, 0))
    out = await toolbox.run(call("search", what="thrilling places"))
    assert "delhi" in web.queries[0].lower() and "night" in web.queries[0].lower()
    first = out.result["places"][0]
    assert first["name"] == "Malcha Mahal" and "haunted" in first["known_for"]
    assert "Adventure Island" in [p["name"] for p in out.result["places"]]


async def test_an_errand_never_asks_the_web():
    nav, web = StubNavigator(), Web()
    nav.position = (28.6129, 77.2295)
    toolbox = ToolBox(nav, web, llm=IdeasLlm("x | y"))
    await toolbox.run(call("search", what="petrol pump"))
    await toolbox.run(call("search", what="hotel"))
    assert web.queries == []


async def test_ideas_for_another_town_say_where_they_are_not_how_far_from_its_centre():
    # "tourist spots in Delhi" read "Khooni Darwaza 0.2 km away": 0.2 km from the town's centre, not the car (2026-11-10)
    from datetime import datetime
    nav, web = StubNavigator(), Web()
    nav.position = (29.97, 76.88)
    malcha = Place("m", "Malcha Mahal", (28.59, 77.17), 4.1, None, "Ridge forest, New Delhi",
                   types=("historical_landmark",))

    async def find_near(query, radius_km=60, limit=8, center=None):
        return [(malcha, 0.4)] if "malcha" in query.lower() else []
    nav.find_near = find_near
    toolbox = ToolBox(nav, web, llm=IdeasLlm("Malcha Mahal | haunted lodge"), now=lambda: datetime(2026, 11, 10, 18, 0))

    async def locate(name):
        return (28.61, 77.21)
    toolbox._locate = locate
    out = await toolbox.run(call("search", what="haunted places", in_town="Delhi"))
    place = out.result["places"][0]
    assert place["name"] == "Malcha Mahal" and "km_away" not in place and "metres_away" not in place
    assert place["area"] == "Ridge forest, New Delhi"


async def test_song_memory_answers_which_song_played_where_and_offers_the_way_back(tmp_path):
    from datetime import datetime
    from sam.taste import Taste
    taste = Taste(tmp_path)
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), at=(30.45, 78.07),
                 town="Mussoorie", place="Kempty Falls", stopped=True)
    tb = ToolBox(StubNavigator(), taste=taste, user=lambda: "u",
                 now=lambda: datetime(2026, 11, 10, 9, 0))
    out = await tb.run(call("song_memory", place="Kempty Falls", when="yesterday"))
    song = out.result["songs"][0]
    assert song["title"] == "Roobaroo" and song["artist"] == "A.R. Rahman" and song["when"] == "yesterday evening"
    assert song["destination"] == "Kempty Falls, Mussoorie"
    out = await tb.run(call("song_memory", song="roobaroo"))
    assert out.result["songs"][0]["destination"] == "Kempty Falls, Mussoorie"
    assert (await tb.run(call("song_memory", song="Tum Hi Ho"))).result == {"songs": [], "note": SONG_NONE}
    assert tb.harmless(call("song_memory", song="x"))


async def test_song_memory_without_a_song_log_says_so():
    tb = ToolBox(StubNavigator())
    assert (await tb.run(call("song_memory", song="x"))).result == {"error": "song_memory_unavailable"}


async def test_forgetting_everything_also_forgets_the_songs_and_where_they_played(tmp_path):
    from datetime import datetime
    from sam.taste import Taste
    taste = Taste(tmp_path)
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), at=(30.45, 78.07))
    taste.record("v", "Kesariya", "Arijit Singh", "t2", datetime(2026, 11, 9, 17, 40))
    tb = ToolBox(StubNavigator(), taste=taste, user=lambda: "u")
    await tb.run(call("forget_memory", everything=True))
    assert taste.plays("u") == [] and len(taste.plays("v")) == 1


async def test_a_place_given_as_the_song_still_finds_what_played_there(tmp_path):
    from datetime import datetime
    from sam.taste import Taste
    taste = Taste(tmp_path)    # Evon passed song="Lodhi" for "kal Lodhi Garden mein kaunsa gaana tha" (2026-11-10 eval)
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), at=(28.59, 77.22),
                 town="New Delhi", place="Lodhi Garden")
    tb = ToolBox(StubNavigator(), taste=taste, user=lambda: "u", now=lambda: datetime(2026, 11, 10, 9, 0))
    out = await tb.run(call("song_memory", song="Lodhi"))
    assert out.result["songs"][0]["title"] == "Roobaroo"


def test_a_place_row_tells_reviews_and_price_when_known():
    rich = Place("h1", "Hotel Saffron", (29.96, 76.88), 4.5, True, reviews=2310, price="moderate")
    row = ToolBox._place(rich, km_away=3.2)
    assert row["reviews"] == 2310 and row["price"] == "moderate"
    assert "reviews" not in ToolBox._place(PUMP, km_away=3.2) and "price" not in ToolBox._place(PUMP, km_away=3.2)


async def test_asking_to_play_a_remembered_song_plays_it(tmp_path):
    from datetime import datetime
    from sam.taste import Taste
    taste = Taste(tmp_path)    # Evon named the song from the fort but didn't play it (2026-11-10 eval)
    taste.record("u", "Phir Se Ud Chala", "Mohit Chauhan", "t1", datetime(2026, 11, 9, 15, 30), place="Red Fort")
    tb = ToolBox(StubNavigator(), taste=taste, user=lambda: "u", now=lambda: datetime(2026, 11, 10, 9, 0))
    tb.said_text = "ab woh gaana chalao jo kal fort pe chala tha"
    out = await tb.run(call("song_memory", song="fort"))
    assert out.phone.action == "play" and out.phone.query == "Phir Se Ud Chala Mohit Chauhan"
    assert out.result["playing"] == "Phir Se Ud Chala"
    tb.said_text = "kal fort pe kaunsa gaana chala tha"
    assert (await tb.run(call("song_memory", song="fort"))).phone is None    # only asked which: just said


async def test_mail_in_their_words_is_an_email_even_when_evon_picks_whatsapp():
    tb = ToolBox(StubNavigator())    # "jo best hai wo mujhe mail kar do" went to WhatsApp once in two (2026-11-10)
    tb.said_text = "jo best hai wo mujhe mail kar do"
    out = await tb.run(call("send_whatsapp", to="me", text="Best hotel near Banke Bihari"))
    assert out.phone.action == "email"
    tb.said_text = "whatsapp kar do"
    assert (await tb.run(call("send_whatsapp", to="me", text="hi"))).phone.action != "email"


async def test_a_song_name_they_never_said_is_ignored_and_the_place_they_said_picks_it(tmp_path):
    from datetime import datetime
    from sam.taste import Taste
    taste = Taste(tmp_path)    # Evon asked for song="Roobaroo" on "woh gaana chalao jo kal fort pe chala tha" (2026-11-10)
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), place="Lodhi Garden")
    taste.record("u", "Phir Se Ud Chala", "Mohit Chauhan", "t1", datetime(2026, 11, 9, 15, 30), place="Red Fort")
    tb = ToolBox(StubNavigator(), taste=taste, user=lambda: "u", now=lambda: datetime(2026, 11, 10, 9, 0))
    tb.said_text = "ab woh gaana chalao jo kal fort pe chala tha"
    out = await tb.run(call("song_memory", song="Roobaroo", when="yesterday"))
    assert out.result["playing"] == "Phir Se Ud Chala"


async def test_an_email_naming_a_found_place_carries_its_maps_link():
    nav = StubNavigator()
    tb = ToolBox(nav)
    tb.said_text = "jo best hai wo mujhe mail kar do"
    out = await tb.run(call("send_email", to="me", subject="Best pump", text="HP Pump 4.2, on your way"))
    assert "maps" in out.phone.text.casefold() and PUMP.id in out.phone.text


async def test_filler_words_evon_passes_as_the_song_still_find_the_one_from_that_place(tmp_path):
    from datetime import datetime
    from sam.taste import Taste
    taste = Taste(tmp_path)    # song="gaana", song="kal fort pe" (2026-11-10 eval)
    taste.record("u", "Kesariya", "Arijit Singh", "t1", datetime(2026, 11, 9, 16, 10), town="New Delhi")
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), place="Lodhi Garden", town="New Delhi")
    taste.record("u", "Phir Se Ud Chala", "Mohit Chauhan", "t1", datetime(2026, 11, 9, 15, 30), place="Red Fort")
    tb = ToolBox(StubNavigator(), taste=taste, user=lambda: "u", now=lambda: datetime(2026, 11, 10, 9, 0))
    tb.said_text = "yaar kal jo hum Lodhi Garden gaye the na, wahan ek gaana chal raha tha, kaunsa tha woh?"
    out = await tb.run(call("song_memory", song="gaana", place="Lodhi Garden"))
    assert [s["title"] for s in out.result["songs"]] == ["Roobaroo"]
    tb.said_text = "ab woh gaana chalao jo kal fort pe chala tha jab hum ghoomne gaye the"
    assert (await tb.run(call("song_memory", song="kal fort pe"))).result["playing"] == "Phir Se Ud Chala"
    tb.said_text = "take me to the place where we played roobaroo yesterday"
    assert (await tb.run(call("song_memory", song="Roobaroo", when="yesterday"))).result["songs"][0]["title"] == "Roobaroo"


async def test_suit_up_only_when_they_said_it():
    tb, _ = box(StubNavigator())    # "haan wahi! wahan wapas le chalo" got a mission briefing, not the way back (2026-11-10)
    tb.said_text = "haan wahi! wahan wapas le chalo"
    out = await tb.run(call("suit_up"))
    assert out.result["error"] == "not_asked" and "start_navigation" in out.result["note"] and out.mode is None
    tb.said_text = "suit up sam"
    assert (await tb.run(call("suit_up"))).mode is not None
