import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from urllib.parse import urlencode
from difflib import SequenceMatcher
from typing import Any

import httpx

from sam.adapters.base import ToolCall
from sam.google_places import CATEGORY_QUERIES, Place
from sam.google_routes import RouteNotFound
from sam.modes import Mode, parse_mode
from sam.navigator import Navigator, NoGpsFix, NoRoute, UnknownPlace
from sam.protocol import Briefing, Navigate, NavPoint, PhoneAction, PlaceCard, Places
from sam.persona import EXAMPLE_MARKER
from sam.references import REFERENCES, Reference
from sam.swiggy import SwiggyFood, SwiggyUnavailable
from sam.memory import Memory, NoMemory, search_topic
from sam.towns import nearest_town, town_named
from sam.pickups import Pickups
from sam.shopping import MAX_ITEMS, ShoppingLists
from sam.taste import Taste
from sam.instamart import Basket, Instamart, said
from sam.zomato import Meal, Zomato, said as meal_said
from sam.guardian import is_no
from sam.weather import Weather
from sam.web_search import WebSearch
from sam.telegram import TelegramFailed
from sam.whatsapp import TwilioWhatsApp, WhatsApp, WhatsAppFailed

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
                      # going to Le Petit Chef got stop_for food and "a dhaba on the way" (2026-10-17)
                      "description": "Only the stops they asked for on the way, e.g. ['coffee', 'food']"}},
        []),
    # One search, and where it looks follows the journey. Three place tools made Evon guess where the lines were
    # drawn ("aage koi mandir" as a hospital search, food on the route from Swiggy around the car); with one, Evon
    # only says what, and a town if it is somewhere else (2026-10-16).
    _fn("search",
        "Find real places: a kind of place ('temple', 'washroom', 'dhaba', 'hotel'), something to eat ('biryani'), a "
        "name they said ('Starbucks'), or ideas for where to go: sights, nature, sunset spots, adventure, thrilling or "
        "offbeat places. It looks where it makes sense for the "
        "journey: along the route ahead while driving one, around the car otherwise (with Swiggy for food), or "
        "around another town if you give in_town. Results come with what you know about them that fits: use it to "
        "choose among the results and say why, never to change what they asked for.",
        # "places to visit" was the example, and "thrilling" and "shaant si jagah" both became it (2026-11-10). A mood
        # means different places at different hours: at 3 am a thrill is a haunted fort or a night drive, in the
        # evening go-karting; so Evon reads the moment, nothing here fixes what a mood is.
        {"what": {"type": "string", "description": "What they want, in a few English words: 'temple', 'washroom', "
                                                   "'petrol pump', 'hotel', 'biryani', or the name they said "
                                                   "('Starbucks'). For an outing with a mood (thrilling, calm, "
                                                   "romantic, fun), the kind of place that mood means right now: "
                                                   "for this time of day, open at this hour, and here. Never just "
                                                   "'places to visit'."},
         # "raaste mein dhaba" while driving to Chandigarh became near=Chandigarh, widened three times: thinking read
         # a field called "near" as "say where", and the destination was the place in mind (2026-10-17)
         "in_town": {"type": "string", "description": "Only when they want something in another town or near a "
                                                     "landmark ('Chandigarh mein hotel', 'Banke Bihari ke paas "
                                                     "hotel'): that town or landmark. Leave it out otherwise; the "
                                                     "search then follows the journey."},
         "within_km": {"type": "integer", "description": "How far they would go, if it matters: default 15; a day "
                                                        "trip about 150"},
         # no destination field: Evon filled it for "Chandigarh mein hotel" and started a route there (2026-10-16);
         # "Delhi ja raha hoon, raaste mein dhabe" still starts the route, from their own words (said_destination)
         "exclude": {"type": "array", "items": {"type": "string"},
                     "description": "Places to leave out, by name or place_id: ones they have been to, turned "
                                    "down, or already heard from you ('three more')"}},
        ["what"]),
    _fn("add_stop",
        "Add a place from search as a stop on the route. Call only after the user said yes.",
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
                   "description": "True when they want it for each one on the way ('jab bhi koi Starbucks aaye'); Sam "
                                  "keeps looking ahead as the car goes"},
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
    _fn("song_memory",
        "Which song played at a place or on a day of their past drives, or where they were when a song played: "
        "'kal us waterfall pe kaunsa gaana chal raha tha', 'where were we when Roobaroo played', 'take me where we "
        "played Roobaroo yesterday' (then start_navigation to the destination it gives), 'play the song we played at "
        "that fort yesterday' (then music play with its title and artist). Sam keeps this itself, so they don't have "
        "to remember the song or the place.",
        {"song": {"type": "string", "description": "Part of the song's name, if they said one"},
         "place": {"type": "string", "description": "The place or town they mean, if they named one ('Kempty Falls')"},
         "when": {"type": "string", "description": "'today', 'yesterday' or a date like 2026-11-08, if they said when"}},
        []),
    _fn("forget_memory",
        "Forget one remembered fact (by id from what_i_remember) or everything, when the user asks.",
        {"memory_id": {"type": "string"}, "everything": {"type": "boolean"}}, []),
    _fn("trip_status", "Distance and time remaining to the destination.", {}, []),
    _fn("set_mode", "Switch Sam's mode when the user asks.",
        {"mode": {"type": "string", "enum": [m.value for m in Mode]}}, ["mode"]),
    _fn("set_voice", "Speak from now on in one of the voices they added ('Papa ki awaaz mein bolo'), or in your own "
        "voice again (name 'Sam').",
        {"name": {"type": "string", "description": "A name from 'Voices they added', or 'Sam'"}}, ["name"]),
    _fn("suit_up", "'Suit up': start the trip like a mission. Trip mode on, the route to where they're going if they "
        "say it, and a briefing of the road: time, weather there and a stop on the way.",
        {"destination": {"type": "string", "description": "Where they're going, if they said it this time"}}, []),
    _fn("quote_line",
        "Say one famous line from the reference list, in character, when the moment clearly fits. "
        "Then still answer normally. Use rarely.",
        {"id": {"type": "string", "description": "A line id from the reference list, e.g. 'picture_baaki'"}},
        ["id"]),
    _fn("web_search",
        "Search the web for anything Maps can't answer: news, cricket scores, weather, facts, opening hours, events, "
        "prices and rates (hotel rooms, tickets, fuel) and where to book, or what a place is known for. Answer in "
        "one or two spoken sentences.",
        {"query": {"type": "string", "description": "A short search query, e.g. 'India vs Australia score today'"}},
        ["query"]),
    # one question back instead of a guess: "shaam ko kahin chalte hain" went to a dhaba search (2026-10-16)
    _fn("ask_back",
        "Ask one short question back instead of guessing, when the request could mean quite different things (food, "
        "a drive, a place to visit, something to do) and nothing about the trip, the time or the music settles it. "
        "Not when they named a kind of place, a dish, a destination or something to know.",
        {"question": {"type": "string", "description": "The question, in their language, offering a few choices that "
                                                       "fit the moment, e.g. 'कुछ खाने का मन है या कहीं घूमने का?'"}},
        ["question"]),
    # the phone's own apps, so an alarm rings even if Sam is closed
    # three tools, not one: as one "phone" tool with ten actions, "nidhivan wala book kar do" played the hotel's name
    # on Spotify and "message bhej do" became a note "sent" to Rahul (2026-10-17, convo eval)
    _fn("call",
        "Phone someone now from the phone's contacts, or a number. It only places a voice call: no messages.",
        {"who": {"type": "string", "description": "The person as they said it ('Mummy', 'Rahul Sharma') or a "
                                                 "phone number"}},
        ["who"]),
    _fn("music",
        "Songs in their music app: play what they ask for, or pause, resume, skip to the next or go back to the "
        "previous song. Only music.",
        {"action": {"type": "string", "enum": ["play", "pause", "resume", "next", "previous"]},
         # "brown monday" went to Spotify as heard; it was Brown Munde (2026-10-17)
         "what": {"type": "string", "description": "For play: the song, artist, film, playlist or mood they mean, "
                                                  "spelt the way music apps know it: speech-to-text mishears names, so "
                                                  "write the real title ('Arijit Singh', 'Kun Faya Kun', 'road trip "
                                                  "songs')"},
         # the phone plays in the app they listen to most; a named one wins (2026-10-21)
         "app": {"type": "string", "description": "Only when they name the app ('YouTube Music pe chalao', 'Spotify "
                                                 "par'): its name. Else leave it out."}},
        ["action"]),
    # Blinkit and Zepto take no orders from other apps: Sam keeps the list, the phone opens each item in them
    _fn("order_groceries",
        "Order groceries now from Swiggy Instamart to their home when they want them ordered ('ghar ke liye doodh "
        "aur bread mangwa do', 'order kar do Maggi aur ande', 'instamart se mangwa do'). Fills the cart and returns "
        "it: it never orders by itself. Then read back the items, total, address and cash on delivery and ask if you "
        "should order.",
        {"items": {"type": "array", "items": {"type": "string"},
                   "description": "Each thing, with the amount they said, in their words ('1 litre doodh', 'bread')"}},
        ["items"]),
    _fn("place_grocery_order",
        "Place the Instamart order from order_groceries, only right after they said yes to it ('haan', 'order kar "
        "do'). Cash on delivery.", {}, []),
    # cooked food from a restaurant, delivered home: Zomato, read back and ordered on their yes (2026-11-14)
    _fn("order_food",
        "Order cooked food from a restaurant on Zomato, delivered to their home ('Behrouz se biryani mangwa do', "
        "'ghar pe do paneer roll order kar do', 'zomato se pizza mangwao'). Builds the cart and returns it: it never "
        "orders by itself. Then read back the restaurant, dishes, total and arrival time, and ask if you should "
        "order. Not for groceries, and not for finding a place to eat on the way (that's search).",
        {"dishes": {"type": "array", "items": {"type": "string"},
                    "description": "Each dish with the number they said, in their words ('2 paneer roll', 'veg biryani')"},
         "restaurant": {"type": "string", "description": "Only when they name the restaurant: its name. Else leave it out."}},
        ["dishes"]),
    _fn("place_food_order",
        "Place the Zomato order from order_food, only right after they said yes to it ('haan', 'order kar do'). "
        "Cash on delivery.", {}, []),
    _fn("shopping_list",
        "Their shopping list, for things to buy later: 'list mein chips bhi daal do', 'yaad rakhna doodh lena hai', "
        "'list mein kya hai', or 'Blinkit pe' / 'Zepto pe' by name. Once parked they open the list from their "
        "notifications and each item opens in Blinkit or Zepto. Never say it's ordered.",
        {"action": {"type": "string", "enum": ["add", "remove", "show", "clear"]},
         "items": {"type": "array", "items": {"type": "string"},
                   "description": "For add or remove: each thing, with the amount they said, in their words "
                                  "('6 ande', '1 litre doodh', 'Maggi')"}},
        ["action"]),
    # "book kar do" got a flat "can't": Sam does everything up to paying, and the user pays (2026-10-17)
    _fn("open_booking",
        "Put a hotel's booking page on their phone, filled in with the dates and guests, for them to check and pay "
        "themselves; you can't pay or confirm. Needs the dates and how many people: ask for what they haven't said.",
        {"hotel": {"type": "string", "description": "The hotel's name, as found"},
         "town": {"type": "string", "description": "The town it is in"},
         "check_in": {"type": "string", "description": "YYYY-MM-DD"},
         "check_out": {"type": "string", "description": "YYYY-MM-DD"},
         "adults": {"type": "integer", "description": "How many people"},
         "rooms": {"type": "integer", "description": "How many rooms, if they said"}},
        ["hotel", "town", "check_in", "check_out", "adults"]),
    _fn("send_whatsapp",
        "Write a WhatsApp message for the driver to keep, or for one of their contacts: a trip plan, a shortlist of "
        "hotels or places, a place's details. Their phone opens it in WhatsApp, written, and it goes when they tap "
        "Send. Places from your searches go in place_ids and get their Google Maps links added.",
        # "rahul ko bhi whatsapp kar do" went to the driver's own WhatsApp as "Rahul ko bhej diya" 4 times in 4
        # (2026-10-20, convo eval): who it is for is asked
        {"to": {"type": "string", "description": "Who it is for, as they said it: 'me' when it's for the driver, or "
                                                 "the person's name ('Rahul', 'Mummy')"},
         "text": {"type": "string", "description": "The message, written to be read: short lines, in their language. "
                                                   "No links of your own"},
         "place_ids": {"type": "array", "items": {"type": "string"},
                       "description": "place_ids from search for the places in it, in order"}},
        ["to", "text"]),
    _fn("send_telegram",
        "Send the driver a message on their own Telegram, from Sam's bot, straight away: a trip plan, a shortlist of "
        "hotels or places, a place's details. Only to the driver: for anyone else use WhatsApp or email. Places from "
        "your searches go in place_ids and get their Google Maps links added.",
        {"text": {"type": "string", "description": "The message, written to be read: short lines, in their language. "
                                                   "No links of your own"},
         "place_ids": {"type": "array", "items": {"type": "string"},
                       "description": "place_ids from search for the places in it, in order"}},
        ["text"]),
    _fn("send_email",
        "Write an email for the driver or one of their contacts: a trip plan, a shortlist of hotels or places, a "
        "place's details. Their phone opens it in their mail app, written, and it goes when they tap Send. Places "
        "from your searches go in place_ids and get their Google Maps links added.",
        {"to": {"type": "string", "description": "Who it is for, as they said it: 'me' when it's for the driver, or "
                                                 "the person's name ('Rahul', 'Mummy')"},
         "subject": {"type": "string", "description": "A short subject line"},
         "text": {"type": "string", "description": "The email, written to be read: short lines, in their language. "
                                                   "No links of your own"},
         "place_ids": {"type": "array", "items": {"type": "string"},
                       "description": "place_ids from search for the places in it, in order"}},
        ["to", "subject", "text"]),
    # v2 §7: a friend's pickup is spotted from a place saved as theirs; nothing else about them is kept
    _fn("save_pickup",
        "Save where the car is now as the place they pick someone up ('ye Priya ka ghar hai', 'yahan se Rahul ko "
        "pick karta hoon'). Next time the car stops there briefly and drives off, you'll ask if that person joined.",
        {"person": {"type": "string", "description": "Who they pick up here, as they said it ('Priya', 'Mummy')"}},
        ["person"]),
    _fn("phone",
        "The phone's clock, calendar and notes: set an alarm or a timer, add an event to the calendar, or save a note "
        "or a trip plan for the driver on this phone (a note is never sent to anyone). A reminder at a time ('6 baje yaad dilana') "
        "is an alarm with the reminder as its label.",
        {"action": {"type": "string", "enum": ["alarm", "timer", "calendar", "note"]},
         "time": {"type": "string", "description": "For an alarm or event: 'HH:MM' (24-hour) today or the next time "
                                                  "it comes, or 'YYYY-MM-DD HH:MM'"},
         "minutes": {"type": "integer", "description": "For a timer: how long. For an event: how long it lasts "
                                                      "(default 60)"},
         "text": {"type": "string", "description": "The alarm's label, the event's title, or the note, as the driver "
                                                   "would write it for themselves, with its day and time ('Kal 6 baje "
                                                   "Prem Mandir, prasad lena'): never 'User wants to…'"}},
        ["action"]),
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
    say_en: str | None = None   # the same for someone speaking English: "okay take me there" got Hindi (2026-10-17)
    phone: PhoneAction | None = None   # for the phone's own apps: alarm, timer, calendar, note
    show: Places | None = None         # for the car screen: what a search found
    voice: str | None = None           # set_voice: a voice's name, or "" for Sam's own
    brief: Briefing | None = None      # suit_up: the trip at a glance, for the car screen


# "pahle bata dena", also with a word or two between ("pahle mujhe bata dena"); "pehle batao" is "first tell me"
_REMINDER = re.compile(r"\b(?:remind\w*|yaad\s+dila\w*|(?:pehle|pahle|pehele)\s+(?:\w+\s+){0,2}"
                       r"(?:(?:bata|bol)\s*(?:dena|dijiye|dijiyega|deena|de\s+na)|batana)\b)", re.IGNORECASE)


BREAK_AFTER_KM = 10    # the briefing's stop is out on the road, not in the town they're leaving

# "suit up" as Prisma writes it: in Latin letters or Devanagari, with a space, a hyphen or neither
_SUIT_UP = re.compile(r"\bsuit\s*-?\s*up\b|सूट\s*-?\s*अप", re.IGNORECASE)


def asks_to_suit_up(text: str) -> bool:
    return bool(_SUIT_UP.search(text))


# "note kar lo", "likh lo", "नोट कर लो", "take a note": Evon sometimes said it back and saved nothing (2026-11-10)
_NOTE = re.compile(r"\bnote\s*(kar|kr|bana)\s*(lo|lijiye|do|dena)\b|\blikh\s*(lo|lijiye|do|dena)\b|"
                   r"\btake\s+(a\s+)?note\b|\bnote\s+(this|that|down)\b|\bmake\s+a\s+note\b|"
                   r"नोट\s*(कर|बना)\s*(लो|दो|लीजिए)|लिख\s*(लो|लीजिए|दो)",   # no \b: it breaks on Devanagari vowel signs
                   re.IGNORECASE)


def asks_for_note(text: str) -> bool:
    return bool(_NOTE.search(text))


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


# Google's daily quota used up (429): said as that, never as a place that doesn't exist (2026-11-10)
MAPS_BUSY = {"error": "maps_busy", "note": "Google Maps' daily limit is used up for now: say so plainly, that "
             "routes and places work again after about 12:30 pm, and don't guess distances"}
HELD_S = 300            # a WhatsApp message waits this long for the phone to find the contact's number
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
# a kind of place asked for, not one place: the search picks it ("thrilling places lekar chalo" became a route to
# "thrilling places lekar", a homestay that Google matched by name, 2026-11-09)
_A_KIND = {"places", "place", "jagah", "jagahon", "jagahein", "jaghah", "spot", "spots", "kahin", "kahi", "koi", "kuch",
           "something", "somewhere", "thrilling", "adventure", "adventurous", "offbeat", "mazedaar", "achhi", "acchi",
           "badhiya", "nice", "cool", "fun", "ghumne", "ghoomne", "wali", "wala", "type"}
_TAKE_ME = {"lekar", "leke", "le", "kar", "ke"}       # "X lekar chalo" / "X le chalo": take me to X


def trip_time(minutes: int) -> tuple[str, str]:
    """How long a drive takes, as said aloud: "5 घंटे 25 minute" / "5 h 25 min", not "325 minute"."""
    h, m = divmod(max(1, minutes), 60)
    if not h:
        return f"{m} minute", f"{m} minutes"
    hi = f"{h} {'घंटा' if h == 1 else 'घंटे'}" + (f" {m} minute" if m else "")
    en = (f"{h} h {m} min" if m else f"{h} hour" + ("s" if h > 1 else ""))
    return hi, en


def going_to(text: str) -> str | None:
    if not (m := _GOING.search(text)):
        return None
    words = m.group(1).split()
    while words and words[-1].lower() in _TAKE_ME:
        words.pop()
    words = words[-3:]
    while words and words[0].lower() in _FILLER_WORDS:
        words.pop(0)
    if not words or any(w.lower() in _NOT_A_PLACE | _A_KIND for w in words):
        return None
    return " ".join(words)


# "if a result is clearly the song" kept "brown monday" with Brown Munde in the results; "sounds like" finds it, and
# moods and eras stay as said (8 of 8 on hand cases, 2026-10-17)
SONG_MEANT = """A driver asked their car assistant for music. Speech-to-text often turns Indian song and artist names
into similar-sounding words ("kun fire kun" for "Kun Faya Kun"). It heard: "{heard}"
Web results for it:
{titles}
If a result's song or artist sounds like what was heard, that is what they meant: reply with only the song name and
the artist, no other words. If they asked for a kind of music rather than one song (a mood, an era, "romantic
songs"), or nothing matches, reply with exactly what was heard. Reply with that only."""
_MEDIA_SAID = {"pause": ("Music रोक दिया।", "Paused."), "resume": ("Music फिर से चला दिया।", "Playing again."),
               "next": ("अगला गाना।", "Next song."), "previous": ("पिछला गाना।", "Previous song.")}


_ME = {"me", "myself", "mujhe", "mujh", "main", "self", "driver", "user", "मुझे", "मैं", "मेरे"}
# "rahul ko bhi whatsapp kar do", "papa ko bhej do": a person, not "isko" (this) or "mujhko" (me)
_FOR_SOMEONE = re.compile(r"\b(\w+)\s+ko\s+(?:\w+\s+){0,4}?(?:whats\s*app|bhej|send|message|forward|e?-?mail)", re.I)
_NOT_A_PERSON = _ME | {"isko", "usko", "inko", "unko", "ise", "use", "mujhko", "mereko", "humko", "hamko", "apne",
                       "plan", "details", "ye", "yeh", "wo", "woh", "sab", "isse"}
_WHATSAPP_FAILED = {
    "token_expired": ("WhatsApp का access token expire हो गया है, server पर नया डालना होगा।",
                      "The WhatsApp access token has expired; the server needs a new one."),
    "number_not_allowed": ("आपका number अभी WhatsApp test list में नहीं है, Meta के API Setup में जोड़ना होगा।",
                           "Your number isn't on the WhatsApp test list yet; add it in Meta's API Setup."),
    "window_closed": ("WhatsApp पर नहीं गया: पहले Sam के WhatsApp number पर एक hi भेज दीजिए।",
                      "It didn't go through: send a hi to Sam's WhatsApp number first."),
    "account_locked": ("WhatsApp पर नहीं भेज पाई: Meta ने WhatsApp business account रोक रखा है।",
                       "I couldn't send it: Meta has locked the WhatsApp business account."),
    "login_failed": ("WhatsApp service में login नहीं हो पाया: server पर Twilio token देखना होगा।",
                     "I couldn't log in to the WhatsApp service: the Twilio token on the server needs checking."),
    "not_joined": ("WhatsApp पर नहीं गया: पहले Twilio sandbox को join वाला message भेज दीजिए।",
                   "It didn't go through: send the join message to the Twilio sandbox first."),
    "unavailable": ("अभी WhatsApp पर नहीं भेज पाई।", "I couldn't send it to WhatsApp just now."),
    "not_verified": ("Sam का WhatsApp number अभी verify नहीं हुआ है, इसलिए message आपके WhatsApp में तैयार है: "
                     "notification खोलकर Send दबा दीजिए।",
                     "Sam's WhatsApp number isn't verified yet, so the message is written in your WhatsApp: open the "
                     "notification and tap Send."),
}
_WHATSAPP_FAILED["undeliverable"] = _WHATSAPP_FAILED["unavailable"]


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


# Maps finds these road needs by its own words ("public toilet", not "washroom"); anything else is searched as said
_ROAD_NEEDS = {"toilet": "washroom", "toilets": "washroom", "restroom": "washroom", "public toilet": "washroom",
               "petrol pump": "fuel", "petrol": "fuel", "car repair": "mechanic"}


def road_need(what: str) -> str | None:
    w = what.strip().casefold()
    w = _ROAD_NEEDS.get(w, w)
    return w if w in CATEGORY_QUERIES else None


_MEMORY_TOPICS = {"food": {"food", "diet"}, "stay": {"stay"}, "sights": {"sights"}}
_GENERIC_TYPES = {"point_of_interest", "establishment", "store", "food"}
# An outing asked for ("thrilling places", "ghumne ki jagah"): Maps matches the words in business names, and offered
# "Thrilling 22" (a cafe) and "Motel Banyan" for haunted places on a real drive (2026-11-09). Food and beds aren't
# outings unless they asked for one.
_OUTING = re.compile(r"\b(thrill\w*|adventur\w*|haunted|offbeat|sights?|sightseeing|places?\s+to\s+(?:visit|see)|ghum\w*|"
                     r"ghoom\w*|tourist|picnic|sunset|viewpoints?|trek\w*|waterfalls?)\b", re.IGNORECASE)
_NOT_AN_OUTING = {"restaurant", "cafe", "coffee_shop", "bakery", "bar", "meal_takeaway", "meal_delivery",
                  "fast_food_restaurant", "food_court", "lodging", "hotel", "motel", "guest_house", "hostel",
                  "bed_and_breakfast", "inn", "cottage", "resort_hotel", "extended_stay_hotel", "farmstay"}


_SIGHT_TYPES = {"tourist_attraction", "park", "museum", "historical_landmark", "historical_place", "monument",
                "amusement_park", "amusement_center", "water_park", "zoo", "aquarium", "hiking_area", "national_park",
                "state_park", "natural_feature", "place_of_worship", "hindu_temple", "church", "mosque", "gurudwara",
                "campground", "adventure_sports_center", "observation_deck", "garden", "botanical_garden", "beach",
                "lake", "scenic_spot", "cultural_landmark", "art_gallery", "go_karting_venue", "skateboard_park"}


def outings_first(places: list, what: str, topic: str | None, place_of=lambda x: x) -> list:
    """For an outing, the real sights when Maps found any: a print shop had come back with the monuments."""
    if topic != "sights" and not _OUTING.search(what):
        return places
    sights = [x for x in places if set(place_of(x).types) & _SIGHT_TYPES]
    return sights or places


# A mood or an idea, not an errand: Maps matches such words in names ("Thrilling 22" was a cafe), the web knows what a
# place is known for (2026-11-10). Ideas come from the web, then each is found on Maps for distance, hours and a route.
_DISCOVERY = re.compile(r"\b(thrill\w*|adventur\w*|haunted|spooky|offbeat|romantic|peaceful|calm|quiet|serene|scenic|"
                        r"sunset|sunrise|viewpoints?|fun|exciting|hidden|unique|picnic|trek\w*|night\s*drive|"
                        r"things\s+to\s+do|places?\s+to\s+(?:visit|see)|sights?|sightseeing|ghum\w*|ghoom\w*)\b",
                        re.IGNORECASE)
WEB_IDEAS = 3           # places from the web looked up on Maps: each is a paid Places call
IDEAS = """A driver asked for "{what}" near {town}; it is {when}. From these web results, name up to {n} specific real
places in or near {town} that fit, and that make sense to go to {when}. One per line, as: Place name | what it is known
for, in under 8 words. Only places named in the results; nothing else.

{results}"""


def daypart(hour: int) -> str:
    return ("late at night" if hour < 5 else "in the morning" if hour < 12 else "in the afternoon" if hour < 17
            else "in the evening" if hour < 21 else "at night")


def outing_fits(place: Place, what: str, topic: str | None) -> bool:
    """False for a cafe, restaurant or place to sleep offered for an outing they asked for."""
    if topic != "sights" and not _OUTING.search(what):
        return True
    return not (set(place.types) & _NOT_AN_OUTING)
WATCH_EVERY_KM = 20      # a route search returns a few places; further ones are found as the car gets nearer


@dataclass
class Watch:
    """A kind of place ("temple") or a chain ("Starbucks") to keep looking for ahead, this trip."""
    place: str
    any_of_kind: bool
    minutes: int
    checked_at_km: float
    once: bool                # "mandir aaye toh batana": the next one; "jab bhi Starbucks aaye": each one


def _when(text: str, now: datetime) -> datetime | None:
    """'18:30' (today, or tomorrow once it has passed) or '2026-10-17 18:30'."""
    text = text.strip().replace("T", " ")
    try:
        if len(text) > 5:
            return datetime.strptime(text, "%Y-%m-%d %H:%M")
        t = datetime.strptime(text, "%H:%M")
    except ValueError:
        return None
    when = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=1)


def thin(points: list, most: int = 400) -> list:
    """Every n-th point of a route, ends kept: enough to follow the road, small enough to send."""
    step = max(1, -(-len(points) // most))
    return points[::step] if (len(points) - 1) % step == 0 else points[::step] + [points[-1]]


# "chalao", "baja do", "play it": asked to play, not "kaunsa chala tha" (which played)
_PLAY_ASKED = re.compile(r"(?i)\b(chalao|chala\s*do|chalaiye|chalaye|bajao|baja\s*do|bajaiye|lagao|laga\s*do|sunao|"
                         r"suna\s*do|play)\b|चलाओ|चला दो|बजाओ|बजा दो|लगाओ|लगा दो|सुनाओ")
_SAYS_SUIT_UP = re.compile(r"(?i)\bsuit|mission|सूट|मिशन")
_SAYS_MAIL = re.compile(r"(?i)\b(e-?mail|mail|gmail)\b|ईमेल|मेल")
_SAYS_WHATSAPP = re.compile(r"(?i)whats\s*app|व्हाट्सएप|व्हाट्सऐप")
GROCERY_NOTE = ("Nothing is ordered yet. Say it in this order, briefly: the items with prices (which are their usual), "
                "anything not found, the total; then, if they_usually_also_buy has things, offer one or two by name "
                "('aapka usual X bhi daal doon?'); and end with it going to their Home address, cash on delivery, and "
                "whether to order ('Home pe, cash on delivery. Order kar doon?'). If they want more added, call "
                "order_groceries again with everything; call place_grocery_order after they say yes.")
FOOD_NOTE = ("Nothing is ordered yet. Say it briefly: the restaurant, the dishes with prices, anything not on its "
             "menu, the total and when it arrives; end with it going to their Home address, cash on delivery, and "
             "whether to order ('Home pe, cash on delivery. Order kar doon?'). If they change dishes, call order_food "
             "again with everything; call place_food_order after they say yes.")
_ORDER_ASKED = re.compile(r"(?i)mang\w*\s*(do|dena|dijiye|na)|order\s*(kar|karo|kardo)|मंग\w*\s*(दो|देना)|ऑर्डर")
_FOR_LATER = re.compile(r"(?i)blinkit|zepto|list|लिस्ट|baad\s*mein|बाद में|yaad\s*rakh")
BASKET_S = 600            # a cart read back ten minutes ago is not the one they mean now
_CONFIRM = re.compile(r"(?i)\b(haan|han|haa|hanji|ji|yes|yeah|ok|okay|theek|confirm|bilkul|zaroor|chalo)\b|"
                      r"\b(order|place)\s*(kar|karo|kardo|kar\s*do)|mangwa\s*do|हाँ|हां|जी|ठीक|कर दो|मंगवा दो")


def _confirmed(text: str) -> bool:
    return bool(_CONFIRM.search(text or "")) and not is_no(text or "")


SONG_NOTE = ("Sam kept these itself, from the songs their music app played. Name the song and artist; to play it "
             "again, music play with its title and artist; to go back there, start_navigation to its destination.")
SONG_NONE = "Nothing like that in the songs Sam kept: say so plainly, and never guess a song or a place."


# words that say nothing about which song or where: Evon passes them as the song ("gaana", "kal fort pe")
_SONG_FILLER = frozenset("gaana gana gaane song songs music kal aaj parso yesterday today the that this when where "
                         "which what wala wali wale woh jo jab tha thi the hum humne gaye chala chalao chal raha play "
                         "played playing bajao baja kaunsa kaun bahut accha achha yaar wahan wapas take place".split())


def _words(text: str | None) -> set[str]:
    return {w for w in re.findall(r"\w{3,}", (text or "").casefold()) if w not in _SONG_FILLER}


def _songs_meant(plays: list[dict], song: str | None, place: str | None, said: str) -> list[dict]:
    """The plays they mean: a song named in their words first; else a place or town they named ("fort", "Lodhi");
    else, when they named neither, all of them. Evon's own `song` counts only if they said it."""
    said_low = said.casefold()
    title = _words(song) if song and (not said or song.casefold() in said_low) else set()
    if title:
        by_title = [p for p in plays if title & _words(p.get("title"))]
        if by_title:
            return by_title
    where = _words(place) | _words(said) | _words(song)
    by_place = [p for p in plays if where & _words(f"{p.get('place') or ''} {p.get('town') or ''}")]
    if by_place:
        return by_place
    return [] if title or place or (song and _words(song)) else plays


def _song_destination(play: dict) -> str | None:
    """Where a play happened, as start_navigation takes it: the place and town, the town, or the spot itself."""
    named = ", ".join(n for n in (play.get("place"), play.get("town")) if n)
    if named:
        return named
    return f"{play['at'][0]},{play['at'][1]}" if play.get("at") else None


def speakable(name: str) -> str:
    """ALL-CAPS names ("CHAI AND COFFEE HOUSE") get spelled out letter by letter by Timbre."""
    return name.title() if name.isupper() else name


class ToolBox:
    def __init__(self, navigator: Navigator, search: WebSearch | None = None,
                 spawn: Callable[[Coroutine], Any] = asyncio.create_task,
                 clock: Callable[[], float] = time.monotonic,
                 memory: Memory | None = None, user: Callable[[], str] = lambda: "", shopping: ShoppingLists | None = None,
                 food: SwiggyFood | None = None, llm: Any = None, now: Callable[[], datetime] = datetime.now,
                 whatsapp: WhatsApp | TwilioWhatsApp | None = None, telegram=None, weather: Weather | None = None,
                 voices: Callable[[], list[str]] = list, pickups: Pickups | None = None, taste: Taste | None = None,
                 groceries: Instamart | None = None, meals: Zomato | None = None):
        self._nav = navigator
        self._groceries = groceries
        self._meals = meals
        self._meal: tuple[Meal, float] | None = None       # the Zomato cart read back to them, and when
        self._basket: tuple[Basket, float] | None = None   # the Instamart cart read back to them, and when
        self._taste = taste         # the songs they played, with when and where
        self._pickups = pickups
        self._weather = weather
        self._voices = voices       # names of the voices this account added
        self._whatsapp = whatsapp
        self._telegram = telegram
        self._held: dict[str, tuple[str, str, float]] = {}   # WhatsApp messages waiting for a contact's number
        self._llm = llm             # says what kind of search it is: food, a stay, sights or other
        self._food = food
        self._web = search
        self._memory = memory or NoMemory()
        self._user = user
        self._shopping = shopping
        self._spawn = spawn
        self._clock = clock
        self._last_quote = float("-inf")
        self._reminders: dict[str, int] = {}  # place_id → minutes before arrival
        self._reminded: set[str] = set()       # place_ids already spoken about: a watch never adds them again
        self._watches: list[Watch] = []        # kinds or chains to keep looking for ahead, this trip
        self._now = now
        self.said_minutes: int | None = None   # from the user's own words this turn; beats the model's number
        self.said_destination: str | None = None   # "X ja raha hoon" in this turn's words
        self.said_text: str = ""                    # this turn's words: places named in them are ones they know
        self._noted_in: str | None = None   # the request a note was already saved for
        self._handlers = {
            "start_navigation": self._start_navigation,
            "search": self._search,
            "phone": self._phone,
            "call": self._call,
            "open_booking": self._open_booking,
            "send_whatsapp": self._send_whatsapp,
            "send_email": self._send_email,
            "send_telegram": self._send_telegram,
            "music": self._music,
            "shopping_list": self._shopping_list,
            "ask_back": self._ask_back,
            "add_stop": self._add_stop,
            "trip_status": self._trip_status,
            "set_mode": self._set_mode,
            "set_voice": self._set_voice,
            "suit_up": self._suit_up,
            "web_search": self._web_search,
            "quote_line": self._quote_line,
            "remind_before_stop": self._remind_before_stop,
            "what_i_remember": self._what_i_remember,
            "forget_memory": self._forget_memory,
            "song_memory": self._song_memory,
            "order_groceries": self._order_groceries,
            "place_grocery_order": self._place_grocery_order,
            "order_food": self._order_food,
            "place_food_order": self._place_food_order,
            "save_pickup": self._save_pickup,
        }

    def harmless(self, call: ToolCall) -> bool:
        """Only reads: safe to start before Evon has decided (TurnRunner's early lookups). A search can start the
        route to where they said they're going, so that one waits."""
        if call.name in ("web_search", "trip_status", "what_i_remember", "song_memory"):
            return True
        if call.name == "search":
            going = self.said_destination if self._nav.route is None else None
            return not call.arguments.get("destination") and not (going and not self._already_at(going))
        return False

    async def run(self, call: ToolCall) -> ToolOutcome:
        out = await self._run(call)
        log.info("tool %s(%s) -> %s", call.name, json.dumps(call.arguments, ensure_ascii=False),
                 json.dumps(out.result, ensure_ascii=False))
        return out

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
        except httpx.HTTPStatusError as e:
            return ToolOutcome(MAPS_BUSY if e.response.status_code == 429 else {"error": "maps_unavailable"})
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
        self._reminders.clear()           # a new trip: what to watch for starts over
        self._reminded.clear()
        self._watches.clear()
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
        hi, en = trip_time(result["duration_minutes"])
        say = f"{result['destination']} का रास्ता मैप पर, {result['distance_km']} km, लगभग {hi}।"
        say_en = f"Route to {result['destination']} is on the map: {result['distance_km']} km, about {en}."
        return ToolOutcome(result, navigate=self._navigate(), say=say, say_en=say_en)

    async def _start_route_or_say_why(self, destination: str) -> ToolOutcome:
        try:
            return await self._start_navigation(destination)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                return ToolOutcome(MAPS_BUSY | {"destination": destination})
            return ToolOutcome({"error": "maps_unavailable", "destination": destination})
        except (RouteNotFound, httpx.HTTPError):
            return ToolOutcome({"error": "destination_not_found", "destination": destination})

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
            started = await self._start_route_or_say_why(destination)   # clears old reminders: a new trip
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
        watch = (every or any_of_kind) and bool(place)
        if not found:
            # any temple will do for "mandir aaye toh batana"; a name must match ("Starbucks" isn't Cafe Aroma)
            named = [a.place for a in await self._nav.find_on_route(place)
                     if any_of_kind or same_place(place, a.place.name)]
            if not named and not watch:
                return ToolOutcome({**result, "error": "place_not_found_on_route"}, navigate=navigate)
            found = named if every else named[:1]
        minutes = max(1, int(self.said_minutes or minutes_before))
        for p in found:
            self._reminders[p.id] = minutes
        if watch and (every or not found):    # keep looking ahead: for each one, or until the first turns up
            self._watches.append(Watch(place, any_of_kind, minutes, self._nav.progress_km, once=not every))
        started = "route" in result and "destination" in result["route"] and "error" not in result["route"]
        route = f"{result['route']['destination']} का रास्ता शुरू कर दिया। " if started else ""
        route_en = f"Route to {result['route']['destination']} started. " if started else ""
        if not found:
            result |= {"watching_for": place, "minutes_before": minutes, "note": "none on the route yet"}
            return ToolOutcome(result, navigate=navigate, say=f"{route}अभी रास्ते में कोई {place} नहीं दिखा, आगे "
                                                               f"देखती रहूँगी और {minutes} minute पहले बता दूँगी।",
                               say_en=f"{route_en}No {place} on the route yet; I'll keep looking and tell you "
                                      f"{minutes} minutes before one.")
        names = [speakable(p.name) for p in found]
        result |= {"will_remind": names if every else names[0], "minutes_before": minutes}
        if every:
            kind = speakable(place.strip().title())
            return ToolOutcome(result, navigate=navigate, say=f"{route}रास्ते में हर {kind} से {minutes} minute पहले "
                                                               f"बता दूँगी।",
                               say_en=f"{route_en}I'll tell you {minutes} minutes before every {kind} on the way.")
        return ToolOutcome(result, navigate=navigate, say=f"{route}{names[0]} से {minutes} minute पहले बता दूँगी।",
                           say_en=f"{route_en}I'll tell you {minutes} minutes before {names[0]}.")

    @property
    def watching(self) -> bool:
        return bool(self._watches)

    async def check_watches(self) -> None:
        """Look ahead again for what they asked to hear about, every WATCH_EVERY_KM of the route: Maps gives a few
        places per search, so ones further on turn up as the car gets nearer. Never the same place twice."""
        if self._nav.route is None or self._nav.position is None:
            return
        at = self._nav.progress_km
        for w in list(self._watches):
            if at - w.checked_at_km < WATCH_EVERY_KM:
                continue
            w.checked_at_km = at
            try:
                ahead = await self._nav.find_on_route(w.place)
            except Exception as e:
                log.warning("watch for %s skipped: %s", w.place, e.__class__.__name__)
                continue
            new = [a.place for a in ahead if (w.any_of_kind or same_place(w.place, a.place.name))
                   and a.place.id not in self._reminders and a.place.id not in self._reminded]
            for p in new[:1] if w.once else new:
                self._reminders[p.id] = w.minutes
            if w.once and new:
                self._watches.remove(w)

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
                self._reminded.add(place_id)
            elif minutes <= before:
                del self._reminders[place_id]
                self._reminded.add(place_id)
                due.append((speakable(self._nav.place(place_id).name), minutes))
        return due

    async def _search(self, what: str, in_town: str | None = None, within_km: int | None = None,
                      exclude: list[str] | None = None, destination: str | None = None,
                      near: str | None = None) -> ToolOutcome:
        """One search; where it looks follows the journey. Along the route ahead while driving one; around the car
        otherwise, with Swiggy too for food (Maps has the dhaba in the hills, Swiggy knows menus and what is open);
        around another town when they asked about one. What Sam knows about them comes back with the results, for
        Evon to choose with: a memory never changes the search itself ("temple near forts" for "mandir", 2026-10-15)."""
        what = (what or "").strip()
        near = in_town or near            # near: what the field was called before, still in old conversations
        if not what:
            return ToolOutcome({"error": "invalid_arguments"})
        if near and EXAMPLE_MARKER.casefold() in near.casefold():   # "near Example Jheel", from the worked examples
            near = None
        need = road_need(what)
        text = CATEGORY_QUERIES[need] if need else what
        within = max(2, min(int(within_km or 15), 200))
        result: dict[str, Any] = {}
        navigate = None
        # what Sam knows is read while Maps searches, then narrowed to this search's topic
        known_facts = asyncio.create_task(self._memory.about(self._user(), set().union(*_MEMORY_TOPICS.values())))
        ideas = (asyncio.create_task(self._web_ideas(what, near, within))
                 if not need and self._web is not None and self._llm is not None and _DISCOVERY.search(what) else None)
        if not destination and self._nav.route is None:
            destination = self.said_destination
        if destination and not self._already_at(destination):
            # "mujhe star bucks jaana hai": no route to "star bucks", but the search still finds Starbucks (2026-10-17)
            started = await self._start_route_or_say_why(destination)
            result["route"], navigate = started.result, started.navigate
        if near and not self._in_town(near):
            if not (center := await self._locate(near)):
                return ToolOutcome({**result, "error": "place_not_found", "near": near}, navigate=navigate)
            found, topic = await asyncio.gather(self._nav.find_near(text, min(within, 30), limit=8, center=center),
                                                self._topic(what, need))
            found = outings_first([(p, d) for p, d in found if outing_fits(p, what, topic)], what, topic, lambda x: x[0])
            result["near"] = near
            result["where"] = f"around {near}"
            places = [self._place(p, area=p.address) for p, _ in found]
        elif self._on_the_way():
            ahead, topic = await asyncio.gather(self._nav.find_ahead(need or "", None if need else what, limit=5),
                                                self._topic(what, need))
            ahead = outings_first([a for a in ahead if outing_fits(a.place, what, topic)], what, topic, lambda a: a.place)
            places = [self._place(a.place, km_ahead=a.km_ahead, minutes=a.minutes) for a in ahead]
            result["where"] = f"along the road ahead to {self._nav.route.label}"
        else:
            found, topic = await asyncio.gather(self._nav.find_near(text, within, limit=8), self._topic(what, need))
            found = outings_first([(p, km) for p, km in found if outing_fits(p, what, topic)], what, topic, lambda x: x[0])
            places = [self._place(p, km_away=km) for p, km in found]
            result["where"] = "around the car"
            if topic == "food" and (restaurants := await self._swiggy(what)):
                result["restaurants"] = restaurants
            result["note"] = "km_away is straight from the car."
        if ideas is not None:     # what the web knows to suit the mood, first; then Maps' own
            from_web = await ideas
            seen = {p["place_id"] for p in from_web}
            places = from_web + [p for p in places if p["place_id"] not in seen]
        # by name ("kal Brahma Sarovar gaya") or by the place_id just read out ("three more", 2026-10-17)
        known = [_squash(x) for x in (exclude or []) if len(_squash(x)) >= 3]
        places = [p for p in places if p["place_id"] not in (exclude or [])
                  and not any(k in _squash(p["name"]) for k in known)]
        # the hour decides what's on offer: at 3 am a closed theme park led "thrilling" (2026-11-10). Open first, then
        # unknown, then closed, each kept in Maps' order
        places = sorted(places, key=lambda p: {True: 0, None: 1, False: 2}[p.get("open_now")])[:5]
        restaurants = result.pop("restaurants", None)
        if not (places or restaurants):
            return ToolOutcome({**result, "places": [], "note": "nothing found; say so, or try once wider"},
                               navigate=navigate)
        if not need:   # Evon said "Bell-N-Dine, biryani achchi मिलेगी" from a Maps name match (2026-10-14)
            result["note"] = (result.get("note", "") + f" Maps knows names and kinds of place, not menus: don't "
                              f"say a place from Maps serves {what}.").strip()
        elif topic == "food":   # "Punjabi Tadka Dhaba, pure vegetarian" to a vegetarian, from nothing (2026-10-17)
            result["note"] = (result.get("note", "") + " Maps knows names and kinds of place, not menus: say a "
                              "place is veg or serves a dish only if its name or kind says so.").strip()
        facts = [f for f in await known_facts if _MEMORY_TOPICS.get(topic, set()) & set(getattr(f, "topics", ()))][:5]
        # Read out as a list, the results ignored a vegetarian's diet 4 times in 6; with what Sam knows said in the
        # instruction, ahead of the list, 1 in 6 (2026-10-16, answer_eval)
        known_line = f"What you know about them: {' '.join(facts)} " if facts else ""
        # "give me the top five cafes" got two: "one or two" won over their own number (2026-10-17, convo eval)
        result["choose"] = (f"{known_line}Suggest the ones that suit them best right now, given that, the time and "
                            f"the mood, and say why in a few words: as many as they asked for, else one or two; "
                            f"don't read out the whole list."
                            + (" Ones with open_now false are closed at this hour: suggest them only to say so."
                               if any(p.get("open_now") is False for p in places) else ""))
        result["places"] = places
        if restaurants:
            result["restaurants"] = restaurants
        return ToolOutcome(result, navigate=navigate, show=self._cards(what, places))

    def _cards(self, what: str, places: list[dict[str, Any]]) -> Places | None:
        cards = []
        for found in places:
            try:    # only for the screen: a card that can't be made never costs the search its answer
                p = self._nav.place(found["place_id"])
            except Exception:
                continue
            km = found.get("km_away", found.get("km_ahead"))
            cards.append(PlaceCard(place_id=p.id, name=p.name, lat=p.location[0], lng=p.location[1], rating=p.rating,
                                   area=p.address, open_now=p.open_now, km=km))
        return Places(title=" ".join(what.split())[:80], places=cards) if cards else None

    def _on_the_way(self) -> bool:
        """Driving a route: "aage" is the road. Arrived, or parked a while, it is around the car again."""
        return self._nav.route is not None and not self._nav.arrived and self._nav.parked_minutes is None

    async def _topic(self, what: str, need: str | None) -> str | None:
        if need:
            return "food" if need in ("food", "coffee") else "stay" if need == "hotel" else "other"
        return await search_topic(self._llm, what) if self._llm else None

    @staticmethod
    def _place(p: Place, **where: Any) -> dict[str, Any]:
        kind = next((t.replace("_", " ") for t in p.types if t not in _GENERIC_TYPES), None)
        # under a kilometre in metres: 0.05 km was said as "0 km" (2026-11-10)
        for key, metres in (("km_away", "metres_away"), ("km_ahead", "metres_ahead")):
            km = where.get(key)
            if km is not None and km < 1:
                where = {k: v for k, v in where.items() if k != key} | {metres: int(max(10, round(km * 1000, -1 if km < 0.1 else -2)))}
        return {"place_id": p.id, "name": speakable(p.name), **({"kind": kind} if kind else {}), **where,
                "open_now": p.open_now, "rating": p.rating, **({"reviews": p.reviews} if p.reviews else {}),
                **({"price": p.price} if p.price else {})}

    async def _swiggy(self, what: str) -> list[dict[str, Any]]:
        pos = self._nav.position
        if self._food is None or pos is None:
            return []
        try:
            found = await self._food.search(what, pos)
        except SwiggyUnavailable as e:
            log.warning("swiggy unavailable: %s", e)
            return []
        restaurants = []
        for r in found[:3]:
            item = {"name": speakable(r.name), "area": r.area, "km_away": r.km_away, "open_now": r.open_now,
                    "rating": r.rating, "serves": r.cuisines, "dishes": r.dishes, "from": "Swiggy"}
            if r.opens_at and not r.open_now:
                item["opens_at"] = r.opens_at
            restaurants.append({k: v for k, v in item.items() if v not in (None, [])})
        return restaurants

    async def _ask_back(self, question: str) -> ToolOutcome:
        question = (question or "").strip()
        if not question:
            return ToolOutcome({"error": "invalid_arguments"})
        return ToolOutcome({"asked": question}, say=question)

    async def _save_pickup(self, person: str) -> ToolOutcome:
        person = " ".join((person or "").split())[:40]
        if not person:
            return ToolOutcome({"error": "invalid_arguments", "note": "whose place it is"})
        if self._pickups is None or self._nav.position is None:
            return ToolOutcome({"error": "unavailable", "note": "no GPS fix yet: ask them to try once the car has one"})
        person = self._pickups.save(self._user(), person, self._nav.position)
        return ToolOutcome({"saved": person}, say=f"ठीक है, ये {person} की जगह याद रख ली।",
                           say_en=f"Got it, I'll remember this as {person}'s place.")

    async def _call(self, who: str) -> ToolOutcome:
        """The phone's dialer calls; the name is looked up in its contacts there, never sent anywhere else."""
        who = " ".join((who or "").split())[:80]
        if not who:
            return ToolOutcome({"error": "invalid_arguments", "note": "who to call"})
        return ToolOutcome({"sent_to_phone": {"action": "call", "who": who}}, phone=PhoneAction(action="call", who=who),
                           say=f"{who} को call लगा रही हूँ।", say_en=f"Calling {who}.")

    async def _open_booking(self, hotel: str, town: str, check_in: str, check_out: str, adults: int,
                            rooms: int | None = None) -> ToolOutcome:
        """Booking.com's page for that hotel and those dates, as a notification on the phone: they look, choose the
        room and pay. Nothing is booked or paid here."""
        hotel, town = " ".join((hotel or "").split())[:80], " ".join((town or "").split())[:60]
        try:
            day_in, day_out = date.fromisoformat(check_in.strip()), date.fromisoformat(check_out.strip())
            adults, rooms = int(adults), int(rooms or max(1, -(-int(adults) // 3)))
        except (ValueError, TypeError, AttributeError):
            return ToolOutcome({"error": "invalid_arguments", "note": "dates as YYYY-MM-DD and how many people"})
        today = self._now().date()
        if not hotel or day_in < today or not 0 < (day_out - day_in).days <= 30 or not 0 < adults <= 30:
            return ToolOutcome({"error": "invalid_arguments", "today": today.isoformat(),
                                "note": "check-in today or later, check-out after it, and how many people"})
        url = "https://www.booking.com/searchresults.html?" + urlencode(
            {"ss": f"{hotel}, {town}", "checkin": day_in.isoformat(), "checkout": day_out.isoformat(),
             "group_adults": adults, "no_rooms": rooms, "group_children": 0})
        nights = (day_out - day_in).days
        label = f"{hotel}: {day_in:%d %b} to {day_out:%d %b}, {adults} guests"
        return ToolOutcome(
            {"sent_to_phone": {"booking_page": hotel, "check_in": day_in.isoformat(), "check_out": day_out.isoformat(),
                               "adults": adults, "rooms": rooms}, "note": "nothing is booked or paid yet"},
            phone=PhoneAction(action="open_link", url=url, text=label),
            say=f"{hotel} का booking page phone पर भेज दिया: {day_in.day} से {day_out.day} {day_out:%B}, {nights} रात, "
                f"{adults} लोग। Notification खोलकर room देख लीजिए, payment आप ही करेंगे।",
            say_en=f"{hotel}'s booking page is on your phone: {day_in:%d %B} to {day_out:%d %B}, {nights} night"
                   f"{'s' if nights > 1 else ''}, {adults} guests. Open the notification to pick the room and pay.")

    async def _send_whatsapp(self, text: str, to: str = "me", place_ids: list[str] | None = None) -> ToolOutcome:
        """The phone's own WhatsApp opens it, written, for one tap on Send: to anyone in their contacts, with no
        business account. The Cloud API (when on) sends to the driver's own number by itself. Links come from Maps'
        own place ids, never from Evon's words."""
        if _SAYS_MAIL.search(self.said_text) and not _SAYS_WHATSAPP.search(self.said_text):
            # "mujhe mail kar do" went to WhatsApp once in two (2026-11-10): their word wins
            subject = " ".join(text.split())[:60].rstrip(" ,.:") or "From Sam"
            return await self._send_email(to=to, subject=subject, text=text, place_ids=place_ids)
        who, me = self._recipient(to)
        text = (text or "").strip()[:3000]
        if not text:
            return ToolOutcome({"error": "invalid_arguments", "note": "the message"})
        message, places = self._with_places(text, place_ids)
        if not me and getattr(self._whatsapp, "reaches_contacts", False):
            # from Sam's WhatsApp (Twilio), no tap: the phone finds their number and answers with it (2026-11-09)
            send_id = uuid.uuid4().hex[:12]
            now = time.monotonic()
            self._held = {k: v for k, v in self._held.items() if now - v[2] < HELD_S}
            self._held[send_id] = (message, who, now)
            return ToolOutcome(
                {"sending_on_whatsapp": {"to": who, "places": [p.name for p in places]},
                 "note": "Sam's WhatsApp sends it once the phone finds their number; you'll be told if it went"},
                phone=PhoneAction(action="whatsapp", who=who, text=message, send_id=send_id),
                say=f"{who} को WhatsApp भेज रही हूँ।", say_en=f"Sending it to {who} on WhatsApp.")
        if not (me and self._whatsapp):
            # not sent until they tap Send: Sam says it's ready, never that it went (2026-10-20)
            return ToolOutcome(
                {"sent_to_phone": {"whatsapp_to": "me" if me else who, "places": [p.name for p in places]},
                 "note": "written in WhatsApp on their phone; it goes when they tap Send"},
                phone=PhoneAction(action="whatsapp", who=None if me else who, text=message),
                say="WhatsApp message तैयार है: notification खोलकर Send दबा दीजिए।" if me else
                    f"{who} के लिए WhatsApp message तैयार है: notification खोलकर Send दबा दीजिए।",
                say_en="Your WhatsApp message is ready: open the notification and tap Send." if me else
                       f"The WhatsApp message for {who} is ready: open the notification and tap Send.")
        try:
            await self._whatsapp.send(message)
        except WhatsAppFailed as e:
            hi, en = _WHATSAPP_FAILED.get(e.reason, _WHATSAPP_FAILED["unavailable"])
            # whatever stopped Sam's number, the message still reaches them: written in their own WhatsApp
            return ToolOutcome({"error": "whatsapp_failed", "reason": e.reason,
                                "note": "written in WhatsApp on their phone instead; it goes when they tap Send"},
                               phone=PhoneAction(action="whatsapp", who=None, text=message), say=hi, say_en=en)
        return ToolOutcome({"sent_to_whatsapp": {"places": [p.name for p in places]}},
                           say="WhatsApp पर भेज दिया।", say_en="Sent it to your WhatsApp.")

    async def _web_ideas(self, what: str, near: str | None, within: int) -> list[dict[str, Any]]:
        """Places the web suggests for this mood, here and at this hour, each found on Maps: [] if anything fails."""
        pos = self._nav.position
        town = near or (nearest_town(*pos) if pos else None)
        if not town:
            return []
        when = daypart(self._now().hour)
        try:
            async with asyncio.timeout(6.0):
                found = await self._web.search(f"{what} in {town} {when}")
                results = "\n".join(f"- {r.get('title', '')}: {r.get('snippet', '')}" for r in found.get("results", []))
                if not results:
                    return []
                reply = "".join([e.text async for e in self._llm.stream([{"role": "user", "content": IDEAS.format(
                    what=what, town=town, when=when, n=WEB_IDEAS, results=results)}], [])])
        except Exception as e:
            log.info("web ideas skipped: %s", e.__class__.__name__)
            return []
        reply = re.sub(r"(?s)<think>.*?</think>", "", reply)
        named = []
        for line in reply.splitlines():
            name, _, why = line.strip(" -*•").partition("|")
            if len(name.strip()) >= 3:
                named.append((name.strip(), why.strip()))
        center = await self._locate(near) if near and not self._in_town(near) else None

        async def on_maps(name: str, why: str) -> dict[str, Any] | None:
            try:
                hits = await self._nav.find_near(f"{name} {town}", max(within, 60), limit=1, center=center)
            except Exception:
                return None
            for p, km in hits:
                if _squash(name)[:6] in _squash(p.name) or _squash(p.name)[:6] in _squash(name):
                    # around another town: where it is, as the other results say (km there is from its centre)
                    where = {"area": p.address} if center is not None else {"km_away": km}
                    return self._place(p, **where) | ({"known_for": why[:80]} if why else {})
            return None
        got = await asyncio.gather(*(on_maps(n, w) for n, w in named[:WEB_IDEAS]))
        return [g for g in got if g is not None]

    def _recipient(self, to: str | None) -> tuple[str, bool]:
        """Who a message is for, and whether that's the driver: their own words beat Evon's "me" (1 run in 4,
        2026-10-20)."""
        who = " ".join((to or "me").split())[:40]
        named = _FOR_SOMEONE.search(self.said_text)
        if who.casefold() in _ME and named and named.group(1).casefold() not in _NOT_A_PERSON:
            who = named.group(1).title()
        return who, who.casefold() in _ME

    def _with_places(self, text: str, place_ids: list[str] | None) -> tuple[str, list[Place]]:
        """The message with each place's name, rating, address and Google Maps link: links from Maps' own place ids,
        never from Evon's words. Places it found that the text names come with their links even if Evon left the
        ids out (an email had the best hotel's name but no link, 2026-11-10)."""
        if not place_ids:
            place_ids = [p.id for p in self._nav.known_places() if len(p.name) >= 4 and p.name.casefold() in text.casefold()]
        places = []
        for place_id in (place_ids or [])[:8]:
            try:
                places.append(self._nav.place(place_id))
            except UnknownPlace:
                continue
        parts = [text]
        for p in places:
            line = p.name + (f" ⭐ {p.rating}" if p.rating else "") + (f"\n{p.address}" if p.address else "")
            link = "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": p.name, "query_place_id": p.id})
            parts.append(f"{line}\n{link}")
        return "\n\n".join(parts), places

    async def _send_telegram(self, text: str, place_ids: list[str] | None = None, to: str | None = None) -> ToolOutcome:
        """Straight to their own Telegram from Sam's bot: no tap, no business verification."""
        text = (text or "").strip()[:3000]
        if not text:
            return ToolOutcome({"error": "invalid_arguments", "note": "the message"})
        if self._telegram is None:
            return ToolOutcome({"error": "telegram_not_set_up"}, say="Telegram अभी set up नहीं है।",
                               say_en="Telegram isn't set up yet.")
        message, places = self._with_places(text, place_ids)
        try:
            await self._telegram.send(message)
        except TelegramFailed as e:
            hi, en = {
                "not_started": ("Telegram पर नहीं गया: पहले Sam के bot को एक बार /start भेज दीजिए।",
                                "It didn't go: send Sam's bot /start once on Telegram first."),
                "bad_token": ("Telegram bot का token गलत है, server पर देखना होगा।",
                              "The Telegram bot's token is wrong; it needs checking on the server."),
            }.get(e.reason, ("अभी Telegram पर नहीं भेज पाई।", "I couldn't send it to Telegram just now."))
            return ToolOutcome({"error": "telegram_failed", "reason": e.reason}, say=hi, say_en=en)
        return ToolOutcome({"sent_to_telegram": {"places": [p.name for p in places]}},
                           say="Telegram पर भेज दिया।", say_en="Sent it to your Telegram.")

    async def _send_email(self, to: str, subject: str, text: str, place_ids: list[str] | None = None) -> ToolOutcome:
        """Written in the phone's mail app for one tap on Send: the contact's address is found on the phone, the
        driver's own is theirs to fill in or already set in their mail app."""
        who, me = self._recipient(to)
        text = (text or "").strip()[:3000]
        if not text:
            return ToolOutcome({"error": "invalid_arguments", "note": "the email"})
        body, places = self._with_places(text, place_ids)
        subject = " ".join((subject or "From Sam").split())[:140]
        return ToolOutcome(
            {"written_in_mail_app": {"to": "me" if me else who, "places": [p.name for p in places]},
             "note": "written in their mail app; it goes when they tap Send"},
            phone=PhoneAction(action="email", who=None if me else who, text=body, subject=subject),
            say="Email तैयार है: notification खोलकर Send दबा दीजिए।" if me else
                f"{who} के लिए email तैयार है: notification खोलकर Send दबा दीजिए।",
            say_en="Your email is ready: open the notification and tap Send." if me else
                   f"The email for {who} is ready: open the notification and tap Send.")

    def take_whatsapp(self, send_id: str) -> tuple[str, str] | None:
        """The message held for this id and who it's for, once: a repeated or stale id sends nothing."""
        held = self._held.pop(send_id, None)
        if held is None or time.monotonic() - held[2] > HELD_S:
            return None
        return held[0], held[1]

    async def _shopping_list(self, action: str, items: list | None = None) -> ToolOutcome:
        if (action == "add" and items and self._groceries is not None and _ORDER_ASKED.search(self.said_text)
                and not _FOR_LATER.search(self.said_text)):
            # "doodh aur bread mangwa do" stayed on the list with Instamart connected (2026-11-10): they want it now
            return await self._order_groceries(items)
        return await self._kept_list(action, items)

    async def _kept_list(self, action: str, items: list | None = None) -> ToolOutcome:
        """Kept for when they're parked; the phone's notification follows every change. Confirmed in fixed words,
        ending "और कुछ?" so the next item needs no "Hey Sam"."""
        if self._shopping is None or not self._user():
            return ToolOutcome({"error": "unavailable"}, say="Shopping list अभी नहीं चल रही।",
                               say_en="The shopping list isn't working right now.")
        user, items = self._user(), [str(i) for i in (items or []) if str(i).strip()][:MAX_ITEMS]
        before = self._shopping.get(user)
        if action == "add" and items:
            now = self._shopping.add(user, items)
            said = ", ".join(items)
            if before:
                hi, en = f"{said} भी डाल दिया, अब {len(now)} चीज़ें हैं। और कुछ?", \
                    f"Added {said} too; that's {len(now)} things. Anything else?"
            else:
                hi = f"List में डाल दिया: {said}। Park करके notification से Blinkit या Zepto पर मँगा लीजिए। और कुछ?"
                en = f"Added {said} to your list. Once you're parked, open it from your notifications for Blinkit " \
                     f"or Zepto. Anything else?"
        elif action == "remove" and items:
            now = self._shopping.remove(user, items)
            hi, en = f"{', '.join(items)} हटा दिया।", f"Took {', '.join(items)} off the list."
        elif action == "clear":
            now = self._shopping.clear(user)
            hi, en = "List साफ़ कर दी।", "Cleared the list."
        elif action == "show":
            return ToolOutcome({"list": before},
                               say=f"List में हैं: {', '.join(before)}।" if before else "List अभी खाली है।",
                               say_en=f"On the list: {', '.join(before)}." if before else "The list is empty.")
        else:
            return ToolOutcome({"error": "invalid_arguments"})
        return ToolOutcome({"list": now, "ordered": False}, say=hi, say_en=en,
                           phone=PhoneAction(action="shopping", items=now))

    async def _music(self, action: str, what: str | None = None, app: str | None = None) -> ToolOutcome:
        """Their music app plays it (the phone picks the one they listen to most, unless they named one); pause and
        skip go to whichever app is playing. Confirmed in fixed words, at once."""
        what = " ".join((what or "").split())[:120]
        app = " ".join((app or "").split())[:40] or None
        if action == "play" and what:
            what = await self._song_meant(what)
            return ToolOutcome({"sent_to_phone": {"action": "play", "what": what, **({"app": app} if app else {})}},
                               phone=PhoneAction(action="play", query=what, app=app),
                               say=f"{app} पर {what} चला रही हूँ।" if app else f"{what} चला रही हूँ।",
                               say_en=f"Playing {what} on {app}." if app else f"Playing {what}.")
        if action not in ("play", "pause", "resume", "next", "previous"):
            return ToolOutcome({"error": "invalid_arguments"})
        action = "resume" if action == "play" else action      # "gaana chalao": carry on with what was playing
        hi, en = _MEDIA_SAID[action]
        return ToolOutcome({"sent_to_phone": {"action": action}}, phone=PhoneAction(action=action), say=hi, say_en=en)

    async def _song_meant(self, heard: str) -> str:
        """Prisma mishears song names ("brown monday" for Brown Munde) and Evon doesn't know them all: the web does.
        One search on what was heard, and a quick read of the titles for the song they meant; else what was heard."""
        if self._web is None or self._llm is None:
            return heard
        try:
            async with asyncio.timeout(3.0):
                found = await self._web.search(f"{heard} song")
                titles = "\n".join(f"- {r.get('title', '')}" for r in found.get("results", [])[:6])
                if not titles:
                    return heard
                reply = "".join([e.text async for e in self._llm.stream(
                    [{"role": "user", "content": SONG_MEANT.format(heard=heard, titles=titles)}], [])])
        except Exception as e:     # slow or down: the music app gets what was heard
            log.info("song lookup skipped: %s", e.__class__.__name__)
            return heard
        meant = " ".join(re.sub(r"(?s)<think>.*?</think>", "", reply).strip().strip('"').split())[:120]
        # a page title read back whole ("Brown Munde - song and lyrics by AP Dhillon... | Spotify") is spoken: the name
        meant = re.split(r"\s+\|\s+|\s+-\s+song and lyrics|\s*\((?:official|lyric|full)", meant, flags=re.I)[0].strip()
        if meant and meant.casefold() != heard.casefold():
            log.info("song: heard %r, meant %r", heard, meant)
        return meant or heard

    async def _phone(self, action: str, time: str | None = None, minutes: int | None = None,
                     text: str | None = None) -> ToolOutcome:
        """The phone's own clock, calendar and notes do it, so it works even if Sam is closed."""
        text = (text or "").strip()[:200]
        if action != "note" and asks_for_note(self.said_text):
            # "note kar lo … 11 baje" is a note with a time in it, not an alarm (2026-11-10)
            action = "note"
        if action == "timer":
            if not minutes or not 0 < int(minutes) <= 24 * 60:
                return ToolOutcome({"error": "invalid_arguments", "note": "a timer needs minutes"})
            msg = PhoneAction(action="timer", seconds=int(minutes) * 60, text=text)
        elif action == "note":
            if not text:
                return ToolOutcome({"error": "invalid_arguments", "note": "a note needs its text"})
            # the time Evon put in its own field was dropped: "kal subah 6 baje Prem Mandir" saved as "Prem Mandir"
            when = _when(time or "", self._now()) if time else None
            if when is not None:
                # a day only when Evon gave one: "06:00" guessed as today at 3 am read "आज" for their "kal" (2026-11-10)
                dated = bool(re.match(r"\s*\d{4}-\d{2}-\d{2}", time or ""))
                text = f"{text} ({when:%d %b %H:%M})" if dated else f"{text} ({when:%H:%M})"
                text = text[:200]
            if self._noted_in is not None and self._noted_in == self.said_text:
                # one note a request: Evon followed "note" with an "alarm" for the same thing (2026-11-10)
                return ToolOutcome({"done": "already saved as a note", "note": "say nothing more about it"})
            self._noted_in = self.said_text
            msg = PhoneAction(action="note", text=text)
        elif action in ("alarm", "calendar"):
            when = _when(time or "", self._now())
            if when is None:
                return ToolOutcome({"error": "invalid_arguments", "note": "give the time as HH:MM"})
            if action == "alarm":
                msg = PhoneAction(action="alarm", hour=when.hour, minute=when.minute, text=text)
            else:
                msg = PhoneAction(action="calendar", start=f"{when:%Y-%m-%dT%H:%M}", text=text or "Sam",
                                  minutes=max(5, min(int(minutes or 60), 24 * 60)))
        else:
            return ToolOutcome({"error": "invalid_arguments"})
        return ToolOutcome({"sent_to_phone": msg.model_dump(exclude_none=True, exclude={"type"})}, phone=msg)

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
        if self._nav.route is None:   # "hotel dilvao" became add_stop with no route at all (2026-10-17)
            return ToolOutcome({"error": "no_active_route", "note": "a stop goes on a route; to go there now, use "
                                                                    "start_navigation"})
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

    async def _song_memory(self, song: str | None = None, place: str | None = None,
                           when: str | None = None) -> ToolOutcome:
        if self._taste is None:
            return ToolOutcome({"error": "song_memory_unavailable"})
        found = _songs_meant(self._taste.recall(self._user(), self._now(), day=when), song, place, self.said_text)[:5]
        if not found:
            return ToolOutcome({"songs": [], "note": SONG_NONE})
        songs = [{"title": p["title"], "artist": p["artist"], "when": p["when"], "destination": _song_destination(p),
                  "stopped_there": p["stopped"]} for p in found]
        if _PLAY_ASKED.search(self.said_text):     # "woh gaana chalao": found and played, not only named (2026-11-10)
            top = found[0]
            what = " ".join(filter(None, (top["title"], top["artist"])))
            return ToolOutcome({"songs": songs, "playing": top["title"],
                                "note": "It is playing now on their phone: say which song and where it played, briefly."},
                               phone=PhoneAction(action="play", query=what))
        return ToolOutcome({"songs": songs, "note": SONG_NOTE})

    async def _order_groceries(self, items: list | None = None) -> ToolOutcome:
        """Instamart's cart, filled and read back; without a Swiggy login, the list for Blinkit and Zepto."""
        wanted = [str(i) for i in (items or []) if str(i).strip()]
        if not wanted:
            return ToolOutcome({"error": "invalid_arguments", "note": "which things"})
        if self._groceries is not None:
            try:
                basket = await self._groceries.fill(wanted)
            except SwiggyUnavailable as e:
                log.warning("instamart unavailable: %s", e)
            else:
                if not basket.items:
                    return ToolOutcome({"cart": said(basket), "ordered": False,
                                        "note": "Instamart has none of these in stock there: say so plainly."})
                self._basket = (basket, self._clock())
                return ToolOutcome({"cart": said(basket), "ordered": False, "note": GROCERY_NOTE})
        listed = await self._kept_list("add", wanted)
        return replace(listed, result={**listed.result, "ordered": False,
                                       "note": "Instamart isn't connected: they're on the list for Blinkit and Zepto."})

    async def _place_grocery_order(self) -> ToolOutcome:
        """Only the cart they just heard, only on their own yes, only once, and only cash on delivery."""
        if self._groceries is None or self._basket is None or self._clock() - self._basket[1] > BASKET_S:
            self._basket = None
            return ToolOutcome({"error": "no_cart", "note": "Nothing is waiting to be ordered: fill it first."})
        basket = self._basket[0]
        if not _confirmed(self.said_text):
            return ToolOutcome({"error": "not_confirmed", "note": "Ask them plainly whether to order it, and wait."})
        if basket.warning:
            self._basket = None
            return ToolOutcome({"error": "cart_problem", "problem": basket.warning, "note": "Say what's wrong; no order."})
        if not basket.cash_on_delivery:
            self._basket = None
            return ToolOutcome({"error": "no_cash_on_delivery",
                                "note": "Cash on delivery isn't offered for this cart: they can pay in the Swiggy app."})
        self._basket = None                          # one checkout per cart, whatever happens next
        try:
            placed = await self._groceries.order(basket)
        except SwiggyUnavailable as e:
            log.warning("instamart checkout failed: %s", e)
            return ToolOutcome({"ordered": False, "note": "It didn't go through. Don't try again: they can check the "
                                                          "Swiggy app to see if it was placed."})
        return ToolOutcome({"ordered": True, "order_id": placed.get("orderId"), "status": placed.get("status"),
                            "pay": "cash on delivery", "total": basket.total,
                            "note": "Ordered on Instamart, cash on delivery: say so in a few words."})

    async def _order_food(self, dishes: list | None = None, restaurant: str | None = None) -> ToolOutcome:
        """Zomato's cart for their dishes, read back; ordered only by place_food_order on their yes."""
        wanted = [str(d) for d in (dishes or []) if str(d).strip()]
        if not wanted:
            return ToolOutcome({"error": "invalid_arguments", "note": "which dishes"})
        if self._meals is None:
            return ToolOutcome({"ordered": False, "note": "Food ordering isn't connected: say so."})
        self._meal = None
        try:
            meal = await self._meals.fill(wanted, restaurant)
        except SwiggyUnavailable as e:
            log.warning("zomato unavailable: %s", e)
            return ToolOutcome({"ordered": False, "note": "Zomato isn't connected or didn't answer: say so plainly, "
                                                          "nothing is ordered."})
        if not meal.items:
            return ToolOutcome({"order": meal_said(meal), "ordered": False,
                                "note": "No restaurant delivering home has these: say so plainly."})
        self._meal = (meal, self._clock())
        return ToolOutcome({"order": meal_said(meal), "ordered": False, "note": FOOD_NOTE})

    async def _place_food_order(self) -> ToolOutcome:
        """Only the cart they just heard, only on their own yes, only once, and only cash on delivery."""
        if self._meals is None or self._meal is None or self._clock() - self._meal[1] > BASKET_S:
            self._meal = None
            return ToolOutcome({"error": "no_order", "note": "Nothing is waiting to be ordered: build it first."})
        meal = self._meal[0]
        if not _confirmed(self.said_text):
            return ToolOutcome({"error": "not_confirmed", "note": "Ask them plainly whether to order it, and wait."})
        self._meal = None                            # one checkout per cart, whatever happens next
        if not meal.cash_on_delivery:
            return ToolOutcome({"error": "no_cash_on_delivery",
                                "note": "Cash on delivery isn't offered here: they can order in the Zomato app."})
        try:
            placed = await self._meals.order(meal)
        except SwiggyUnavailable as e:
            log.warning("zomato checkout failed: %s", e)
            return ToolOutcome({"ordered": False, "note": "It didn't go through. Don't try again: they can check the "
                                                          "Zomato app to see if it was placed."})
        return ToolOutcome({"ordered": True, "order_id": placed.get("order_id"), "restaurant": meal.restaurant,
                            "pay": "cash on delivery", "total": meal_said(meal)["total"], "arrives_in": meal.eta,
                            "note": "Ordered on Zomato, cash on delivery: say so in a few words, with when it arrives."})

    async def _forget_memory(self, memory_id: str | None = None, everything: bool = False) -> ToolOutcome:
        if everything:
            await self._memory.forget(self._user())
            if self._taste:
                self._taste.forget(self._user())
            return ToolOutcome({"forgotten": "everything"})
        if not memory_id:
            return ToolOutcome({"error": "say_which_or_everything"})
        await self._memory.forget(self._user(), memory_id)
        return ToolOutcome({"forgotten": memory_id})

    async def _web_search(self, query: str) -> ToolOutcome:
        if self._web is None:
            return ToolOutcome({"error": "web_search_unavailable"})
        try:   # with the note, Evon invented "3 km आगे, खुला है" from web pages 2 times in 20 instead of 6
            return ToolOutcome({**await self._web.search(query), "note": WEB_NOTE})
        except httpx.HTTPError:
            return ToolOutcome({"error": "web_search_unavailable"})

    async def _set_mode(self, mode: str) -> ToolOutcome:
        parsed = parse_mode(mode)
        if parsed is None:
            return ToolOutcome({"error": "unknown_mode"})
        return ToolOutcome({"mode": parsed.value}, mode=parsed)


    async def _set_voice(self, name: str) -> ToolOutcome:
        wanted = (name or "").strip().casefold()
        if wanted in ("sam", "own", "default", "apni", ""):
            return ToolOutcome({"voice": "Sam", "note": "Back in your own voice: say so in a few words."}, voice="")
        match = next((v for v in self._voices() if v.casefold() == wanted), None)
        if match is None:
            return ToolOutcome({"error": "no_such_voice", "voices": self._voices() or "none added yet",
                                "note": "Voices are added in the Sam app: the person reads one line aloud."})
        return ToolOutcome({"voice": match, "note": f"From your next sentence you speak in {match}'s voice: greet them "
                                                    f"in one short line, the way {match} would."}, voice=match)

    async def _suit_up(self, destination: str | None = None) -> ToolOutcome:
        """Trip mode, the route if they named a place, then what's ahead, looked up together: the weather where they're
        going and one food stop on the way. Fuel is left out: Sam can't read the car's tank."""
        if self.said_text and not _SAYS_SUIT_UP.search(self.said_text):   # "wahan wapas le chalo" got one (2026-11-10)
            return ToolOutcome({"error": "not_asked", "note": "They didn't ask to suit up: do what they asked. To go "
                                "somewhere, start_navigation there."})
        navigate = None
        if destination and not self._in_town(destination):
            started = await self._start_route_or_say_why(destination)
            if "error" in started.result:
                return ToolOutcome({**started.result, "mode": "trip"}, mode=Mode.TRIP)
            navigate = started.navigate
        if self._nav.route is None:
            return ToolOutcome({"mode": "trip", "briefing": "no_route",
                                "note": "Trip mode is on. Ask in one short, upbeat line where they're headed."},
                               mode=Mode.TRIP, brief=Briefing())
        status = self._nav.status()
        lat, lng = self._nav.route.destination

        async def weather():
            return await self._weather.at(lat, lng) if self._weather else None

        async def stop():   # a break on the road: the dhaba round the corner in town isn't one (0 km, 2026-10-21)
            for find in (lambda: self._nav.find_on_route("dhaba"), lambda: self._nav.find_ahead("food", limit=8)):
                try:   # the whole road first: the corridor ahead of a car still in town had none past 10 km
                    hits = [h for h in await find() if h.km_ahead >= BREAK_AFTER_KM]
                except Exception:
                    continue
                if hits:
                    return hits[:1]
            return None

        sky, food = await asyncio.gather(weather(), stop())
        result: dict[str, Any] = {"mode": "trip", "destination": status["destination"],
                                  "remaining_km": status["remaining_km"], "eta_minutes": status["eta_minutes"]}
        card = None
        if sky:
            result["weather_there"] = {k: sky[k] for k in ("now_c", "sky", "rain_chance")}
        if food:
            hit = food[0]
            name = hit.place.name.split(" | ")[0].strip() or hit.place.name     # "Chulha Chauki | Kalyan Nagar"
            result["stop_on_the_way"] = {"place_id": hit.place.id, "name": speakable(name),
                                         "km_ahead": hit.km_ahead, "rating": hit.place.rating}
            card = PlaceCard(place_id=hit.place.id, name=name, lat=hit.place.location[0],
                             lng=hit.place.location[1], rating=hit.place.rating, area=hit.place.address,
                             open_now=hit.place.open_now, km=hit.km_ahead)
        result["note"] = ("Give it as a short, confident mission briefing in two or three sentences: where and how "
                          "long, the weather there" + (", and offer the stop." if food else ". No stop was found: "
                          "don't suggest one.") + " Nothing about fuel: you can't see the car's.")
        weather_line = None
        if sky:
            weather_line = " · ".join(x for x in (f"{sky['now_c']}°C", sky["sky_en"],
                                                  f"{sky['rain_chance']}% rain" if sky["rain_chance"] else "") if x)
        brief = Briefing(destination=status["destination"], km=status["remaining_km"], eta_minutes=status["eta_minutes"],
                         weather=weather_line, stop=card)
        return ToolOutcome(result, navigate=navigate, mode=Mode.TRIP, brief=brief)
