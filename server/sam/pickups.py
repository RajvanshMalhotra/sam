"""Spotting a friend's pickup (v2 §7): a place the driver saved as someone's ("ye Priya ka ghar hai"), a short stop
there, then driving off. Sam asks once who joined; a yes switches to Trip mode and plays what the two of them played.

Saved places are kept per account in var/ (a name and a point, nothing else). Voice recognition of passengers comes
later, with their consent: until then the driver's yes is the only word on who is in the car.
"""
import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path

from sam.geo import LatLng, haversine_m

NEAR_M = 150.0          # a gate or a lane off the saved pin
MIN_STOP_S = 20.0       # long enough to get in...
MAX_STOP_S = 15 * 60    # ...not a visit or parking
STOPPED_KMH = 3.0
MOVING_KMH = 15.0


class Pickups:
    def __init__(self, folder: Path):
        self._folder = Path(folder)

    def _file(self, user_id: str) -> Path:
        return self._folder / (hashlib.sha256(user_id.encode()).hexdigest()[:32] + ".json")

    def all(self, user_id: str) -> dict[str, LatLng]:
        try:
            saved = json.loads(self._file(user_id).read_text())
        except (OSError, ValueError):
            return {}
        return {str(k): (float(v[0]), float(v[1])) for k, v in saved.items()} if isinstance(saved, dict) else {}

    def save(self, user_id: str, person: str, at: LatLng) -> str:
        person = " ".join(person.split())[:40]
        saved = {k: list(v) for k, v in self.all(user_id).items() if k.casefold() != person.casefold()}
        saved[person] = [round(at[0], 6), round(at[1], 6)]
        self._folder.mkdir(parents=True, exist_ok=True)
        self._file(user_id).write_text(json.dumps(saved, ensure_ascii=False))
        return person


class PickupWatch:
    """Fed every GPS fix: the person's name once the car has stopped briefly at their place and driven off."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._clock = clock
        self._stopped: tuple[str, float] | None = None   # (person, since) while stopped at a saved place
        self._done: set[str] = set()                       # one pickup per person per trip

    def update(self, pos: LatLng, speed_kmh: float, saved: dict[str, LatLng]) -> str | None:
        if speed_kmh <= STOPPED_KMH:
            if self._stopped is None:
                near = [(haversine_m(pos, at), who) for who, at in saved.items() if who not in self._done]
                near = [(d, who) for d, who in near if d <= NEAR_M]
                if near:
                    self._stopped = (min(near)[1], self._clock())
            return None
        if speed_kmh >= MOVING_KMH and self._stopped is not None:
            who, since = self._stopped
            self._stopped = None
            if MIN_STOP_S <= self._clock() - since <= MAX_STOP_S:
                self._done.add(who)
                return who
        return None
