from sam.adapters.base import ToolCall
from sam.tools import TOOLS, ToolBox
from test_navigator import StubPlaces, StubRoutes, started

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
    out = await box.run(ToolCall("c1", "start_navigation", {"destination": "Testpur", "stop_for": ["coffee", "food"]}))
    assert out.navigate is not None and out.result["destination"] == "Testpur"
    assert [(s["for"], s["name"]) for s in out.result["suggested_stops"]] == [("coffee", "Near Pump"), ("food", "Near Pump")]
    assert out.result["suggested_stops"][0]["place_id"] == "near"
    spec = next(t for t in TOOLS if t["function"]["name"] == "start_navigation")
    assert "stop_for" in spec["function"]["parameters"]["properties"]
