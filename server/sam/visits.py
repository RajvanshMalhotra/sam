"""Learning from what the driver does, not what they say: staying a while at a place Sam found is a visit.

A visit is remembered without anyone telling Sam ("Stopped at Suraj Dhaba on the way to Delhi"), and on
driving off Sam may ask once how it was. Only places Sam itself found this trip count, so a red light, a
jam or a stop at home never does.
"""
import time
from collections.abc import Callable, Iterable

from sam.geo import LatLng, haversine_m
from sam.google_places import Place

STOPPED_KMH = 3.0     # GPS drifts: a parked car still reports a few km/h
MOVING_KMH = 15.0     # clearly driving again, not shuffling in the car park
NEAR_M = 250.0        # car parks and service roads sit a little off the pin


def place_near(pos: LatLng, places: Iterable[Place]) -> Place | None:
    """The nearest place Sam found within a car park's reach of the car, if any."""
    near = [(haversine_m(pos, p.location), p) for p in places]
    near = [(d, p) for d, p in near if d <= NEAR_M]
    return min(near, key=lambda dp: dp[0])[1] if near else None


class VisitWatch:
    def __init__(self, dwell_s: float = 120.0, clock: Callable[[], float] = time.time):
        self._dwell, self._clock = dwell_s, clock
        self._stopped_since: float | None = None
        self._at: Place | None = None
        self._visited: set[str] = set()

    def update(self, pos: LatLng, speed_kmh: float, places: Iterable[Place]) -> tuple[str, Place] | None:
        """("arrived", place) once the car has stayed long enough; ("left", place) when it drives off."""
        if speed_kmh <= STOPPED_KMH:
            if self._stopped_since is None:
                self._stopped_since = self._clock()
            elif self._at is None and self._clock() - self._stopped_since >= self._dwell:
                at = place_near(pos, (p for p in places if p.id not in self._visited))
                if at:
                    self._at = at
                    self._visited.add(at.id)
                    return "arrived", self._at
            return None
        if speed_kmh >= MOVING_KMH:
            self._stopped_since = None
            if self._at is not None:
                place, self._at = self._at, None
                return "left", place
        return None
