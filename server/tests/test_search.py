"""One search, read against the journey; what Sam knows rides along with the results instead of changing the search."""
from datetime import datetime

from sam.adapters.base import LlmEvent, ToolCall
from sam.adapters.fake import FakeLlm
from sam.google_places import Place
from sam.memory import Fact, NoMemory
from sam.navigator import Navigator
from sam.tools import ToolBox
from test_navigator import StubPlaces, StubRoutes, started


class Facts(NoMemory):
    def __init__(self, facts):
        self.facts, self.asked = facts, []

    async def about(self, user_id, topics):
        self.asked.append(topics)
        return [f for f in self.facts if topics & f.topics]


def parked_box(llm_replies=(), facts=()):
    from sam import memory
    memory._search_topics.clear()
    places = StubPlaces()
    nav = Navigator(StubRoutes(), places)
    nav.update_position((0.2, 0.0), 0.0)
    tools = ToolBox(nav, llm=FakeLlm([[LlmEvent(text=r)] for r in llm_replies]), memory=Facts(list(facts)))
    return tools, places


async def test_a_memory_comes_with_the_results_and_never_changes_the_search():
    # "mandir dikhao" with "loves old forts" searched "temple near forts" (2026-10-15): now the search is what they
    # asked, and the fact rides along for Evon to choose with ("ye mandir kile ke paas hai")
    tools, places = parked_box(["sights"], [Fact("User loves old forts and history.", ["sights"]),
                                            Fact("User is vegetarian.", ["diet"])])
    out = await tools.run(ToolCall("c1", "search", {"what": "temple"}))
    assert places.near_calls == ["temple"]
    assert "What you know about them: User loves old forts and history. Suggest" in out.result["choose"]
    assert "vegetarian" not in out.result["choose"]                          # on its topic only
    assert list(out.result)[-1] == "places"                                  # said before the list, not after


async def test_food_brings_diet_and_tastes_a_washroom_brings_nothing():
    tools, _ = parked_box(["food"], [Fact("User is vegetarian.", ["diet"]), Fact("User likes lakes.", ["sights"])])
    out = await tools.run(ToolCall("c1", "search", {"what": "dhaba"}))
    assert "User is vegetarian." in out.result["choose"] and "lakes" not in out.result["choose"]
    out = await tools.run(ToolCall("c1", "search", {"what": "washroom"}))   # a road need: no question, no memories
    assert "What you know" not in out.result["choose"] and len(tools._llm.received) == 1


async def test_what_kind_of_search_it_is_is_asked_once_and_remembered():
    tools, _ = parked_box(["food"])
    await tools.run(ToolCall("c1", "search", {"what": "chole bhature"}))
    await tools.run(ToolCall("c1", "search", {"what": "Chole Bhature "}))
    assert len(tools._llm.received) == 1


async def test_a_reminder_for_a_kind_keeps_looking_ahead_as_the_car_goes():
    # "mandir aaye toh batana" with none on the route yet: Sam says so and keeps watching
    temple = Place("t1", "Shri Krishna Temple", (0.6, 0.0), 4.6, True)
    nav, places = await started(StubPlaces(places=[]))
    tools = ToolBox(nav)
    out = await tools.run(ToolCall("c1", "remind_before_stop", {"place": "temple", "any_of_kind": True}))
    assert out.result["watching_for"] == "temple" and "देखती रहूँगी" in out.say and tools.watching
    places.places = [temple]
    await tools.check_watches()
    assert tools._reminders == {}                                  # not 20 km on yet: no new search
    nav.update_position((0.4, 0.0), 70.0)                          # ~22 km on
    await tools.check_watches()
    assert tools._reminders == {"t1": 5} and not tools.watching    # the next one is found; one was asked for
    nav.update_position((0.55, 0.0), 70.0)
    assert [n for n, _ in tools.due_reminders()] == ["Shri Krishna Temple"]


async def test_watching_for_each_one_never_repeats_a_place():
    pump = Place("p9", "Starbucks NH44", (0.6, 0.0), 4.1, True)
    nav, places = await started(StubPlaces(places=[pump]))
    tools = ToolBox(nav)
    await tools.run(ToolCall("c1", "remind_before_stop", {"place": "Starbucks", "every": True}))
    assert tools._reminders == {"p9": 5} and tools.watching
    nav.update_position((0.56, 0.0), 70.0)
    assert [n for n, _ in tools.due_reminders()] == ["Starbucks NH44"]
    nav.update_position((0.45, 0.0), 70.0)
    await tools.check_watches()
    assert tools._reminders == {}                                  # already told about it


async def test_phone_actions_go_to_the_phones_own_apps():
    now = datetime(2026, 10, 16, 20, 0)
    tools = ToolBox(Navigator(StubRoutes(), StubPlaces()), now=lambda: now)
    out = await tools.run(ToolCall("c1", "phone", {"action": "alarm", "time": "06:30", "text": "Mummy ko call"}))
    assert (out.phone.hour, out.phone.minute, out.phone.text) == (6, 30, "Mummy ko call")
    out = await tools.run(ToolCall("c1", "phone", {"action": "calendar", "time": "18:00", "text": "Dinner"}))
    assert out.phone.start == "2026-10-17T18:00" and out.phone.minutes == 60     # 6 pm has passed: tomorrow
    out = await tools.run(ToolCall("c1", "phone", {"action": "timer", "minutes": 10}))
    assert out.phone.seconds == 600
    out = await tools.run(ToolCall("c1", "phone", {"action": "note", "text": "Brahma Sarovar ka prasad lena"}))
    assert out.phone.text == "Brahma Sarovar ka prasad lena" and out.result["sent_to_phone"]["action"] == "note"
    for bad in ({"action": "alarm", "time": "sometime"}, {"action": "timer"}, {"action": "note"}, {"action": "fly"}):
        out = await tools.run(ToolCall("c1", "phone", bad))
        assert out.result["error"] == "invalid_arguments" and out.phone is None


async def test_calls_and_music_go_to_the_phone_and_are_confirmed_at_once():
    box, _ = parked_box()
    call = await box.run(ToolCall("c", "call", {"who": "Mummy"}))
    assert call.phone.action == "call" and call.phone.who == "Mummy" and call.say_en == "Calling Mummy."
    play = await box.run(ToolCall("p", "music", {"action": "play", "what": "Arijit Singh"}))
    assert play.phone.query == "Arijit Singh" and play.say == "Arijit Singh चला रही हूँ।" and play.phone.app is None
    named = await box.run(ToolCall("y", "music", {"action": "play", "what": "Kesariya", "app": "YouTube Music"}))
    assert named.phone.app == "YouTube Music" and named.say_en == "Playing Kesariya on YouTube Music."
    skip = await box.run(ToolCall("n", "music", {"action": "next"}))
    assert skip.phone.action == "next" and skip.say == "अगला गाना।"
    bare = await box.run(ToolCall("b", "music", {"action": "play"}))     # "gaana chalao": carry on playing
    assert bare.phone.action == "resume"


async def test_a_booking_page_goes_to_the_phone_filled_in_and_nothing_is_paid():
    from datetime import datetime
    box, _ = parked_box()
    box._now = lambda: datetime(2026, 10, 17, 19, 0)
    out = await box.run(ToolCall("b", "open_booking", {"hotel": "Nidhivan Sarovar Portico", "town": "Vrindavan",
                                                     "check_in": "2026-10-18", "check_out": "2026-10-19", "adults": 2}))
    url = out.phone.url
    assert out.phone.action == "open_link" and url.startswith("https://www.booking.com/searchresults.html?")
    assert "checkin=2026-10-18" in url and "checkout=2026-10-19" in url and "group_adults=2" in url
    assert "payment आप ही करेंगे" in out.say and "nothing is booked" in out.result["note"]


async def test_a_booking_without_sensible_dates_goes_back_to_evon():
    from datetime import datetime
    box, _ = parked_box()
    box._now = lambda: datetime(2026, 10, 17, 19, 0)
    past = await box.run(ToolCall("b", "open_booking", {"hotel": "X", "town": "Y", "check_in": "2026-10-10",
                                                        "check_out": "2026-10-11", "adults": 2}))
    vague = await box.run(ToolCall("b", "open_booking", {"hotel": "X", "town": "Y", "check_in": "kal",
                                                         "check_out": "parson", "adults": 2}))
    assert past.result["error"] == vague.result["error"] == "invalid_arguments" and past.phone is None


class Titles:
    def __init__(self, titles):
        self.titles, self.queries = titles, []

    async def search(self, query):
        self.queries.append(query)
        return {"results": [{"title": t, "snippet": ""} for t in self.titles]}


async def test_a_misheard_song_is_played_as_the_web_knows_it():
    # Prisma's "brown monday" went to Spotify as heard; it was AP Dhillon's Brown Munde (2026-10-17)
    nav = Navigator(StubRoutes(), StubPlaces())
    web = Titles(["Brown Munde - song and lyrics by AP Dhillon", "Christian Brown Sings 'Wildest Dreams'"])
    box = ToolBox(nav, web, llm=FakeLlm([[LlmEvent(text="Brown Munde AP Dhillon")]]))
    out = await box.run(ToolCall("p", "music", {"action": "play", "what": "brown monday"}))
    assert web.queries == ["brown monday song"] and out.phone.query == "Brown Munde AP Dhillon"


async def test_a_stop_needs_a_route():
    box, _ = parked_box()
    out = await box.run(ToolCall("s", "add_stop", {"place_id": "h"}))
    assert out.result["error"] == "no_active_route" and out.navigate is None


async def test_a_page_title_read_back_is_cut_to_the_song():
    nav = Navigator(StubRoutes(), StubPlaces())
    box = ToolBox(nav, Titles(["Brown Munde - song and lyrics by AP Dhillon | Spotify"]),
                  llm=FakeLlm([[LlmEvent(text="Brown Munde - song and lyrics by AP Dhillon, Gurinder Gill | Spotify")]]))
    out = await box.run(ToolCall("p", "music", {"action": "play", "what": "brown monday"}))
    assert out.phone.query == "Brown Munde"
