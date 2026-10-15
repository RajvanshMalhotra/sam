"""Selective recall at search time: a memory that bears on a search is folded into its words by one short call."""
from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm
from sam.memory import Fact, NoMemory


class Facts(NoMemory):
    def __init__(self, facts):
        self.facts, self.asked = facts, []

    async def about(self, user_id, topics):
        self.asked.append(topics)
        return [f for f in self.facts if topics & f.topics]
from sam.navigator import Navigator
from sam.tools import ToolBox
from test_navigator import StubPlaces, StubRoutes


def box(reply: str | None):
    llm = FakeLlm([[LlmEvent(text=reply)]] if reply is not None else [])
    places = StubPlaces()
    nav = Navigator(StubRoutes(), places)
    nav.update_position((0.2, 0.0), 70.0)
    memory = Facts([Fact("User travels with their dog Bruno.", ["stay"]), Fact("User likes good sunsets.", ["sights"])])
    tools = ToolBox(nav, llm=llm, memory=memory)
    tools.said_text = "raat ko rukne ke liye hotel dekho"
    return tools, llm, places


async def test_a_memory_that_bears_on_the_search_changes_its_words():
    tools, llm, places = box("pet-friendly hotel")
    out = await tools.run(ToolCall("c1", "find_places", {"what": "hotel", "where": "route"}))
    assert places.near_calls[-1] == "pet-friendly hotel"
    assert out.result["searched_for"] == "pet-friendly hotel"
    prompt = llm.received[0][-1]["content"]
    assert "dog Bruno" in prompt and "raat ko rukne" in prompt


async def test_same_keeps_the_search_as_evon_wrote_it():
    tools, _, places = box("SAME")
    out = await tools.run(ToolCall("c1", "find_places", {"what": "hotel", "where": "route"}))
    assert "searched_for" not in out.result


async def test_a_washroom_or_pump_search_is_never_tailored():
    # "vegetarian washroom", "thrilling hospital at night" (2026-10-15): nothing a taste could change
    tools, llm, _ = box(None)
    for category in ("washroom", "fuel", "atm", "hospital", "mechanic"):
        out = await tools.run(ToolCall("c1", "find_places", {"what": category, "where": "route"}))
        assert "searched_for" not in out.result
    assert llm.received == []


async def test_no_memories_means_no_extra_call():
    tools, llm, _ = box(None)
    tools._memory = Facts([])
    await tools.run(ToolCall("c1", "find_places_to_visit", {"kind": "lake"}))
    assert llm.received == []


async def test_a_failed_tailoring_keeps_the_search():
    tools, _, _ = box(None)          # the fake has no reply left: the call fails
    out = await tools.run(ToolCall("c1", "find_places", {"what": "hotel", "where": "route"}))
    assert "searched_for" not in out.result and "places" in out.result


async def test_a_search_only_considers_memories_on_its_topic():
    tools, llm, _ = box("pet-friendly hotel")
    await tools.run(ToolCall("c1", "find_places", {"what": "hotel", "where": "route"}))
    prompt = llm.received[0][-1]["content"]
    assert "dog Bruno" in prompt and "sunsets" not in prompt       # "sunset point aloo paratha" (2026-10-15)
    tools, llm, _ = box(None)
    out = await tools.run(ToolCall("c1", "find_food", {"query": "dosa"}))   # no food memory: no extra call
    assert llm.received == []



async def test_something_they_named_is_narrowed_by_needs_and_by_favourites_that_sell_it():
    # "starbucks dhundo" searched Third Wave Coffee, "koi lake dikhao" searched "lake national park wildlife"
    tools, _, _ = box(None)
    tools._memory = Facts([Fact("Loves Third Wave Coffee.", ["food"]), Fact("Is vegetarian.", ["diet"]),
                           Fact("Loves Domino's.", ["food"]), Fact("Loves wildlife parks.", ["sights"])])
    fits = {"Loves Third Wave Coffee.": "no", "Loves Domino's.": "yes", "Loves wildlife parks.": "no"}

    class Llm(FakeLlm):
        def __init__(self):
            super().__init__([])

        async def stream(self, messages, tools, tool_choice=None):
            self.received.append(messages)
            text = messages[-1]["content"]
            if text.startswith("Someone is searching"):
                yield LlmEvent(text=next(v for k, v in fits.items() if k in text))
            else:
                yield LlmEvent(text="SAME")

    tools._llm = llm = Llm()
    tools.said_text = "pizza khana hai"
    await tools.run(ToolCall("c1", "find_food", {"query": "pizza"}))
    rewrite = llm.received[-1][-1]["content"]
    assert "Domino's" in rewrite and "vegetarian" in rewrite and "Third Wave" not in rewrite
    tools.said_text = "koi lake dikhao"
    llm.received.clear()
    await tools.run(ToolCall("c1", "find_places_to_visit", {"kind": "lake"}))
    assert llm.received == []                                       # a kind of place they named stays as said
    tools.said_text = "kuch meetha khana hai"
    llm.received.clear()
    await tools.run(ToolCall("c1", "find_food", {"query": "dessert"}))  # Evon's word, not theirs: no check
    assert len(llm.received) == 1 and "Third Wave" in llm.received[0][-1]["content"]


async def test_a_kind_of_place_they_asked_for_is_never_turned_into_another():
    # "paas mein koi mandir dikhao" with "loves old forts" searched "temple near forts" (2026-10-15)
    from sam import memory
    memory._search_topics.clear()
    tools, llm, places = box(None)
    tools._llm = FakeLlm([[LlmEvent(text="other")]])
    tools._memory = Facts([Fact("User loves old forts and history.", ["sights"])])
    out = await tools.run(ToolCall("c1", "find_places", {"what": "temple", "where": "here"}))
    assert "searched_for" not in out.result and places.near_calls[-1] == "temple"
    assert len(tools._llm.received) == 1                      # only asked what kind of search it is


async def test_a_search_for_food_in_free_words_is_shaped_by_a_diet():
    from sam import memory
    memory._search_topics.clear()
    tools, _, places = box(None)
    tools._llm = FakeLlm([[LlmEvent(text="food")], [LlmEvent(text="veg dhaba")]])
    tools._memory = Facts([Fact("User is vegetarian.", ["diet"])])
    out = await tools.run(ToolCall("c1", "find_places", {"what": "dhaba", "where": "route"}))
    assert out.result["searched_for"] == "veg dhaba" and places.near_calls[-1] == "veg dhaba"
