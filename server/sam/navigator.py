import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from sam.geo import (
    LatLng, cumulative_m, distance_along_m, haversine_m, nearest_index, slice_ahead,
)
from sam.google_places import CATEGORY_QUERIES, Place, PlacesClient
from sam.google_routes import Route, RouteNotFound, RoutesClient
from sam.towns import town_named

log = logging.getLogger(__name__)

PREFETCH_CATEGORIES = ("fuel", "food", "coffee", "washroom")
REFRESH_AFTER_M = 20_000
DEFAULT_SPEED_KMH = 40.0
ARRIVED_WITHIN_M = 2000
PARKED_AFTER_S = 600     # stopped this long (a signal or a jam is shorter): parked, wherever it is


class NoGpsFix(Exception):
    pass


class NoRoute(Exception):
    pass


class UnknownPlace(KeyError):
    pass


@dataclass(frozen=True)
class PlaceAhead:
    place: Place
    km_ahead: float
    minutes: int


class Navigator:
    def __init__(self, routes: RoutesClient, places: PlacesClient, corridor_km: float = 50.0,
                 clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._stopped_since: float | None = None
        self._routes = routes
        self._places = places
        self._corridor_m = corridor_km * 1000
        self.route: Route | None = None
        self.position: LatLng | None = None
        self.speed_kmh = 0.0
        self.stops: list[Place] = []
        self._cum: list[float] = []
        self._cache: dict[str, tuple[float, list[Place]]] = {}  # category → (route metre mark at fetch, places)
        self._known: dict[str, Place] = {}
        self._generation = 0  # bumps on every start(); a slower, older start() never overwrites a newer route

    @property
    def arrived(self) -> bool:
        """At the destination and stopped: the old route no longer says where "aage" is."""
        if self.route is None or self.position is None:
            return False
        return self._cum[-1] - self._cum[self._route_idx()] <= ARRIVED_WITHIN_M and self.speed_kmh < 5

    @property
    def parked_minutes(self) -> int | None:
        """Minutes stopped, once that is long enough to be parked; None while moving or only briefly stopped."""
        if self._stopped_since is None or self._clock() - self._stopped_since < PARKED_AFTER_S:
            return None
        return int((self._clock() - self._stopped_since) // 60)

    @property
    def progress_km(self) -> float:
        """How far along the route the car is."""
        return self._cum[self._route_idx()] / 1000 if self.route and self.position else 0.0

    def update_position(self, pos: LatLng, speed_kmh: float) -> None:
        self.position = pos
        self.speed_kmh = speed_kmh
        if speed_kmh >= 5:
            self._stopped_since = None
        elif self._stopped_since is None:
            self._stopped_since = self._clock()

    def _require_position(self) -> LatLng:
        if self.position is None:
            raise NoGpsFix()
        return self.position

    async def find_near(self, query: str, radius_km: float = 60, limit: int = 8,
                        center: LatLng | None = None) -> list[tuple[Place, float]]:
        """Places around the car (or around `center`): Maps' own relevance order, with straight-line km from there."""
        pos = center or self._require_position()
        found = await self._places.search_near(query, pos, radius_m=radius_km * 1000, limit=limit)
        out = [(p, round(haversine_m(pos, p.location) / 1000, 1)) for p in found]
        for p, _ in out:
            self._known[p.id] = p                              # so "wahin chalo" can go there by place_id
        return [(p, km) for p, km in out if km <= radius_km]   # the radius only biases Maps; this enforces it

    async def start_at(self, place: Place) -> Route:
        """A route to a place Sam already found ("wahin chalo")."""
        origin = self._require_position()
        self._generation += 1
        generation = self._generation
        route = replace(await self._routes.compute(origin, place.location, place.name), address=place.address)
        return self._use(route, generation)

    async def start(self, destination_text: str) -> Route:
        """Resolve the spoken destination to a real place first, so Sam can name where it's going."""
        origin = self._require_position()
        self._generation += 1
        generation = self._generation
        if town := town_named(destination_text, origin):
            route = await self._routes.compute(origin, (town[1], town[2]), town[0])
        else:
            matches = await self._places.search_near(destination_text, origin, radius_m=50_000, limit=1)
            if not matches:
                raise RouteNotFound(destination_text)
            place = matches[0]
            route = replace(await self._routes.compute(origin, place.location, place.name), address=place.address)
        return self._use(route, generation)

    def _use(self, route: Route, generation: int) -> Route:
        if generation != self._generation:      # a newer start() won: this route is only reported
            return route
        self.route = route
        self._cum = cumulative_m(route.points)
        self._cache.clear()
        self.stops.clear()
        return route

    def _route_idx(self) -> int:
        return nearest_index(self.route.points, self._require_position())

    def _avg_speed_kmh(self) -> float:
        if self.route and self.route.duration_s > 0:
            return max(20.0, self.route.distance_m / self.route.duration_s * 3.6)
        return DEFAULT_SPEED_KMH

    async def prefetch(self) -> None:
        results = await asyncio.gather(*(self._fetch(c) for c in PREFETCH_CATEGORIES), return_exceptions=True)
        for category, result in zip(PREFETCH_CATEGORIES, results):
            if isinstance(result, Exception):
                log.warning("prefetch %s failed: %s", category, result)

    async def _fetch(self, category: str, query: str | None = None) -> list[Place]:
        pos = self._require_position()
        text = query or CATEGORY_QUERIES[category]
        if self.route:
            idx = self._route_idx()
            ahead = slice_ahead(self.route.points, self._cum, idx, self._corridor_m)
            places = await self._places.search_along(text, ahead)
            mark = self._cum[idx]
        else:
            places = await self._places.search_near(text, pos)
            mark = 0.0
        if query is None:
            self._cache[category] = (mark, places)
        for p in places:
            self._known[p.id] = p
        return places

    async def find_ahead(self, category: str, query: str | None = None, limit: int = 3) -> list[PlaceAhead]:
        self._require_position()
        cached = self._cache.get(category) if query is None else None
        if cached and self.route and self._cum[self._route_idx()] - cached[0] < REFRESH_AFTER_M:
            places = cached[1]
        else:
            places = await self._fetch(category, query)
        return self._rank(places, limit)

    async def find_on_route(self, name: str) -> list[PlaceAhead]:
        """What Maps finds for a name the user says ("Mannat dhaba"), anywhere on the rest of the route, not just
        the corridor, nearest first. Maps also returns other places when it has no match: the caller checks names."""
        if self.route is None:
            raise NoRoute()
        places = await self._places.search_along(name, self.route.points[self._route_idx():], limit=5)
        for p in places:
            self._known[p.id] = p
        return self._rank(places, 5)

    def _rank(self, places: list[Place], limit: int) -> list[PlaceAhead]:
        if self.route:
            idx = self._route_idx()
            scored = [(distance_along_m(self.route.points, self._cum, idx, p.location), p) for p in places]
            scored = [(d, p) for d, p in scored if d >= 0]
        else:
            pos = self._require_position()
            scored = [(haversine_m(pos, p.location), p) for p in places]
        scored.sort(key=lambda dp: dp[0])
        speed = self._avg_speed_kmh()
        return [
            PlaceAhead(place=p, km_ahead=round(d / 1000, 1), minutes=max(1, round(d / 1000 / speed * 60)))
            for d, p in scored[:limit]
        ]

    def known_places(self) -> list[Place]:
        """Every place Sam has found this trip: the only places a stop can count as a visit to."""
        return list(self._known.values())

    def place(self, place_id: str) -> Place:
        if place_id not in self._known:
            raise UnknownPlace(place_id)
        return self._known[place_id]

    def minutes_to(self, place_id: str) -> int | None:
        """Driving minutes to a place Sam has found, along the route if there is one; None once passed."""
        place = self.place(place_id)
        if self.route:
            d = distance_along_m(self.route.points, self._cum, self._route_idx(), place.location)
            if d < 0:
                return None
        else:
            d = haversine_m(self._require_position(), place.location)
        return round(d / 1000 / self._avg_speed_kmh() * 60)

    def add_stop(self, place_id: str) -> Place:
        if self.route is None:
            raise NoRoute()
        if place_id not in self._known:
            raise UnknownPlace(place_id)
        place = self._known[place_id]
        if place not in self.stops:
            self.stops.append(place)
        return place

    def status(self) -> dict:
        if self.route is None:
            raise NoRoute()
        remaining_m = self._cum[-1] - self._cum[self._route_idx()]
        return {
            "destination": self.route.label,
            "remaining_km": round(remaining_m / 1000),
            "eta_minutes": round(remaining_m / 1000 / self._avg_speed_kmh() * 60),
            "stops": [s.name for s in self.stops],
        }
