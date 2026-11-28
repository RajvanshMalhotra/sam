import json
from datetime import datetime

from sam.adapters.fake import FakeLlm
from sam.google_places import Place
from sam.guardian import Guardian, hours_said, is_no, is_yes, meal_time
from sam.modes import Mode
from sam.navigator import Navigator
from sam.pickups import Pickups, PickupWatch
from sam.taste import Taste, part_of_day

from test_session import ROUTE, StubRoutes, make, spoken


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


# ---- Guardian ----------------------------------------------------------------

def test_a_turn_holds_answers_for_a_few_seconds():
    clock = Clock()
    g = Guardian(clock=clock)
    g.update(40, 90)
    clock.t += 2
    g.update(35, 150)          # 60° in two seconds: a turn
    assert g.turning
    clock.t += 7
    g.update(40, 152)
    assert not g.turning


def test_a_highway_bend_and_walking_pace_are_not_turns():
    clock = Clock()
    g = Guardian(clock=clock)
    g.update(90, 10)
    g.update(90, 25)           # a bend
    assert not g.turning
    g.update(4, 200)           # GPS heading at walking pace is noise
    g.update(4, 20)
    assert not g.turning


def test_unasked_lines_wait_for_a_calm_moment():
    clock = Clock()
    g = Guardian(clock=clock)
    g.update(100, 0)
    assert not g.calm()        # above 90 km/h
    g.update(70, 0)
    assert g.calm()
    g.spoke()
    clock.t += 30
    assert not g.calm()        # Sam just spoke
    clock.t += 31
    assert g.calm()


def test_a_break_is_due_after_two_hours_and_again_after_45_minutes():
    clock = Clock()
    g = Guardian(clock=clock, now=lambda: datetime(2026, 11, 5, 14, 0))
    g.update(60, 0)
    clock.t += 119 * 60
    assert not g.break_due()
    clock.t += 2 * 60
    assert g.break_due()
    g.nudged()
    clock.t += 30 * 60
    assert not g.break_due()
    clock.t += 16 * 60
    assert g.break_due()


def test_at_night_a_break_is_due_sooner_and_a_real_stop_resets_the_clock():
    clock = Clock()
    g = Guardian(clock=clock, now=lambda: datetime(2026, 11, 5, 23, 30))
    g.update(60, 0)
    clock.t += 91 * 60
    assert g.break_due()
    g.update(0, 0)
    clock.t += 11 * 60
    g.update(0, 0)             # ten minutes stopped: a break
    g.update(60, 0)
    assert not g.break_due() and g.driving_minutes == 0


def test_meal_times_and_replies():
    assert meal_time(datetime(2026, 11, 5, 13, 0)) == ("lunch", "food")
    assert meal_time(datetime(2026, 11, 5, 17, 0)) == ("chai", "coffee")
    assert meal_time(datetime(2026, 11, 5, 11, 0)) is None
    assert all(is_yes(t) for t in ("haan", "हाँ कर दो", "ok add karo", "yes please", "chalo"))
    assert not any(is_yes(t) for t in ("nahi", "haan nahi rehne do", "mysuru kitna door hai"))
    assert is_no("nahi abhi nahi") and is_no("rehne do")
    assert hours_said(120) == "दो घंटे" and hours_said(150) == "ढाई घंटे" and hours_said(90) == "डेढ़ घंटे"
    assert hours_said(150, english=True) == "2.5 hours"


# ---- Taste -------------------------------------------------------------------

def test_taste_needs_a_couple_of_drives_and_knows_the_time_of_day(tmp_path):
    taste = Taste(tmp_path)
    evening, morning = datetime(2026, 11, 5, 19, 0), datetime(2026, 11, 5, 6, 30)
    taste.record("u", "Tum Hi Ho", "Arijit Singh", "trip1", evening)
    taste.record("u", "Kesariya", "Arijit Singh", "trip1", evening)
    assert taste.usual("u", evening) == []                 # one drive is a mood
    taste.record("u", "Channa Mereya", "Arijit Singh", "trip2", evening)
    taste.record("u", "Brown Munde", "AP Dhillon", "trip2", evening)
    assert taste.usual("u", evening) == ["Arijit Singh", "AP Dhillon"]
    taste.record("u", "Hanuman Chalisa", "Hariharan", "trip3", morning)
    assert taste.usual("u", morning)[0] == "Arijit Singh"  # no morning habit yet: across the day
    assert "Arijit Singh" in taste.note("u", evening)
    assert part_of_day(morning) == "early morning"


def test_songs_with_a_friend_are_kept_with_them(tmp_path):
    taste = Taste(tmp_path)
    now = datetime(2026, 11, 5, 19, 0)
    taste.record("u", "Brown Munde", "AP Dhillon", "t1", now, with_=("Priya",))
    taste.record("u", "Excuses", "AP Dhillon", "t1", now, with_=("Priya",))
    taste.record("u", "Excuses", "AP Dhillon", "t1", now)  # the same song again (paused, resumed) is one play
    taste.record("u", "Tum Hi Ho", "Arijit Singh", "t1", now)
    assert taste.together("u", "priya") == ["AP Dhillon"]
    assert len(taste.plays("u")) == 3


def test_a_song_is_kept_with_where_and_when_it_played(tmp_path):
    taste = Taste(tmp_path)
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), at=(30.4567891, 78.0712345),
                 town="Mussoorie", place="Kempty Falls", stopped=True)
    p = taste.plays("u")[-1]
    assert p["on"] == "2026-11-09T17:40" and p["at"] == [30.4568, 78.0712]
    assert p["town"] == "Mussoorie" and p["place"] == "Kempty Falls" and p["stopped"] is True


def test_the_songs_from_a_place_or_a_day_come_back_newest_first(tmp_path):
    taste = Taste(tmp_path)
    taste.record("u", "Kesariya", "Arijit Singh", "t0", datetime(2026, 11, 8, 20, 0), at=(28.6, 77.2), town="Delhi")
    taste.record("u", "Roobaroo", "A.R. Rahman", "t1", datetime(2026, 11, 9, 17, 40), at=(30.45, 78.07),
                 town="Mussoorie", place="Kempty Falls", stopped=True)
    taste.record("u", "Ilahi", "Arijit Singh", "t1", datetime(2026, 11, 9, 18, 5), at=(30.46, 78.08), town="Mussoorie")
    now = datetime(2026, 11, 10, 9, 0)
    yesterday = taste.recall("u", now, day="yesterday")
    assert [p["title"] for p in yesterday] == ["Ilahi", "Roobaroo"]
    assert yesterday[1]["when"] == "yesterday evening" and yesterday[1]["place"] == "Kempty Falls"
    assert [p["title"] for p in taste.recall("u", now, place="kempty")] == ["Roobaroo"]
    assert [p["title"] for p in taste.recall("u", now, place="mussoorie")] == ["Ilahi", "Roobaroo"]
    where = taste.recall("u", now, song="roobaroo")
    assert where[0]["at"] == [30.45, 78.07] and where[0]["town"] == "Mussoorie"
    assert taste.recall("u", now, song="roobaroo", day="today") == []
    assert taste.recall("u", now, day="2026-11-08")[0]["title"] == "Kesariya"


def test_plays_kept_before_places_were_still_recall_by_song(tmp_path):
    taste = Taste(tmp_path)
    taste.record("u", "Kesariya", "Arijit Singh", "t0", datetime(2026, 11, 8, 20, 0))
    found = taste.recall("u", datetime(2026, 11, 10, 9, 0), song="kesariya")
    assert found[0]["title"] == "Kesariya" and found[0]["at"] is None and found[0]["when"] == "Sun 8 Nov, evening"


async def test_a_song_is_kept_with_where_the_car_was(tmp_path):
    taste = Taste(tmp_path)
    session, wire = make(taste=taste, now=lambda: datetime(2026, 11, 9, 17, 40))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 12.9716, "lng": 77.5946, "speed_kmh": 0}')
    await session.handle_text('{"type": "now_playing", "title": "Roobaroo", "artist": "A.R. Rahman"}')
    p = taste.plays("u1")[-1]
    assert p["at"] == [12.9716, 77.5946] and p["stopped"] is True and p["on"] == "2026-11-09T17:40"
    assert "Bengaluru" in p["town"] or "Bangalore" in p["town"]
    await session.close()


# ---- Pickups -----------------------------------------------------------------

def test_a_short_stop_at_a_saved_place_then_driving_off_is_a_pickup(tmp_path):
    clock = Clock()
    pickups = Pickups(tmp_path)
    pickups.save("u", "Priya", (12.9716, 77.5946))
    watch = PickupWatch(clock=clock)
    at, saved = (12.9717, 77.5946), pickups.all("u")
    assert watch.update(at, 0, saved) is None
    clock.t += 90
    assert watch.update(at, 25, saved) == "Priya"
    clock.t += 600
    watch.update(at, 0, saved)
    clock.t += 90
    assert watch.update(at, 25, saved) is None             # once a trip


def test_a_red_light_near_the_place_or_parking_there_is_not_a_pickup(tmp_path):
    clock = Clock()
    saved = {"Priya": (12.9716, 77.5946)}
    watch = PickupWatch(clock=clock)
    watch.update((12.9716, 77.5946), 0, saved)
    clock.t += 10
    assert watch.update((12.9716, 77.5946), 30, saved) is None   # 10 s: a signal
    watch.update((12.9716, 77.5946), 0, saved)
    clock.t += 3600
    assert watch.update((12.9716, 77.5946), 30, saved) is None   # an hour: they parked there


# ---- In a session ------------------------------------------------------------

class PlacesAhead:
    async def search_along(self, query, route_points, limit=10):
        return [Place("dhaba1", "Sher-e-Punjab Dhaba", (0.1, 0.0), 4.4, True)]

    async def search_near(self, query, center, radius_m=10_000, limit=10):
        return [Place("h", query, (1.0, 0.0), None, None)]


async def on_route(session, clock, speed=60):
    session._nav.update_position((0.0, 0.0), speed)
    await session._nav.start("Hubli")
    await session.handle_text(json.dumps({"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": speed}))


def with_route(**kw):
    clock = Clock()
    session, wire = make(clock=clock, **kw)
    session._nav = Navigator(StubRoutes(), PlacesAhead(), clock=clock)
    session._tools._nav = session._nav
    return session, wire, clock


async def test_after_two_hours_sam_offers_a_break_and_haan_adds_it():
    session, wire, clock = with_route(now=lambda: datetime(2026, 11, 5, 11, 0))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await on_route(session, clock)
    clock.t += 121 * 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    line = spoken(wire)[-1]
    assert "दो घंटे" in line and "Sher-e-Punjab Dhaba" in line and line.endswith("?")
    assert any(f.get("type") == "places" for f in wire.frames if isinstance(f, dict))
    assert any(f.get("type") == "listen.open" for f in wire.frames if isinstance(f, dict))
    await session.handle_text('{"type": "debug.text", "text": "haan kar do"}')
    await session.idle()
    assert [s.name for s in session._nav.stops] == ["Sher-e-Punjab Dhaba"]
    assert "add कर दिया" in spoken(wire)[-1]
    assert wire.frames[-2]["type"] == "navigate" or any(
        f.get("type") == "navigate" for f in wire.frames if isinstance(f, dict))
    await session.close()


async def test_nahi_to_an_offer_adds_nothing():
    session, wire, clock = with_route(now=lambda: datetime(2026, 11, 5, 11, 0))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await on_route(session, clock)
    clock.t += 121 * 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    await session.handle_text('{"type": "debug.text", "text": "nahi abhi nahi"}')
    await session.idle()
    assert session._nav.stops == [] and spoken(wire)[-1] == "ठीक है।"
    await session.close()


async def test_trip_mode_offers_lunch_on_the_road_once():
    session, wire, clock = with_route(now=lambda: datetime(2026, 11, 5, 13, 0))
    await session.handle_text('{"type": "trip.start", "user_id": "u1", "mode": "trip"}')
    await on_route(session, clock)
    clock.t += 11 * 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    assert "lunch का time" in spoken(wire)[-1]
    clock.t += 5 * 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    assert sum("lunch" in t for t in spoken(wire)) == 1


async def test_simple_mode_offers_no_meals():
    session, wire, clock = with_route(now=lambda: datetime(2026, 11, 5, 13, 0))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await on_route(session, clock)
    clock.t += 11 * 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 60}')
    await session.idle()
    assert spoken(wire) == []
    await session.close()


async def test_an_offer_waits_while_the_car_is_fast_and_is_dropped_when_stale():
    session, wire, clock = with_route(now=lambda: datetime(2026, 11, 5, 11, 0))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await on_route(session, clock, speed=110)
    clock.t += 121 * 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 110}')
    import asyncio
    await asyncio.sleep(0.05)
    assert spoken(wire) == []                             # held at 110 km/h
    clock.t += 3600                                       # never calm in time: dropped
    await session.idle()
    assert spoken(wire) == []
    await session.close()


async def test_a_pickup_switches_to_trip_mode_and_plays_their_songs(tmp_path):
    clock = Clock()
    taste, pickups = Taste(tmp_path / "t"), Pickups(tmp_path / "p")
    taste.record("u1", "Brown Munde", "AP Dhillon", "old", datetime(2026, 11, 1, 19, 0), with_=("Priya",))
    pickups.save("u1", "Priya", (0.0, 0.0))
    session, wire = make(clock=clock, taste=taste, pickups=pickups)
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 0}')
    clock.t += 60
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 25}')
    await session.idle()
    assert spoken(wire)[-1] == "Priya आ गए?"
    await session.handle_text('{"type": "debug.text", "text": "haan"}')
    await session.idle()
    assert session.mode is Mode.TRIP and session.companions == ["Priya"]
    play = next(f for f in wire.frames if isinstance(f, dict) and f["type"] == "phone.action")
    assert play["action"] == "play" and play["query"] == "AP Dhillon" and play["app"] == "Spotify"
    # songs from now on are kept with Priya
    await session.handle_text('{"type": "now_playing", "title": "Excuses", "artist": "AP Dhillon"}')
    assert taste.plays("u1")[-1]["with"] == ["Priya"]
    await session.close()


async def test_evon_hears_their_usual_music(tmp_path):
    taste = Taste(tmp_path)
    for trip in ("a", "b"):
        taste.record("u1", "Kesariya", "Arijit Singh", trip, datetime(2026, 11, 1, 19, 0))
    llm = FakeLlm([[]])
    session, wire = make(llm=llm, taste=taste, now=lambda: datetime(2026, 11, 5, 19, 30))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "debug.text", "text": "koi gaana chalao"}')
    await session.idle()
    notes = "\n".join(m["content"] for m in llm.received[0] if m["role"] == "system")
    assert "usually play Arijit Singh" in notes
    await session.close()


async def test_a_song_on_arriving_where_they_drove_is_kept_with_that_place(tmp_path):
    taste = Taste(tmp_path)
    session, wire = make(taste=taste, routes=StubRoutes(), now=lambda: datetime(2026, 11, 9, 17, 40))
    await session.handle_text('{"type": "trip.start", "user_id": "u1"}')
    await session.handle_text('{"type": "context", "lat": 0.0, "lng": 0.0, "speed_kmh": 0}')
    await session._nav.start("Hubli")
    end = session._nav.route.destination
    await session.handle_text(json.dumps({"type": "context", "lat": end[0], "lng": end[1], "speed_kmh": 0}))
    await session.handle_text('{"type": "now_playing", "title": "Roobaroo", "artist": "A.R. Rahman"}')
    assert taste.plays("u1")[-1]["place"] == session._nav.route.label
    await session.close()
