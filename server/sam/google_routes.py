from dataclasses import dataclass

import httpx

from sam.geo import LatLng, decode_polyline

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
_FIELD_MASK = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline,routes.legs.endLocation"
# the turns, for the map on Sam's own screen: where each starts, how far it runs, and what to do there
_STEPS_MASK = ("routes.legs.steps.distanceMeters,routes.legs.steps.startLocation,"
               "routes.legs.steps.navigationInstruction")


class RouteNotFound(Exception):
    pass


@dataclass(frozen=True)
class Step:
    start: LatLng
    distance_m: int
    maneuver: str          # Google's: TURN_LEFT, RAMP_RIGHT, ROUNDABOUT_LEFT, STRAIGHT…
    instruction: str       # "Turn left onto Seneca St"


@dataclass(frozen=True)
class Route:
    label: str
    destination: LatLng
    distance_m: int
    duration_s: int
    points: list[LatLng]
    address: str | None = None
    steps: tuple[Step, ...] = ()


class RoutesClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http = http
        self._key = api_key

    async def compute(self, origin: LatLng, destination: LatLng, label: str, via: list[LatLng] = (),
                      steps: bool = False) -> Route:
        body = {
            "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
            "destination": {"location": {"latLng": {"latitude": destination[0], "longitude": destination[1]}}},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "languageCode": "en-IN",
            "regionCode": "IN",
        }
        if via:
            body["intermediates"] = [{"location": {"latLng": {"latitude": v[0], "longitude": v[1]}}} for v in via]
        resp = await self._http.post(
            ROUTES_URL, json=body, timeout=8.0,
            headers={"X-Goog-Api-Key": self._key,
                     "X-Goog-FieldMask": _FIELD_MASK + ("," + _STEPS_MASK if steps else "")},
        )
        if resp.status_code in (400, 404):
            raise RouteNotFound(label)
        resp.raise_for_status()
        routes = resp.json().get("routes") or []
        if not routes:
            raise RouteNotFound(label)
        r = routes[0]
        end = r["legs"][-1]["endLocation"]["latLng"]
        return Route(
            label=label,
            destination=(end["latitude"], end["longitude"]),
            distance_m=int(r["distanceMeters"]),
            duration_s=int(str(r["duration"]).rstrip("s")),
            points=decode_polyline(r["polyline"]["encodedPolyline"]),
            steps=tuple(
                Step(start=(st["startLocation"]["latLng"]["latitude"], st["startLocation"]["latLng"]["longitude"]),
                     distance_m=int(st.get("distanceMeters", 0)),
                     maneuver=st.get("navigationInstruction", {}).get("maneuver", "STRAIGHT"),
                     instruction=st.get("navigationInstruction", {}).get("instructions", ""))
                for leg in r["legs"] for st in leg.get("steps", [])),
        )
