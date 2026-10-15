import asyncio
import json
import logging
import re
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

import httpx

from sam.adapters.base import ToolCall
from sam.google_places import CATEGORY_QUERIES, SIGHT_TYPES
from sam.google_routes import RouteNotFound
from sam.modes import Mode, parse_mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, UnknownPlace
from sam.protocol import Navigate, NavPoint
from sam.persona import EXAMPLE_MARKER
from sam.references import REFERENCES, Reference
from sam.swiggy import SwiggyFood, SwiggyUnavailable
from sam.memory import Memory, NoMemory, fits, search_topic, tailor_search
from sam.towns import nearest_town, town_named
from sam.web_search import WebSearch

log = logging.getLogger(__name__)  # quiet unless SAM_LOG_TOOLS: tool arguments are conversation content


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


TOOLS: list[dict] = [
    _fn("start_navigation",
        "Start navigation whenever the user says where they are going ('Delhi ja raha hoon', 'Mysuru chalo'), "
        "even inside a longer request about food, stops or reminders. Opens Google Maps. If they also want "
        "breaks on the way (chai, dhaba, fuel, hotel...), pass stop_for and offer the suggested stops.",
        {"destination": {"type": "string", "description": "e.g. 'Hubli' or 'Lalbagh, Bengaluru'"},
         "place_id": {"type": "string", "description": "To go to a place you just suggested ('wahin chalo', 'pehla "
                                                       "wala'): its place_id, instead of destination"},
         "stop_for": {"type": "array", "items": {"type": "string", "enum": sorted(CATEGORY_QUERIES)},
                      "description": "Kinds of stop they want on the way, e.g. ['coffee', 'food']"}},
        []),
    # One place search with where as its own field. With a road-needs category list, a temple ahead was filed as a
    # hospital or washroom search and nothing could search around the car while a route was set: along-the-route
    # requests were right 53% of the time, around-here ones 73%; with what + where, 85% and 99% (2026-10-16, intent_eval).
    _fn("find_places",
        "Find a specific kind of place, or a place they named, with Maps: where it is, how far, rating, open now. It "
        "searches along the route ahead, around where the car is now, or around another town: set where from what "
        "they mean and the journey.",
        {"what": {"type": "string", "description": "What they are looking for, in a few English words: a kind of "
                                                   "place ('temple', 'washroom', 'petrol pump', 'hotel', 'dhaba', "
                                                   "'EV charger') or the name they said ('Starbucks', 'IndianOil')."},
         "where": {"type": "string", "enum": ["route", "here", "town"],
                   "description": "route: ahead on the route being driven; here: around the car's current spot; "
                                  "town: around another town (give near)."},
         "near": {"type": "string", "description": "The town, when where is town."},
         # Evon often picks this tool over start_navigation for "Delhi ja raha hoon, raaste mein dhabe", but
         # reliably fills this slot (26/30 vs 2/12 measured 2026-10-13), so either choice starts the route
         "destination": {"type": "string",
                         "description": "Where the user says they are going, if they said it in this request "
                                        "('Delhi ja raha hoon' -> 'Delhi'). Sam starts the route there and "
                                        "searches along it."}},
        ["what", "where"]),
    _fn("find_food",
        "Find where to eat or drink something specific around the car, from Swiggy: matching dishes, rating, open "
        "now. For food along the route ahead, use find_places. To go to one, start_navigation with its name and area.",
        {"query": {"type": "string",
                   "description": "One term for what they want, not their sentence: 'salad', 'Subway', 'North "
                                  "Indian', 'coffee', 'dessert'. If they only said they are hungry: 'thali' at "
                                  "lunch or dinner, 'snacks' otherwise."}},
        ["query"]),
    _fn("find_places_to_visit",
        "Suggest places worth going to for an outing (sights, nature, temples, forts, viewpoints, adventure, fun), "
        "around the car or around another town (near): for open-ended 'where should we go' and for ideas. Put in "
        "exclude every place they say they have already been to or don't want.",
        {"kind": {"type": "string", "description": "One or two words: 'sunset point', 'lake', 'nature park', 'temple', "
                                                   "'fort', 'hill station', 'museum', 'adventure park', "
                                                   "'amusement park', 'ruins'"},
         "exclude": {"type": "array", "items": {"type": "string"},
                     "description": "Places they have already visited or turned down"},
         "within_km": {"type": "integer", "description": "How far they will go: default 60; a day trip about 150"},
         "near": {"type": "string", "description": "A town or area, only if they ask about somewhere other than where "
                                                  "the car is ('Delhi ja raha hoon, wahan kya dekhein' -> 'Delhi')"}},
        ["kind"]),
    _fn("add_stop",
        "Add a place from find_places as a stop on the route. Call only after the user said yes.",
        {"place_id": {"type": "string"}}, ["place_id"]),
    _fn("remind_before_stop",
        "Keep watch along the rest of the route and speak up a few minutes before the car reaches a place: one they "
        "named ('Mannat dhaba') or any place of a kind (a temple, a petrol pump, a washroom). For when they want to "
        "be told later as the car gets there, not to find one now. Needs a route.",
        {"place": {"type": "string", "description": "The name they said, or the kind of place in a few English "
                                                    "words ('temple', 'petrol pump')"},
         "any_of_kind": {"type": "boolean", "description": "True when they mean any place of that kind, not one named "
                                                          "place"},
         "place_id": {"type": "string", "description": "Or a place_id found earlier"},
         "every": {"type": "boolean",
                   "description": "True when they want it for each one on the way ('jab bhi koi Starbucks aaye')"},
         "minutes_before": {"type": "integer",
                            "description": "As they said it: 'paanch' 5, 'dus' 10, 'pandrah' 15, 'aadha ghanta' 30. Default 5"},
         "destination": {"type": "string",
                         "description": "Where the user says they are going, if they said it in this request "
                                        "('Delhi ja raha hoon' -> 'Delhi'). Sam starts the route there first."}},
        []),
    # memories don't reach the main call, so a request that points to one must ask for it (7 times in 8, 2026-10-15)
    _fn("what_i_remember", "List what Sam remembers about the user from past trips: when they ask what you remember, "
        "or when their request points to something from before that you need first ('pichli baar wala dhaba', "
        "'mera favourite cafe').", {}, []),
    _fn("forget_memory",
        "Forget one remembered fact (by id from what_i_remember) or everything, when the user asks.",
        {"memory_id": {"type": "string"}, "everything": {"type": "boolean"}}, []),
    _fn("trip_status", "Distance and time remaining to the destination.", {}, []),
    _fn("set_mode", "Switch Sam's mode when the user asks.",
        {"mode": {"type": "string", "enum": [m.value for m in Mode]}}, ["mode"]),
    _fn("quote_line",
        "Say one famous line from the reference list, in character, when the moment clearly fits. "
        "Then still answer normally. Use rarely.",
        {"id": {"type": "string", "description": "A line id from the reference list, e.g. 'picture_baaki'"}},
        ["id"]),
    _fn("web_search",
        "Search the web for anything Maps can't answer: news, cricket scores, weather, facts, opening hours, events, "
        "or what a place is known for. Answer in one or two spoken sentences.",
        {"query": {"type": "string", "description": "A short search query, e.g. 'India vs Australia score today'"}},
        ["query"]),
]



WEB_NOTE = ("Web pages, not maps: nothing here says how far these places are, which way, or whether they are open "
            "now. Name one or two as what people recommend online; never give km, direction or opening.")


@dataclass
class ToolOutcome:
    result: dict[str, Any]
    navigate: Navigate | None = None
    mode: Mode | None = None
    quote: Reference | None = None
    say: str | None = None      # said as is, instead of Evon's wording (a reminder's minutes must be the ones set)


# "pahle bata dena", also with a word or two between ("pahle mujhe bata dena"); "pehle batao" is "first tell me"
_REMINDER = re.compile(r"\b(?:remind\w*|yaad\s+dila\w*|(?:pehle|pahle|pehele)\s+(?:\w+\s+){0,2}"
                       r"(?:(?:bata|bol)\s*(?:dena|dijiye|dijiyega|deena|de\s+na)|batana)\b)", re.IGNORECASE)


def asks_for_reminder(text: str) -> bool:
    """'Mannat aane se 10 minute pehle bata dena', 'remind karva dena', 'yaad dila dena'."""
    return bool(_REMINDER.search(text))


_NUMBER_WORDS = {"ek": 1, "do": 2, "teen": 3, "chaar": 4, "char": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6,
                 "saat": 7, "aath": 8, "nau": 9, "das": 10, "dus": 10, "pandrah": 15, "pandra": 15, "bees": 20,
                 "pachees": 25, "pachchis": 25, "tees": 30}
_MINUTES = re.compile(r"\b(\d{1,3}|" + "|".join(_NUMBER_WORDS) + r")\s*(?:minute|minutes|min|mins|mint)\b"
                      r"|\b(aadha|aadhe|ek)\s+ghant", re.IGNORECASE)


def spoken_minutes(text: str) -> int | None:
    """Minutes as the user said them; Evon read "dus minute" as 2. "paanch dus minute" (5-10) gives 10."""
    m = _MINUTES.search(text)
    if not m:
        return None
    if m.group(2):
        return 30 if m.group(2).lower().startswith("aadh") else 60
    word = m.group(1).lower()
    return int(word) if word.isdigit() else _NUMBER_WORDS[word]


QUOTE_COOLDOWN_S = 300  # one famous line per five minutes at most; more gets annoying fast
_BY_ID = {r.id: r for r in REFERENCES}


# "mein delhi ja raha hoon, beech mein dhaba batana": Evon searched near the car and never started Delhi
# (2026-10-14). The destination in their own words starts the route when a stop search leaves it out.
_GOING = re.compile(r"([a-z][a-z.\- ]*?)\s+(?:ja\s+rah[aie]\s+(?:hoon|hu|hun|hain|hai|h)\b|jaa\s+rah[aie]\b|"
                    r"jaana\s+hai|jana\s+hai|chalna\s+hai|le\s+chalo|chalo)\b", re.IGNORECASE)
_FILLER_WORDS = {"yaar", "yar", "mein", "main", "me", "hum", "ham", "abhi", "kal", "aaj", "toh", "to", "mujhe", "hume",
                 "humein", "bhai", "ok", "okay", "acha", "achha", "accha", "sam", "hey", "phir", "fir", "ab", "bas", "ki",
                 "ke", "ka", "ko", "se", "par", "pe", "na", "jaldi", "and", "i", "am", "we", "are"}
_NOT_A_PLACE = {"ghar", "aage", "peeche", "wapas", "bahar", "andar", "washroom", "toilet", "bathroom", "upar", "neeche",
                "office", "raaste", "rasta", "jaldi", "khaane", "khana"}


def going_to(text: str) -> str | None:
    if not (m := _GOING.search(text)):
        return None
    words = m.group(1).split()[-3:]
    while words and words[0].lower() in _FILLER_WORDS:
        words.pop(0)
    if not words or any(w.lower() in _NOT_A_PLACE for w in words):
        return None
    return " ".join(words)


def _squash(name: str) -> str:
    """"Brahma Sarovar" and Prisma's "brahmasaravar" are the same place: letters only, no vowels."""
    return re.sub(r"[^a-z]|[aeiou]", "", name.lower())


_KINDS = {"dhaba", "dhabha", "hotel", "cafe", "restaurant", "pump", "petrol", "station", "coffee", "shop", "store", "wala",
          "wali", "the", "and", "ka", "ki", "ke"}


def same_place(named: str, actual: str) -> bool:
    """Is the place Maps found the one they named? Maps returns other places when it has no match ("Starbucks" gave
    Cafe Aroma). Prisma's spelling varies ("Manna dhaba" for Mannat Dhaba), so close is enough; a name that is only
    a kind of place ("dhaba") matches any."""
    words = [w for w in re.findall(r"[a-z]+", named.lower()) if w not in _KINDS and len(w) >= 3]
    if not words:
        return True
    have, whole = re.findall(r"[a-z]+", actual.lower()), _squash(actual)
    return any(len(_squash(w)) >= 3 and _squash(w) in whole
               or any(SequenceMatcher(None, w, h).ratio() >= 0.75 for h in have) for w in words)


# Searches whose words a memory may change, and what each one looks for. A washroom, pump, ATM, hospital or mechanic
# has nothing a taste could change: asked anyway, Evon wrote "vegetarian washroom" (2026-10-15).
_TAILORED = {"find_food": ("query", "restaurants that serve"), "find_places": ("what", "places"),
             "find_places_to_visit": ("kind", "places to visit")}

# Maps finds these road needs by its own words ("public toilet", not "washroom"); anything else is searched as said
_ROAD_NEEDS = {"toilet": "washroom", "toilets": "washroom", "restroom": "washroom", "public toilet": "washroom",
               "petrol pump": "fuel", "petrol": "fuel", "car repair": "mechanic"}


def road_need(what: str) -> str | None:
    w = what.strip().casefold()
    w = _ROAD_NEEDS.get(w, w)
    return w if w in CATEGORY_QUERIES else None


def _said(words: str | None, text: str) -> bool:
    """Search words the user said themselves ("dosa", "Starbucks", "lake"), not Evon's own ("dessert" for "kuch meetha")."""
    content = [w for w in re.findall(r"[a-z]+", (words or "").lower()) if len(w) >= 3]
    heard = _squash(text)
    return bool(content) and all(_squash(w) in heard for w in content)


def thin(points: list, most: int = 400) -> list:
    """Every n-th point of a route, ends kept: enough to follow the road, small enough to send."""
    step = max(1, -(-len(points) // most))
    return points[::step] if (len(points) - 1) % step == 0 else points[::step] + [points[-1]]


def speakable(name: str) -> str:
    """ALL-CAPS names ("CHAI AND COFFEE HOUSE") get spelled out letter by letter by Timbre."""
    return name.title() if name.isupper() else name


class ToolBox:
    def __init__(self, navigator: Navigator, search: WebSearch | None = None,
                 spawn: Callable[[Coroutine], Any] = asyncio.create_task,
                 clock: Callable[[], float] = time.monotonic,
                 memory: Memory | None = None, user: Callable[[], str] = lambda: "",
                 food: SwiggyFood | None = None, llm: Any = None):
        self._nav = navigator
        self._llm = llm             # folds a memory that bears on a search into its words
        self._food = food
        self._search = search
        self._memory = memory or NoMemory()
        self._user = user
        self._spawn = spawn
        self._clock = clock
        self._last_quote = float("-inf")
        self._reminders: dict[str, int] = {}  # place_id → minutes before arrival
        self.said_minutes: int | None = None   # from the user's own words this turn; beats the model's number
        self.said_destination: str | None = None   # "X ja raha hoon" in this turn's words
        self.said_text: str = ""                    # this turn's words: places named in them are ones they know
        self._handlers = {
            "start_navigation": self._start_navigation,
            "find_places": self._find_places,
            "find_food": self._find_food,
            "find_places_to_visit": self._find_places_to_visit,
            "add_stop": self._add_stop,
            "trip_status": self._trip_status,
            "set_mode": self._set_mode,
            "web_search": self._web_search,
            "quote_line": self._quote_line,
            "remind_before_stop": self._remind_before_stop,
            "what_i_remember": self._what_i_remember,
            "forget_memory": self._forget_memory,
        }

    async def run(self, call: ToolCall) -> ToolOutcome:
        call, tailored = await self._tailored(call)
        out = await self._run(call)
        if tailored and "error" not in out.result:
            out.result = {**out.result, "searched_for": tailored}
        log.info("tool %s(%s) -> %s", call.name, json.dumps(call.arguments, ensure_ascii=False),
                 json.dumps(out.result, ensure_ascii=False))
        return out

    async def _tailored(self, call: ToolCall) -> tuple[ToolCall, str | None]:
        """Selective recall at search time: one short call decides if a memory bears on this search."""
        slot, what = _TAILORED.get(call.name, (None, ""))
        if not (slot and self._llm) or "_invalid_json" in call.arguments:
            return call, None
        words = call.arguments.get(slot)
        if call.name == "find_places_to_visit":
            topics, needs = {"sights"}, set()
        elif call.name == "find_food":
            topics, needs = {"food", "diet"}, {"diet"}
        else:
            # a specific kind of place they asked for: a temple stays a temple ("temple near forts" for "mandir",
            # 2026-10-15); only food and a place to stay have needs and favourites that can narrow it
            need = road_need(words or "")
            topic = ("food" if need in ("food", "coffee") else "stay" if need == "hotel" else "other") if need \
                else await search_topic(self._llm, words or "")
            topics, needs = {"food": ({"food", "diet"}, {"diet"}), "stay": ({"stay"}, {"stay"})}.get(topic, (set(), set()))
        named = call.name == "find_places" or _said(words, self.said_text)
        if named and call.name == "find_places_to_visit":
            return call, None            # a kind of place they named ("lake") is searched as they said it
        # only memories on this search's topic: the rest is how "sunset point aloo paratha" happened
        on_topic = await self._memory.about(self._user(), topics) if topics else []
        if on_topic and named:
            liked = [f for f in on_topic if not needs & f.topics]
            ok = await asyncio.gather(*(fits(self._llm, f, words) for f in liked))
            on_topic = [f for f in on_topic if needs & f.topics] + [f for f, good in zip(liked, ok) if good]
        if not on_topic:
            return call, None
        words = await tailor_search(self._llm, what, call.arguments.get(slot), self.said_text, on_topic)
        if not words:
            return call, None
        return ToolCall(call.id, call.name, {**call.arguments, slot: words}), words

    async def _run(self, call: ToolCall) -> ToolOutcome:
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
            path=thin(route.points),
        )

    async def _start_navigation(self, destination: str | None = None, stop_for: list[str] | None = None,
                                place_id: str | None = None) -> ToolOutcome:
        if place_id:
            route = await self._nav.start_at(self._nav.place(place_id))
        elif not destination:
            return ToolOutcome({"error": "invalid_arguments"})
        elif self._in_town(destination):   # "wahin chalo" became the town the car is in (2026-10-14)
            return ToolOutcome({"error": "already_there", "note": "The car is already in that town: they mean a "
                                "place. Use the place_id of the place they picked from your last suggestions."})
        else:
            route = await self._nav.start(destination)
        self._spawn(self._nav.prefetch())
        self._reminders.clear()
        result = {"destination": route.label, "distance_km": round(route.distance_m / 1000),
                  "duration_minutes": round(route.duration_s / 60)}
        if route.address:
            result["address"] = route.address
        wanted = [c for c in (stop_for or []) if c in CATEGORY_QUERIES]
        found = await asyncio.gather(*(self._nav.find_ahead(c, limit=1) for c in wanted), return_exceptions=True)
        suggestions = [{"for": c, "place_id": hits[0].place.id, "name": speakable(hits[0].place.name),
                        "km_ahead": hits[0].km_ahead, "rating": hits[0].place.rating}
                       for c, hits in zip(wanted, found) if isinstance(hits, list) and hits]
        if suggestions:
            result["suggested_stops"] = suggestions  # offered, not added: add_stop needs the user's yes
            return ToolOutcome(result, navigate=self._navigate())
        say = (f"{result['destination']} का रास्ता Maps में खोल दिया, {result['distance_km']} km, "
               f"लगभग {result['duration_minutes']} minute।")
        return ToolOutcome(result, navigate=self._navigate(), say=say)

    async def _remind_before_stop(self, place_id: str | None = None, place: str | None = None,
                                  minutes_before: int = 5, destination: str | None = None,
                                  every: bool = False, any_of_kind: bool = False) -> ToolOutcome:
        if not (place_id or place):
            return ToolOutcome({"error": "invalid_arguments"})
        result: dict[str, Any] = {}
        navigate = None
        if not destination and self._nav.route is None:
            destination = self.said_destination
        if destination and not self._already_at(destination):
            started = await self._start_navigation(destination)   # clears old reminders: a new trip
            result["route"], navigate = started.result, started.navigate
        found = []
        if place_id and not every:
            try:
                by_id = self._nav.place(place_id)
                # an id from another place is dropped: "starbucks" came with Cafe Aroma's id (2026-10-14)
                found = [by_id] if not place or same_place(place, by_id.name) else []
            except UnknownPlace:
                if not place:        # Evon sometimes adds an id borrowed from the worked examples
                    raise
        if not found:
            # any temple will do for "mandir aaye toh batana"; a name must match ("Starbucks" isn't Cafe Aroma)
            named = [a.place for a in await self._nav.find_on_route(place)
                     if any_of_kind or same_place(place, a.place.name)]
            if not named:
                return ToolOutcome({**result, "error": "place_not_found_on_route"}, navigate=navigate)
            found = named if every else named[:1]
        minutes = max(1, int(self.said_minutes or minutes_before))
        for p in found:
            self._reminders[p.id] = minutes
        names = [speakable(p.name) for p in found]
        result |= {"will_remind": names if every else names[0], "minutes_before": minutes}
        route = f"{result['route']['destination']} का रास्ता शुरू कर दिया। " if "route" in result else ""
        if every:
            return ToolOutcome(result, navigate=navigate, say=f"{route}रास्ते में हर {speakable(place.strip().title())} से "
                                                               f"{minutes} minute पहले बता दूँगी।")
        return ToolOutcome(result, navigate=navigate, say=f"{route}{names[0]} से {minutes} minute पहले बता दूँगी।")

    def due_reminders(self) -> list[tuple[str, int]]:
        """(place name, minutes away) for reminders whose time has come; each fires once."""
        due = []
        for place_id, before in list(self._reminders.items()):
            try:
                minutes = self._nav.minutes_to(place_id)
            except Exception:
                continue  # no GPS fix yet
            if minutes is None:
                del self._reminders[place_id]  # already passed
            elif minutes <= before:
                del self._reminders[place_id]
                due.append((speakable(self._nav.place(place_id).name), minutes))
        return due

    async def _find_places(self, what: str, where: str = "route", near: str | None = None,
                           destination: str | None = None) -> ToolOutcome:
        """Along the route ahead, around the car, or around another town: where comes from Evon, and a finished
        route (arrived, parked) no longer counts as the way ahead."""
        if not what or not what.strip():
            return ToolOutcome({"error": "invalid_arguments"})
        category = road_need(what)
        query = None if category else what.strip()
        text = query or CATEGORY_QUERIES[category]
        result: dict[str, Any] = {}
        navigate = None
        if not destination and self._nav.route is None:
            destination = self.said_destination
        if destination and not self._already_at(destination):
            started = await self._start_navigation(destination)
            result["route"], navigate = started.result, started.navigate
            where = "route"
        if where == "town" and not near and self._nav.route is not None:
            near = self._nav.route.label                  # "Chandigarh mein hotel" on the way there
        if where == "town" and near and not self._in_town(near):
            if not (center := await self._locate(near)):
                return ToolOutcome({**result, "error": "place_not_found", "near": near}, navigate=navigate)
            found = await self._nav.find_near(text, 15, limit=5, center=center)
            result["places"] = [{"place_id": p.id, "name": speakable(p.name), "area": p.address, "open_now": p.open_now,
                                 "rating": p.rating} for p, _ in found[:3]]
            result["near"] = near
        elif where == "route" and self._nav.route is not None and not self._nav.arrived:
            result["places"] = [
                {"place_id": a.place.id, "name": speakable(a.place.name), "km_ahead": a.km_ahead, "minutes": a.minutes,
                 "open_now": a.place.open_now, "rating": a.place.rating}
                for a in await self._nav.find_ahead(category or "", query)]
        else:
            found = sorted(await self._nav.find_near(text, 10), key=lambda pk: pk[1])
            result["places"] = [{"place_id": p.id, "name": speakable(p.name), "km_away": km, "open_now": p.open_now,
                                 "rating": p.rating} for p, km in found[:3]]
            if found:
                result["note"] = "km_away is straight from the car."
        if not result["places"]:
            return ToolOutcome({**result, "note": "nothing found; say so"}, navigate=navigate)
        if query:   # Evon said "Bell-N-Dine, biryani achchi मिलेगी" from a Maps name match (2026-10-14)
            result["note"] = (result.get("note", "") + f" Maps knows names and kinds of place, not menus: don't say "
                              f"any of these serve {query}.").strip()
        return ToolOutcome(result, navigate=navigate)

    async def _find_food(self, query: str) -> ToolOutcome:
        """Swiggy knows what places serve and whether they're open; without it (no login, an error, no GPS), Maps."""
        pos = self._nav.position
        if self._food is None or pos is None or (self.said_destination and self._nav.route is None):
            return await self._find_places(query or "food", "route")    # on the way somewhere: along the route
        try:
            found = await self._food.search(query, pos)
        except SwiggyUnavailable as e:
            log.warning("swiggy unavailable, using Maps: %s", e)
            return await self._find_places(query or "food", "route")
        if not found:
            return ToolOutcome({"restaurants": [], "note": f"nothing on Swiggy for {query} near here"})
        restaurants = []
        for r in found:
            item = {"name": speakable(r.name), "area": r.area, "km_away": r.km_away, "open_now": r.open_now,
                    "rating": r.rating, "serves": r.cuisines, "dishes": r.dishes}
            if r.opens_at and not r.open_now:
                item["opens_at"] = r.opens_at
            restaurants.append({k: v for k, v in item.items() if v not in (None, [])})
        return ToolOutcome({"restaurants": restaurants,
                            "note": "km_away is straight from the car, not along the route"})

    async def _find_places_to_visit(self, kind: str, exclude: list[str] | None = None,
                                    within_km: int = 60, near: str | None = None) -> ToolOutcome:
        """Two Maps searches at once (what they asked for, and attractions overall), merged, minus what they know.
        Around the car, or around another town they name ("Delhi ja raha hoon, wahan kya dekhein")."""
        within = max(5, min(int(within_km or 60), 200))
        center = None
        if near and not self._in_town(near):
            if not (center := await self._locate(near)):
                return ToolOutcome({"error": "place_not_found", "near": near})
            within = min(within, 30)                      # around a city: the city, not the drive there
        queries = [f"{kind.strip()} tourist attraction", "tourist attractions"] if kind.strip() else ["tourist attractions"]
        results = await asyncio.gather(*(self._nav.find_near(q, within, center=center) for q in queries))
        known = [_squash(x) for x in (exclude or [])]
        said = _squash(self.said_text)
        seen: set[str] = set()
        places = []
        for place, km in (r for found in results for r in found):
            if place.types and not SIGHT_TYPES.intersection(place.types):
                continue                               # a business that only matched the words
            key = _squash(place.name)
            if key in seen or (len(key) >= 4 and (key in said or any(k and (k in key or key in k) for k in known))):
                continue
            seen.add(key)
            if center:                                     # in another town: where it is, not how far the car is
                places.append({"place_id": place.id, "name": speakable(place.name), "rating": place.rating,
                               "area": place.address})
            else:
                places.append({"place_id": place.id, "name": speakable(place.name), "km_away": km, "rating": place.rating})
        if not places:
            return ToolOutcome({"places": [], "note": f"nothing new found within {within} km; say so"})
        if center:
            return ToolOutcome({"near": near, "places": places[:5],
                                "note": f"Real places in {near} from Maps. Suggest two or three, each with a short reason."})
        return ToolOutcome({"places": places[:5], "note": "Real places from Maps (km_away is straight from the car). "
                                                          "Suggest two or three, each with a short reason."})

    async def _locate(self, near: str) -> tuple[float, float] | None:
        """A town from our list, else Maps' best match near the car."""
        if town := town_named(near, self._nav.position):
            return town[1], town[2]
        found = await self._nav.find_near(near, 200, limit=1)
        return found[0][0].location if found else None

    def _in_town(self, destination: str) -> bool:
        town = nearest_town(*self._nav.position) if self._nav.position else None
        wanted = destination.strip().casefold()
        return town is not None and wanted in [part.removesuffix(" district") for part in town.casefold().split(", ")[:1]]

    def _already_at(self, destination: str) -> bool:
        """Heading there already, or in that town now: Evon fills in the car's own town for "paas mein".
        A town from the worked examples counts too: it isn't anywhere."""
        if EXAMPLE_MARKER.casefold() in destination.casefold():
            return True
        wanted = destination.strip().casefold()
        route, pos = self._nav.route, self._nav.position
        if route is not None and route.label.casefold() == wanted:
            return True
        town = nearest_town(*pos) if pos else None
        return town is not None and wanted in [part.removesuffix(" district") for part in town.casefold().split(", ")]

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

    async def _what_i_remember(self) -> ToolOutcome:
        return ToolOutcome({"memories": [{"id": i, "fact": f} for i, f in await self._memory.list(self._user())]})

    async def _forget_memory(self, memory_id: str | None = None, everything: bool = False) -> ToolOutcome:
        if everything:
            await self._memory.forget(self._user())
            return ToolOutcome({"forgotten": "everything"})
        if not memory_id:
            return ToolOutcome({"error": "say_which_or_everything"})
        await self._memory.forget(self._user(), memory_id)
        return ToolOutcome({"forgotten": memory_id})

    async def _web_search(self, query: str) -> ToolOutcome:
        if self._search is None:
            return ToolOutcome({"error": "web_search_unavailable"})
        try:   # with the note, Evon invented "3 km आगे, खुला है" from web pages 2 times in 20 instead of 6
            return ToolOutcome({**await self._search.search(query), "note": WEB_NOTE})
        except httpx.HTTPError:
            return ToolOutcome({"error": "web_search_unavailable"})

    async def _set_mode(self, mode: str) -> ToolOutcome:
        parsed = parse_mode(mode)
        if parsed is None:
            return ToolOutcome({"error": "unknown_mode"})
        return ToolOutcome({"mode": parsed.value}, mode=parsed)
