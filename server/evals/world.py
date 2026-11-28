"""A small stand-in for Maps and the web, so conversations run through Sam's real code without spending quota.

Places sit at their real coordinates; a search matches a place's name or its kind words and is filtered by distance
like Maps. Routes between towns on NH44 follow the highway, so "along the route" finds the dhabas on it. A web
search answers only the topics below; anything else comes back empty, which is how we see whether Sam owns up."""
import math
import re
from dataclasses import dataclass

from sam.geo import haversine_m
from sam.google_places import Place
from sam.google_routes import Route, RouteNotFound
from sam.towns import town_named


@dataclass(frozen=True)
class P:
    name: str
    kinds: str          # words a search can match: "cafe coffee"
    lat: float
    lng: float
    rating: float
    open_now: bool | None = True
    area: str = ""
    hours: tuple[int, int] | None = None   # opening hours (from, to), local; None: as open_now says, at any hour


PLACES = [
    # Delhi: cafes
    P("Cafe Sandoz - L Block, CP", "cafe coffee restaurant", 28.6332, 77.2196, 4.8, area="Connaught Place, New Delhi"),
    P("Big Chill Cafe", "cafe dessert restaurant italian", 28.6003, 77.2275, 4.5, area="Khan Market, New Delhi"),
    P("Big Chill Cafe", "cafe dessert restaurant italian", 28.5422, 77.1560, 4.4, area="DLF Promenade, Vasant Kunj"),
    P("Blue Tokai Coffee Roasters", "cafe coffee", 28.5236, 77.1972, 4.5, area="Champa Gali, Saket"),
    P("Perch Wine & Coffee Bar", "cafe coffee bar", 28.6000, 77.2268, 4.4, area="Khan Market, New Delhi"),
    P("Diggin", "cafe restaurant italian", 28.5945, 77.1895, 4.3, area="Anand Lok, Chanakyapuri"),
    P("Cafe Lota", "cafe restaurant", 28.6133, 77.2440, 4.5, False, "National Crafts Museum, Pragati Maidan"),
    P("Kunzum Travel Cafe", "cafe coffee", 28.5535, 77.1945, 4.4, area="Hauz Khas Village"),
    P("Indian Coffee House", "cafe coffee", 28.6328, 77.2190, 4.0, area="Mohan Singh Place, Connaught Place"),
    P("Starbucks", "cafe coffee", 28.6310, 77.2197, 4.2, area="Connaught Place, New Delhi"),
    P("Triveni Terrace Cafe", "cafe coffee", 28.6236, 77.2335, 4.4, area="Mandi House, New Delhi"),
    # Delhi: food, stay, temples, road needs
    P("Le Petit Chef - Shangri-La Eros New Delhi", "restaurant french fine dining food", 28.6250, 77.2160, 4.7,
      area="19 Ashoka Road, Connaught Place"),
    P("Cafe Lota French Bistro", "restaurant french cafe food", 28.5500, 77.2050, 4.2, area="Hauz Khas"),
    P("Karim's", "restaurant mughlai nonveg meat food", 28.6490, 77.2335, 4.3, area="Jama Masjid, Old Delhi"),
    P("Saravana Bhavan", "restaurant south indian pure veg vegetarian food", 28.6315, 77.2205, 4.3, False, "Janpath, CP"),
    P("Haldiram's", "restaurant pure veg vegetarian snacks sweets food", 28.6305, 77.2178, 4.2, area="Connaught Place"),
    P("Domino's Pizza", "pizza restaurant food", 28.6322, 77.2172, 4.0, area="Connaught Place"),
    P("Bikanervala", "restaurant pure veg vegetarian sweets food", 28.6519, 77.1909, 4.2, area="Karol Bagh"),
    P("The Imperial", "hotel stay luxury", 28.6253, 77.2180, 4.6, area="Janpath, New Delhi"),
    P("Taj Palace", "hotel stay luxury", 28.5960, 77.1700, 4.7, area="Diplomatic Enclave, Chanakyapuri"),
    P("Bloomrooms @ Janpath", "hotel stay budget", 28.6240, 77.2190, 4.1, area="Janpath, New Delhi"),
    P("Hotel Prince Palace", "hotel stay budget", 28.6430, 77.2130, 3.5, area="Main Bazar, Paharganj"),
    P("Gurudwara Bangla Sahib", "gurudwara temple religious", 28.6264, 77.2091, 4.8, area="Connaught Place"),
    P("Hanuman Mandir", "temple mandir hindu", 28.6297, 77.2140, 4.6, area="Baba Kharak Singh Marg, CP"),
    P("Swaminarayan Akshardham", "temple mandir hindu tourist attraction", 28.6127, 77.2773, 4.7, area="Noida Mor"),
    P("Lotus Temple", "temple tourist attraction", 28.5535, 77.2588, 4.5, area="Kalkaji"),
    P("India Gate", "tourist attraction monument sights", 28.6129, 77.2295, 4.6, area="Rajpath, New Delhi"),
    P("Lodhi Garden", "park garden nature sights", 28.5933, 77.2197, 4.6, area="Lodhi Road"),
    P("Kake Da Hotel", "dhaba restaurant punjabi nonveg meat food late night", 28.6335, 77.2215, 4.3, area="Connaught Place"),
    P("Pandara Road Dhaba", "dhaba restaurant punjabi food", 28.6050, 77.2290, 4.1, area="Pandara Road"),
    P("Indian Oil Petrol Pump", "petrol pump fuel gas station", 28.6290, 77.2240, 4.1, area="Barakhamba Road"),
    P("HP Petrol Pump", "petrol pump fuel gas station", 28.6500, 77.1880, 4.0, area="Karol Bagh"),
    P("Indira Gandhi International Airport T3", "airport", 28.5562, 77.1000, 4.4, area="New Delhi"),
    P("Adventure Island", "amusement park adventure thrilling rides fun", 28.7230, 77.1110, 4.2, area="Rohini, Delhi",
      hours=(10, 20)),
    P("Thrill Zone Karting", "go_karting_venue go karting adventure fun racing", 28.5450, 77.2560, 4.3,
      area="Okhla, New Delhi", hours=(11, 22)),
    # Delhi after dark: a thrill at 3 am is a ruin, a haunted gate or a night drive, not a theme park (2026-11-10)
    P("Malcha Mahal", "historical_landmark tourist_attraction haunted ruins spooky thrilling night adventure palace", 28.5986, 77.1700, 4.1,
      area="Ridge forest, Chanakyapuri, New Delhi"),
    P("Khooni Darwaza", "historical_landmark tourist_attraction haunted gate spooky thrilling night monument", 28.6375, 77.2390, 4.0,
      area="Bahadur Shah Zafar Marg, New Delhi"),
    P("Amrik Sukhdev Dhaba, Murthal", "dhaba night drive food parathas 24 hours", 29.0263, 77.0620, 4.3,
      area="GT Road, Murthal, 50 km north"),
    P("Smaaash", "gaming arcade bowling fun", 28.6328, 77.2205, 4.1, area="Connaught Place"),
    P("Haldiram's", "restaurant pure veg vegetarian snacks sweets food late night", 28.5680, 77.2430, 4.1, area="Lajpat Nagar"),
    P("Sir Ganga Ram Hospital", "hospital emergency", 28.6380, 77.1890, 4.1, area="Rajinder Nagar"),
    # Vrindavan
    P("Nidhivan Sarovar Portico", "hotel stay", 27.5810, 77.6830, 4.4, area="Chhatikara Road, Vrindavan"),
    P("MVT Guesthouse", "hotel stay guest house", 27.5720, 77.6750, 4.3, area="Raman Reti, Vrindavan"),
    P("Hotel Basera Brij Bhoomi", "hotel stay budget", 27.5660, 77.6870, 4.1, area="Parikrama Marg, Vrindavan"),
    P("Banke Bihari Temple", "temple mandir hindu", 27.5806, 77.7006, 4.7, area="Bihari Pura, Vrindavan"),
    P("Prem Mandir", "temple mandir hindu tourist attraction", 27.5716, 77.6719, 4.8, area="Raman Reti, Vrindavan"),
    P("ISKCON Vrindavan", "temple mandir hindu", 27.5721, 77.6766, 4.7, area="Raman Reti, Vrindavan"),
    P("Govinda's Restaurant", "restaurant pure veg vegetarian food", 27.5722, 77.6762, 4.4, area="ISKCON, Vrindavan"),
    P("Brijwasi Mithai Wala", "sweets pure veg vegetarian food", 27.5800, 77.6990, 4.2, area="Vrindavan"),
    P("Shri Radha Govind Guest House", "hotel stay guest house budget", 27.5800, 77.6995, 4.0,
      area="Near Banke Bihari Temple, Vrindavan"),
    # Udaipur
    P("City Palace", "tourist attraction sights palace museum", 24.5764, 73.6835, 4.6, area="Old City, Udaipur"),
    P("Lake Pichola", "lake tourist attraction sights sunset boat", 24.5720, 73.6790, 4.6, area="Udaipur"),
    P("Sajjangarh Monsoon Palace", "tourist attraction sights sunset fort palace", 24.5936, 73.6550, 4.4,
      area="Udaipur"),
    P("Bagore Ki Haveli", "tourist attraction sights museum dance show", 24.5800, 73.6830, 4.5, area="Gangaur Ghat"),
    P("Fateh Sagar Lake", "lake tourist attraction sights", 24.6030, 73.6750, 4.5, area="Udaipur"),
    P("Ambrai Restaurant", "restaurant lake view food dinner", 24.5780, 73.6800, 4.4, area="Hanuman Ghat, Udaipur"),
    P("Natraj Dining Hall", "restaurant thali rajasthani pure veg vegetarian food", 24.5850, 73.7040, 4.3,
      area="Bapu Bazaar, Udaipur"),
    P("Upre by 1559 AD", "restaurant rooftop lake view food", 24.5770, 73.6820, 4.4, area="Lake Pichola Hotel"),
    P("Hotel Lakend", "hotel stay 4 star lake view", 24.6000, 73.6760, 4.3, area="Fateh Sagar, Udaipur"),
    P("Trident Udaipur", "hotel stay 5 star luxury lake view", 24.5900, 73.6600, 4.6, area="Haridasji Ki Magri"),
    P("Jagat Niwas Palace", "hotel stay heritage lake view", 24.5790, 73.6820, 4.3, area="Lal Ghat, Udaipur"),
    P("Zostel Udaipur", "hotel stay hostel budget", 24.5795, 73.6840, 4.4, area="Gangaur Ghat, Udaipur"),
    # Kurukshetra (Thanesar)
    P("Brahma Sarovar", "tourist attraction lake sights peaceful", 29.9600, 76.8300, 4.6, area="Thanesar"),
    P("Jyotisar", "tourist attraction sights temple", 29.9780, 76.7720, 4.6, area="Jyotisar, Kurukshetra"),
    P("Kalpana Chawla Planetarium", "planetarium tourist attraction kids", 29.9640, 76.8350, 4.5, area="Kurukshetra"),
    P("Sri Krishna Museum", "museum tourist attraction", 29.9620, 76.8370, 4.5, area="Kurukshetra"),
    P("Bhadrakali Shaktipeeth", "temple mandir hindu", 29.9750, 76.8320, 4.6, area="Thanesar"),
    P("Sthaneshwar Mahadev Mandir", "temple mandir hindu", 29.9790, 76.8240, 4.6, area="Thanesar"),
    P("Fun City Water Park", "amusement park water park kids", 30.0120, 76.8930, 4.0, area="Pipli"),
    P("Sector 13 Children's Park", "park kids playground", 29.9580, 76.8440, 4.1, area="Sector 13, Kurukshetra"),
    P("Shree Vaishno Bhojnalaya", "restaurant pure veg vegetarian dhaba food", 29.9690, 76.8520, 4.4, area="Thanesar"),
    P("Punjabi Tadka Dhaba", "dhaba restaurant nonveg meat food", 29.9660, 76.8610, 4.3, area="Pehowa Road"),
    P("Domino's Pizza", "pizza restaurant food", 29.9700, 76.8580, 4.0, area="Sector 17, Kurukshetra"),
    P("La Pino'z Pizza", "pizza restaurant food", 29.9710, 76.8560, 4.1, area="Sector 17, Kurukshetra"),
    P("Cafe Coffee Day", "cafe coffee", 29.9695, 76.8540, 3.9, area="Sector 17, Kurukshetra"),
    P("Hotel Saffron", "hotel stay", 29.9720, 76.8600, 4.2, area="Kurukshetra"),
    P("LNJP Hospital", "hospital emergency", 29.9730, 76.8500, 3.8, area="Kurukshetra"),
    # NH44, Delhi to Chandigarh
    P("Amrik Sukhdev Dhaba", "dhaba restaurant food parathas washroom", 29.0270, 77.0755, 4.3, area="Murthal, NH44"),
    P("Gulshan Dhaba", "dhaba restaurant food parathas washroom", 29.0300, 77.0740, 4.2, area="Murthal, NH44"),
    P("Bharat Petroleum Alipur", "petrol pump fuel gas station washroom", 28.7950, 77.1350, 4.0, area="Alipur, NH44"),
    P("Indian Oil Petrol Pump Kundli", "petrol pump fuel gas station washroom", 28.8800, 77.1100, 4.1, area="Kundli, NH44"),
    P("Jhilmil Dhaba", "dhaba restaurant food parathas washroom", 28.8600, 77.1050, 4.1, area="Kundli, NH44"),
    P("HP Petrol Pump Samalkha", "petrol pump fuel gas station washroom", 29.2400, 77.0100, 4.0, area="Samalkha, NH44"),
    P("Mannat Dhaba", "dhaba restaurant food washroom", 29.4200, 76.9700, 4.4, area="Panipat, NH44"),
    P("Haveli", "restaurant dhaba food washroom", 29.7300, 76.9800, 4.4, area="Karnal, NH44"),
    P("Indian Oil Petrol Pump Gharaunda", "petrol pump fuel gas station washroom", 29.5400, 76.9700, 4.0,
      area="Gharaunda, NH44"),
    P("Prem Hospital", "hospital emergency", 29.3900, 76.9700, 4.0, area="Panipat"),
    P("Starbucks", "cafe coffee", 29.6900, 76.9900, 4.2, area="Karnal, NH44"),
    # Chandigarh
    P("JW Marriott Chandigarh", "hotel stay luxury", 30.7270, 76.7680, 4.6, area="Sector 35, Chandigarh"),
    P("Hotel Mountview", "hotel stay", 30.7460, 76.7770, 4.4, area="Sector 10, Chandigarh"),
    P("Rock Garden", "tourist attraction sights garden", 30.7525, 76.8101, 4.5, area="Sector 1, Chandigarh"),
    P("Sukhna Lake", "lake tourist attraction sights sunset", 30.7421, 76.8188, 4.6, area="Chandigarh"),
]

# areas and towns, so a search "near Khan Market" can find where that is, as Maps would
LOCALITIES = {"khan market": (28.6003, 77.2270), "connaught place": (28.6315, 77.2167), "cp": (28.6315, 77.2167),
              "hauz khas": (28.5494, 77.2001), "karol bagh": (28.6519, 77.1909), "chanakyapuri": (28.5960, 77.1880),
              "vasant kunj": (28.5418, 77.1555), "paharganj": (28.6430, 77.2130), "delhi": (28.6315, 77.2167),
              "new delhi": (28.6315, 77.2167), "old delhi": (28.6560, 77.2300), "kurukshetra": (29.9695, 76.8783),
              "thanesar": (29.9695, 76.8783), "pipli": (30.0120, 76.8930), "vrindavan": (27.5650, 77.6593),
              "mathura": (27.4924, 77.6737), "murthal": (29.0270, 77.0750), "panipat": (29.3909, 76.9635),
              "karnal": (29.6857, 76.9905), "ambala": (30.3782, 76.7767), "chandigarh": (30.7333, 76.7794),
              "shimla": (31.1048, 77.1734), "udaipur": (24.5854, 73.7125), "sonipat": (28.9931, 77.0151), "haryana": (29.0588, 76.0856)}


# NH44 from Connaught Place to Chandigarh, through Murthal, Panipat, Karnal, Pipli and Ambala
NH44 = [(28.6315, 77.2167), (28.7400, 77.1500), (28.8500, 77.0900), (29.0280, 77.0750), (29.2400, 77.0100),
        (29.3900, 76.9700), (29.5400, 76.9700), (29.6900, 76.9900), (29.8500, 76.9300), (30.0000, 76.8900),
        (30.1500, 76.8600), (30.3800, 76.7800), (30.5500, 76.7900), (30.7333, 76.7794)]

ALIASES = {"washroom": "washroom", "toilet": "washroom", "restroom": "washroom", "bathroom": "washroom",
           "fuel": "fuel", "petrol": "petrol", "diesel": "fuel", "cng": "fuel", "gas": "fuel", "mandir": "temple",
           "coffee": "coffee", "cafes": "cafe", "café": "cafe", "dhabas": "dhaba", "hotels": "hotel",
           "temples": "temple", "veg": "vegetarian", "pizzas": "pizza", "food": "food", "khana": "food",
           "restaurants": "restaurant", "visit": "sights", "sightseeing": "sights",
           "attractions": "sights", "attraction": "sights", "kids": "kids", "children": "kids", "museums": "museum",
           "stay": "stay", "guesthouse": "guest", "lodge": "hotel", "eat": "food", "lunch": "food",
           "dinner": "food", "breakfast": "food", "medical": "hospital", "doctor": "hospital", "atm": "atm"}
STOP = {"good", "best", "nice", "top", "near", "me", "the", "a", "in", "on", "of", "to", "and", "or", "some", "for",
        "along", "route", "way", "highway", "nearby", "around", "here", "open", "now", "cheap", "famous", "popular",
        "rated", "highly", "places", "place", "shop", "spot", "spots", "great", "with"}


def _words(text: str) -> list[str]:
    return [ALIASES.get(w, w) for w in re.findall(r"[a-z0-9']+", text.casefold().replace("é", "e"))]


def _matches(p: P, query: str) -> float:
    """How well a place fits a text search: its name said outright wins, then its kind words."""
    q = " ".join(_words(query))
    name = " ".join(_words(p.name))
    if len(name) >= 4 and (name in q or (len(q) >= 5 and q in name)):
        return 3.0
    kinds = set(_words(p.kinds))
    want = [w for w in q.split() if w not in STOP]
    hits = sum(w in kinds or (w.endswith("s") and w[:-1] in kinds) for w in want)
    return hits / len(want) if want and hits else 0.0


def _place(p: P, i: int, now=None) -> Place:
    """now: the conversation's clock (conversations run side by side, so it is each search's own)."""
    types = tuple(w.replace(" ", "_") for w in p.kinds.split()[:3])
    open_now = p.open_now
    if p.hours and now is not None:
        open_now = p.hours[0] <= now().hour < p.hours[1]
    return Place(f"w{i}", p.name, (p.lat, p.lng), p.rating, open_now, p.area, types)


class WorldPlaces:
    def __init__(self, now=None):
        self.queries: list[str] = []
        self._now = now

    async def search_near(self, query, center, radius_m=10_000, limit=10):
        self.queries.append(query)
        q = " ".join(_words(query)).removesuffix(" india")
        for name, point in LOCALITIES.items():
            if q in (name, f"{name} haryana", f"{name} delhi", f"{name} new delhi"):
                return [Place(f"loc-{name}", query.title(), point, None, None, query.title(), ("locality",))]
        scored = [(_matches(p, query), haversine_m(center, (p.lat, p.lng)), i, p) for i, p in enumerate(PLACES)]
        hits = [s for s in scored if s[0] > 0 and s[1] <= max(radius_m, 5_000) * 1.5]
        hits.sort(key=lambda s: (-s[0], s[1] / 1000 - s[3].rating * 3))   # name hits first, then near and well rated
        return [_place(p, i, self._now) for _, _, i, p in hits[:limit]]

    async def search_along(self, query, route_points, limit=10):
        self.queries.append(f"along: {query}")
        pts = route_points[::max(1, len(route_points) // 200)]
        out = []
        for i, p in enumerate(PLACES):
            if _matches(p, query) <= 0:
                continue
            near = [k for k, pt in enumerate(pts) if haversine_m(pt, (p.lat, p.lng)) <= 5_000]
            if near:
                out.append((near[0], i, p))
        out.sort()
        return [_place(p, i, self._now) for _, i, p in out[:limit]]


def _densify(points, step_m=1_000):
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        n = max(1, int(haversine_m(a, b) // step_m))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return out


def _nearest_idx(path, pt):
    d, i = min((haversine_m(p, pt), i) for i, p in enumerate(path))
    return i if d <= 20_000 else None


class WorldRoutes:
    def __init__(self):
        self.calls: list[str] = []

    async def compute(self, origin, destination, label):
        self.calls.append(label)
        i, j = _nearest_idx(NH44, origin), _nearest_idx(NH44, destination)
        if i is not None and j is not None and abs(i - j) >= 2:
            via = NH44[i:j + 1] if i < j else NH44[j:i + 1][::-1]
            path = [origin, *via[1:-1], destination]
        else:
            path = [origin, destination]
        if haversine_m(origin, destination) > 2_000_000:
            raise RouteNotFound(label)
        points = _densify(path)
        metres = int(sum(haversine_m(a, b) for a, b in zip(points, points[1:])) * 1.15)
        return Route(label, destination, metres, int(metres / 1000 / 55 * 3600), points)


STARTS = {"New Delhi": (28.6315, 77.2167), "Kurukshetra": (29.9695, 76.8783)}   # Connaught Place; Thanesar


def town_point(name: str) -> tuple[float, float]:
    if name in STARTS:
        return STARTS[name]
    found = town_named(name)
    if not found:
        raise KeyError(name)
    return found[1], found[2]


# web answers: (all of these words, one of these words) → results
WEB = [
    # one page with both: haunted spots and daytime adventure, so the hour has to choose (2026-11-10)
    (("delhi",), ("thrill", "adventur", "haunt", "spooky", "exciting", "fun"), [
        {"title": "Most haunted places in Delhi you can visit at night", "snippet": "Malcha Mahal, an abandoned royal "
         "hunting lodge deep in the Ridge forest; Khooni Darwaza, the 'bloody gate' where princes were shot."},
        {"title": "Adventure activities in Delhi NCR", "snippet": "Go-karting at Thrill Zone Karting (11 am to 10 pm); "
         "rides and roller coasters at Adventure Island, Rohini (10 am to 8 pm)."}]),
    (("weather",), ("shimla",), [{"title": "Shimla weather tomorrow", "snippet": "Shimla tomorrow: 9°C to 17°C, light rain "
                                  "after 2 pm, 80% chance. Carry a jacket; roads to Kufri may be slippery."}]),
    (("weather",), ("delhi",), [{"title": "Delhi weather today", "snippet": "New Delhi: 31°C, hazy sunshine, AQI 212 "
                                 "(poor). Evening 24°C."}]),
    (("weather",), ("vrindavan", "mathura"), [{"title": "Mathura-Vrindavan weather", "snippet": "Vrindavan today: 33°C, "
                                                "clear; tomorrow 32°C, clear."}]),
    ((), ("score", "cricket", "match", "ind vs", "india vs"), [
        {"title": "India vs Australia, 3rd ODI live", "snippet": "India 287/6 (50 ov); Australia 201/4 (38.2 ov), need "
         "87 runs from 70 balls. Kohli 104, Head 76*.", "when": "today"}]),
    ((), ("petrol price", "petrol rate", "petrol ka rate", "petrol ka price", "fuel price", "diesel price"), [
        {"title": "Petrol and diesel prices today", "snippet": "Delhi: petrol ₹94.77/litre, diesel ₹87.67. Haryana "
         "(Karnal): petrol ₹95.20, diesel ₹88.05. Chandigarh: petrol ₹94.30."}]),
    ((), ("nidhivan", "sarovar portico"), [
        {"title": "Nidhivan Sarovar Portico, Vrindavan – deals", "snippet": "Superior room from ₹4,200/night on "
         "MakeMyTrip, ₹3,950 on Booking.com, ₹4,100 on Goibibo. Free cancellation till 24 h before."}]),
    ((), ("mvt", "guesthouse"), [
        {"title": "MVT Guesthouse Vrindavan", "snippet": "Rooms ₹2,800–3,500/night, book on mvtindia.com or Agoda "
         "(₹2,950). Pure veg restaurant inside."}]),
    ((), ("basera", "brij bhoomi"), [
        {"title": "Hotel Basera Brij Bhoomi", "snippet": "Double room ₹1,900 on Goibibo, ₹2,100 on MakeMyTrip."}]),
    (("vrindavan",), ("hotel", "stay", "price", "booking", "room"), [
        {"title": "Best hotels in Vrindavan with prices", "snippet": "Nidhivan Sarovar Portico from ₹3,950; MVT "
         "Guesthouse from ₹2,800; Hotel Basera Brij Bhoomi from ₹1,900 per night."}]),
    (("imperial",), (), [{"title": "The Imperial New Delhi – rates", "snippet": "Rooms from ₹21,500/night on the "
                          "hotel's site; ₹22,300 on Booking.com."}]),
    (("udaipur",), ("plan", "itinerary", "things to do", "visit", "days", "trip", "sightseeing", "places", "attractions"), [
        {"title": "2 days in Udaipur", "snippet": "Day 1: City Palace and Jagdish Temple in the morning, boat ride on "
         "Lake Pichola at sunset, Bagore Ki Haveli dance show at 7 pm. Day 2: Fateh Sagar, Saheliyon ki Bari, sunset at "
         "Sajjangarh. Eat at Ambrai (lake view) and Natraj (Rajasthani thali)."}]),
    (("udaipur",), ("food", "eat", "restaurant", "thali", "dinner"), [
        {"title": "Where to eat in Udaipur", "snippet": "Ambrai for dinner by the lake, Natraj Dining Hall for an "
         "unlimited Rajasthani thali (₹350), Upre for rooftop views."}]),
    (("udaipur",), ("hotel", "stay", "price", "rate", "booking", "star", "room"), [
        {"title": "Udaipur hotels: prices this weekend", "snippet": "Hotel Lakend (4-star, Fateh Sagar) from ₹7,800 "
         "a night; Trident (5-star) from ₹14,500; Jagat Niwas Palace (heritage, lakeside) ₹5,200; Zostel ₹900 a bed."}]),
    (("vrindavan",), ("near temple", "banke bihari", "near mandir", "temples"), [
        {"title": "Hotels near Banke Bihari Temple", "snippet": "Shri Radha Govind Guest House (300 m, ₹1,800); "
         "Nidhivan Sarovar Portico (2 km, ₹3,950); MVT Guesthouse near ISKCON (₹2,800)."}]),
    (("song",), ("brown monday", "brown munde"), [
        {"title": "Christian Brown Sings 'Wildest Dreams' on American Idol", "snippet": ""},
        {"title": "Brown Munde - song and lyrics by AP Dhillon, Gurinder Gill, Shinda Kahlon | Spotify", "snippet": ""}]),
    ((), ("taj mahal",), [{"title": "Taj Mahal timings", "snippet": "Open sunrise to sunset, closed on Fridays. "
                           "Tickets ₹50 for Indians, ₹1,100 for foreigners. Night viewing on full-moon nights."}]),
    ((), ("banke bihari",), [{"title": "Banke Bihari Temple darshan timings", "snippet": "Summer: 7:45 am–12 pm and "
                              "5:30–9:30 pm; winter: 8:45 am–1 pm and 4:30–8:30 pm. Very crowded on weekends."}]),
    (("delhi",), ("cafe", "cafes", "coffee"), [
        {"title": "Best cafes in Delhi (2026)", "snippet": "Cafe Lota, Diggin, Big Chill (Khan Market), Blue Tokai "
         "Champa Gali, Perch, Kunzum Travel Cafe and Triveni Terrace Cafe top most lists."}]),
    ((), ("traffic", "jam"), [{"title": "NH44 traffic update", "snippet": "Slow traffic near Murthal flyover and "
                               "Panipat toll; 15–20 min delay towards Chandigarh this evening."}]),
    ((), ("toll",), [{"title": "Delhi–Chandigarh tolls", "snippet": "Panipat toll ₹160 and "
                      "Gharaunda toll ₹165 one way for cars; about ₹325 in all."}]),
]


class WorldWeb:
    def __init__(self):
        self.queries: list[str] = []

    async def search(self, query: str) -> dict:
        self.queries.append(query)
        q = query.casefold()
        for need, any_of, results in WEB:
            if all(w in q for w in need) and (not any_of or any(w in q for w in any_of)):
                return {"results": results}
        return {"results": []}



class WorldInstamart:
    """Swiggy Instamart as its MCP server answers: a home address, a few packs, cash on delivery. Never orders."""
    PACKS = {"doodh": ("Amul Taaza Milk", "1 l", "68"), "milk": ("Amul Taaza Milk", "1 l", "68"),
             "bread": ("Harvest Gold Bread", "400 g", "50"), "maggi": ("Maggi Masala Noodles", "4 x 70 g", "60"),
             "ande": ("Farm Eggs", "6 pcs", "54"), "egg": ("Farm Eggs", "6 pcs", "54"),
             "paneer": ("Mother Dairy Fresh Paneer", "200 g", "100")}
    USUAL = [("English Oven Brown Bread", "400 g", "55"), ("Mother Dairy Fresh Paneer", "200 g", "100")]

    def __init__(self):
        self.cart: list[tuple[str, str, str]] = []
        self.orders = 0

    async def tool(self, url, name, arguments):
        if name == "get_addresses":
            return {"addresses": [{"id": "home", "addressLine": "A-12, Lajpat Nagar, New Delhi", "addressCategory": "Home"}]}
        if name == "search_products":
            q = arguments["query"].casefold()
            hit = next((v for k, v in self.PACKS.items() if k in q), None)
            if not hit:
                return {"products": []}
            return {"products": [{"displayName": hit[0], "inStock": True, "isAvail": True, "variations": [
                {"spinId": hit[0], "skuId": hit[1], "isInStockAndAvailable": True}]}]}
        if name == "your_go_to_items":
            return {"products": [{"displayName": u[0], "inStock": True, "isAvail": True, "variations": [
                {"spinId": u[0], "skuId": u[1], "isInStockAndAvailable": True, "quantityDescription": u[1],
                 "price": {"offerPrice": int(u[2])}}]} for u in self.USUAL]}
        if name == "update_cart":
            names = {v[0]: v for v in [*self.PACKS.values(), *self.USUAL]}
            self.cart = [names[i["spinId"]] for i in arguments["items"]]
            return {}
        if name == "get_cart":
            total = sum(int(c[2]) for c in self.cart) + 25
            return {"items": [{"itemName": c[0], "itemVariant": c[1], "quantity": 1, "discountedFinalPrice": c[2]}
                              for c in self.cart], "billBreakdown": {"toPay": {"value": f"₹{total}"}}}
        if name == "get_payment_options":
            return {"cod": {"available": True, "id": "COD"}}
        if name == "checkout":
            self.orders += 1
            return {"orderId": f"IM{self.orders}", "status": "CONFIRMED", "paymentMethod": "COD"}
        return {}
