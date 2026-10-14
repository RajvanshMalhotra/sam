"""The town the car is in, worked out on our server: Evon needs a place name for web searches ("tourist
places near Thanesar"), and the car's position is never sent anywhere to get one.

Data: Indian towns over 5,000 people from GeoNames (CC BY 4.0), built by scripts/build_towns.py.
"""
import math
from functools import lru_cache
from pathlib import Path

_FILE = Path(__file__).parent / "data" / "towns_in.tsv"
MAX_KM = 40  # further than this from any town, a name would mislead more than help


@lru_cache(maxsize=1)
def _towns() -> list[tuple[str, float, float]]:
    towns = []
    for line in _FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        name, district, state, lat, lng, _ = line.split("\t")
        parts = [name, f"{district} district" if district and district != name else "", state if state != name else ""]
        towns.append((", ".join(p for p in parts if p), float(lat), float(lng)))
    return towns


@lru_cache(maxsize=256)
def _nearest(lat: float, lng: float) -> str | None:
    scale = math.cos(math.radians(lat))
    best, best_d2 = None, (MAX_KM / 111.0) ** 2
    for label, t_lat, t_lng in _towns():              # bigger towns first: they win exact ties
        d2 = (t_lat - lat) ** 2 + ((t_lng - lng) * scale) ** 2
        if d2 < best_d2:
            best, best_d2 = label, d2
    return best


def nearest_town(lat: float, lng: float) -> str | None:
    """'Thanesar, Kurukshetra district, Haryana', or None far from any town."""
    return _nearest(round(lat, 2), round(lng, 2))   # ~1 km cells, so a moving car mostly hits the cache


@lru_cache(maxsize=1)
def _by_name() -> dict[str, list[tuple[str, float, float]]]:
    names: dict[str, list[tuple[str, float, float]]] = {}
    for line in _FILE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            name, _, _, lat, lng, _ = line.split("\t")
            names.setdefault(name.casefold(), []).append((name, float(lat), float(lng)))   # biggest first
    return names


def town_named(text: str, near: tuple[float, float] | None = None) -> tuple[str, float, float] | None:
    """A destination that is just a town's name ("karnal") goes to that town: the first Maps hit for it can be a
    business named after it ("SGO - Karnal"). The biggest town of that name within 800 km of the car, else the biggest."""
    found = _by_name().get(" ".join(text.split()).casefold())
    if not found:
        return None
    if near:
        scale = math.cos(math.radians(near[0]))
        close = [t for t in found if math.hypot(t[1] - near[0], (t[2] - near[1]) * scale) * 111 <= 800]
        if close:
            return close[0]
    return found[0]
