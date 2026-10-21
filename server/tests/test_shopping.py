from sam.adapters.base import ToolCall
from sam.navigator import Navigator
from sam.shopping import ShoppingLists, same_thing
from sam.tools import ToolBox


def box(tmp_path, user="u1"):
    return ToolBox(Navigator(None, None), user=lambda: user, shopping=ShoppingLists(tmp_path))


def test_the_list_keeps_one_of_each_thing_with_the_newest_amount(tmp_path):
    lists = ShoppingLists(tmp_path)
    assert lists.add("u1", ["doodh", "bread", "6 ande"]) == ["doodh", "bread", "6 ande"]
    assert lists.add("u1", ["2 litre doodh", "Maggi"]) == ["bread", "6 ande", "2 litre doodh", "Maggi"]
    assert lists.remove("u1", ["ande"]) == ["bread", "2 litre doodh", "Maggi"]
    assert lists.get("u2") == []                          # each account its own
    assert lists.clear("u1") == [] and ShoppingLists(tmp_path).get("u1") == []
    assert same_thing("12 ande") == same_thing("ande") == "ande"


async def test_order_from_blinkit_while_driving_builds_the_list_and_never_orders(tmp_path):
    tools = box(tmp_path)
    first = await tools.run(ToolCall("a", "shopping_list", {"action": "add", "items": ["doodh", "bread", "6 ande"]}))
    assert first.phone.action == "shopping" and first.phone.items == ["doodh", "bread", "6 ande"]
    assert first.result["ordered"] is False and "Blinkit" in first.say and first.say.endswith("और कुछ?")
    more = await tools.run(ToolCall("b", "shopping_list", {"action": "add", "items": ["Maggi"]}))
    assert more.say == "Maggi भी डाल दिया, अब 4 चीज़ें हैं। और कुछ?" and len(more.phone.items) == 4
    shown = await tools.run(ToolCall("c", "shopping_list", {"action": "show"}))
    assert shown.say == "List में हैं: doodh, bread, 6 ande, Maggi।" and shown.phone is None
    cleared = await tools.run(ToolCall("d", "shopping_list", {"action": "clear"}))
    assert cleared.phone.items == [] and cleared.say_en == "Cleared the list."
    bad = await tools.run(ToolCall("e", "shopping_list", {"action": "add", "items": []}))
    assert bad.result == {"error": "invalid_arguments"}


def test_bought_items_are_cleared_from_the_phone(tmp_path):
    from fastapi.testclient import TestClient
    from sam.adapters.fake import FakeLlm, FakeStt, FakeTts
    from sam.app import Deps, create_app
    from sam.store import MemoryTripStore
    lists = ShoppingLists(tmp_path)
    lists.add("u1", ["doodh"])
    deps = Deps(stt=FakeStt(""), llm=FakeLlm([]), tts=FakeTts(), store=MemoryTripStore(), routes=None, places=None,
                access_token="t" * 16, shopping=lists)
    with TestClient(create_app(deps)) as c:
        assert c.delete("/shopping", params={"user_id": "u1"}).status_code == 401
        assert c.delete("/shopping", params={"user_id": "u1"},
                        headers={"authorization": "Bearer " + "t" * 16}).status_code == 204
    assert lists.get("u1") == []
