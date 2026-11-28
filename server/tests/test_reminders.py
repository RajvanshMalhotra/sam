import pytest

from sam.adapters.base import ToolCall
from sam.tools import TOOLS, ToolBox
from test_navigator import AHEAD, StubPlaces, StubRoutes, started

from sam.google_places import Place
from sam.navigator import Navigator


async def test_reminder_fires_once_when_the_stop_is_close():
    nav, _ = await started()
    await nav.find_ahead("fuel")
    box = ToolBox(nav)
    out = await box.run(ToolCall("c1", "remind_before_stop", {"place_id": "ahead", "minutes_before": 10}))
    assert out.result == {"will_remind": "Far Pump", "minutes_before": 10}
    assert box.due_reminders() == []                      # 27 minutes away
    nav.update_position((0.4, 0.0), 70.0)
    assert box.due_reminders() == [("Far Pump", 9)]
    assert box.due_reminders() == []                      # only once


async def test_a_reminder_for_a_place_already_passed_is_dropped():
    nav, _ = await started()
    await nav.find_ahead("fuel")
    box = ToolBox(nav)
    await box.run(ToolCall("c1", "remind_before_stop", {"place_id": "ahead"}))
    nav.update_position((0.6, 0.0), 70.0)
    assert box.due_reminders() == []
    assert box._reminders == {}


async def test_reminder_for_an_unknown_place_is_an_error():
    nav, _ = await started()
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place_id": "nope"}))
    assert out.result == {"error": "unknown_place_id"}


async def test_navigation_can_suggest_stops_along_the_route_in_one_step():
    nav = Navigator(StubRoutes(), StubPlaces())
    nav.update_position((0.2, 0.0), 70.0)
    box = ToolBox(nav, spawn=lambda coro: coro.close())
    box.said_text = "Testpur ja raha hoon, raaste mein coffee aur khaana"
    out = await box.run(ToolCall("c1", "start_navigation", {"destination": "Testpur", "stop_for": ["coffee", "food"]}))
    assert out.navigate is not None and out.result["destination"] == "Testpur"
    assert [(s["for"], s["name"]) for s in out.result["suggested_stops"]] == [("coffee", "Near Pump"), ("food", "Near Pump")]
    assert out.result["suggested_stops"][0]["place_id"] == "near"
    spec = next(t for t in TOOLS if t["function"]["name"] == "start_navigation")
    assert "stop_for" in spec["function"]["parameters"]["properties"]


async def test_a_reminder_can_name_the_place_and_the_destination_in_one_call():
    # "I am going to Delhi, Mannat dhaba se 10 minute pehle remind karna": Evon never chained a search
    # into remind_before_stop by place_id, and promised the reminder anyway
    places = StubPlaces(places=[AHEAD])                  # what Places finds for the name "Far Pump"
    nav = Navigator(StubRoutes(), places)
    nav.update_position((0.2, 0.0), 70.0)
    box = ToolBox(nav, spawn=lambda coro: coro.close())
    out = await box.run(ToolCall("c1", "remind_before_stop",
                                 {"place": "Far Pump", "minutes_before": 10, "destination": "Testpur"}))
    assert out.navigate is not None and out.result["route"]["destination"] == "Testpur"
    assert out.result["will_remind"] == "Far Pump" and out.result["minutes_before"] == 10
    assert "Far Pump" in places.along_calls                # searched along the route, by its name
    nav.update_position((0.4, 0.0), 70.0)
    assert box.due_reminders() == [("Far Pump", 9)]


async def test_a_named_place_is_searched_along_the_whole_route_not_just_the_next_50_km():
    far = Place("far", "Mannat Dhaba", (0.9, 0.0), 4.4, True)           # ~78 km on

    class Recording(StubPlaces):
        async def search_along(self, query, route_points, limit=10):
            self.searched_to = route_points[-1]
            return await super().search_along(query, route_points, limit)

    nav, places = await started(Recording(places=[far]))
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place": "Mannat Dhaba"}))  # 50 km corridor
    assert out.result["will_remind"] == "Mannat Dhaba"
    assert places.searched_to == (1.0, 0.0)                             # to the destination


async def test_a_reminder_by_name_needs_a_route():
    nav = Navigator(StubRoutes(), StubPlaces())
    nav.update_position((0.2, 0.0), 70.0)
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place": "Far Pump"}))
    assert out.result == {"error": "no_active_route"}


async def test_a_named_place_not_on_the_route_is_an_error_not_a_promise():
    nav, _ = await started(StubPlaces(places=[]))
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place": "Big Chill"}))
    assert out.result == {"error": "place_not_found_on_route"}


def test_sam_is_told_never_to_promise_a_reminder_that_was_not_set():
    from sam.persona import system_prompt
    assert "will_remind" in system_prompt()


@pytest.mark.parametrize("text", [
    "i am going to delhi toh jab manna dhaba aa raha hoon toh usase dus minute pahle mujhe ek bar remind karva dena",
    "Mannat aane se 5 minute pehle bata dena", "Murthal se pahle batana", "dhaba aane se pehle yaad dila dena",
    # a word in between was missed, and Evon said "2 minute पहले बताऊँगा" without setting anything (2026-10-14)
    "cool sam achchha mein delhi ja raha hoon toh jab mannat dhaba aaye toh use just dus minute pahle mujhe bata dena ki wo aane vaala hai",
    "toll se pehle humein bol dena",
])
def test_reminder_requests_are_recognised(text):
    from sam.tools import asks_for_reminder
    assert asks_for_reminder(text)


@pytest.mark.parametrize("text", ["Delhi chalo", "pehle chai peete hain", "kya yaad hai mere baare mein?",
                                  "pehle mujhe batao kitna door hai", "pehle batao kya hai wahan"])
def test_other_requests_are_not_reminders(text):
    from sam.tools import asks_for_reminder
    assert not asks_for_reminder(text)


async def test_a_destination_borrowed_from_the_worked_examples_is_ignored():
    nav, _ = await started(StubPlaces(places=[AHEAD]))
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place": "Far Pump", "destination": "Exampletown"}))
    assert out.navigate is None and out.result["will_remind"] == "Far Pump"


@pytest.mark.parametrize("text, minutes", [
    ("usase dus minute pahle mujhe remind karva dena", 10),   # Evon read "dus" as 2, five times out of five
    ("Mannat aane se 15 minute pehle bata dena", 15),
    ("paanch dus minute pahle bata dena", 10),                 # "5-10 minutes": the earlier one is safer
    ("aadha ghanta pehle bata dena", 30),
    ("Mannat aane se pehle bata dena", None),
])
def test_minutes_are_read_from_the_users_own_words(text, minutes):
    from sam.tools import spoken_minutes
    assert spoken_minutes(text) == minutes


async def test_the_minutes_the_user_said_beat_the_models_number():
    nav, _ = await started(StubPlaces(places=[AHEAD]))
    box = ToolBox(nav)
    box.said_minutes = 10
    out = await box.run(ToolCall("c1", "remind_before_stop", {"place": "Far Pump", "minutes_before": 2}))
    assert out.result["minutes_before"] == 10


async def test_a_borrowed_place_id_falls_back_to_the_place_name():
    nav, _ = await started(StubPlaces(places=[AHEAD]))
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place": "Far Pump", "place_id": "example-1"}))
    assert out.result["will_remind"] == "Far Pump"


async def test_a_plain_route_is_confirmed_from_the_route_itself():
    # a keyword rule that dropped stops nobody asked for also dropped asked-for ones ("dhabe" isn't "dhaba"), so
    # stop_for is Evon's call again; a route with no stops is confirmed in the route's own words
    nav = Navigator(StubRoutes(), StubPlaces())
    nav.update_position((0.2, 0.0), 70.0)
    box = ToolBox(nav, spawn=lambda coro: coro.close())
    out = await box.run(ToolCall("c1", "start_navigation", {"destination": "Testpur"}))
    assert out.say.startswith("Testpur का रास्ता मैप पर")


CAFE = Place("cafe", "Cafe Aroma By Aman", (0.4, 0.0), 5.0, True)
STARBUCKS = Place("sb1", "Starbucks", (0.5, 0.0), 4.3, True)
STARBUCKS_2 = Place("sb2", "Starbucks Coffee", (0.8, 0.0), 4.1, True)


async def test_the_place_they_named_beats_an_id_borrowed_from_another_place():
    # "jab bhi Starbucks aaye, dus minute pahle bata dena" right after a coffee search: Evon passed Cafe Aroma's
    # place_id with place "starbucks", and Sam promised (and fired) a reminder for Cafe Aroma (2026-10-14)
    nav, _ = await started(StubPlaces(places=[CAFE, STARBUCKS]))
    await nav.find_ahead("coffee")
    box = ToolBox(nav)
    out = await box.run(ToolCall("c1", "remind_before_stop", {"place": "starbucks", "place_id": "cafe"}))
    assert out.result["will_remind"] == "Starbucks"
    assert list(box._reminders) == ["sb1"]


async def test_a_search_that_only_finds_other_places_is_not_the_named_place():
    nav, _ = await started(StubPlaces(places=[CAFE]))
    out = await ToolBox(nav).run(ToolCall("c1", "remind_before_stop", {"place": "Starbucks"}))
    assert out.result == {"error": "place_not_found_on_route"}


async def test_a_reminder_can_be_for_every_one_on_the_way():
    # "jab jab bhi koi naya Starbucks aaye, dus minute pahle bata dena"
    nav, _ = await started(StubPlaces(places=[STARBUCKS_2, CAFE, STARBUCKS]))
    box = ToolBox(nav)
    out = await box.run(ToolCall("c1", "remind_before_stop", {"place": "starbucks", "every": True, "minutes_before": 10}))
    assert out.result["will_remind"] == ["Starbucks", "Starbucks Coffee"]
    assert set(box._reminders) == {"sb1", "sb2"} and "हर" in out.say


async def test_any_place_of_a_kind_can_be_watched_for():
    # "aage mandir aaye toh batana": a temple's name rarely says "mandir", so a name check refused every one
    temple = Place("t1", "Shri Krishna Temple", (0.5, 0.0), 4.6, True)
    nav, _ = await started(StubPlaces(places=[temple]))
    box = ToolBox(nav)
    out = await box.run(ToolCall("c1", "remind_before_stop", {"place": "mandir"}))
    assert out.result == {"error": "place_not_found_on_route"}            # read as a name: not this temple
    out = await box.run(ToolCall("c1", "remind_before_stop", {"place": "temple", "any_of_kind": True}))
    assert out.result["will_remind"] == "Shri Krishna Temple"


@pytest.mark.parametrize("text,note", [
    ("Note kar lo ki kal subah 6 baje Prem Mandir jaana hai", True), ("ye likh lo", True),
    ("नोट कर लो प्रसाद लेना है", True), ("note bana do", True), ("take a note: buy milk", True),
    ("ye note karna wala gaana chalao", False), ("500 ka note hai", False), ("mujhe notebook chahiye", False),
])
def test_asking_for_a_note_is_never_left_to_chance(text, note):
    # "note kar lo …" was repeated back and never saved, 1 run in 2 (2026-11-10)
    from sam.tools import asks_for_note
    assert asks_for_note(text) is note
