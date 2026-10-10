from dataclasses import dataclass

import httpx

from sam.geo import LatLng, decode_polyline

ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
_FIELD_MASK = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline,routes.legs.endLocation"


class RouteNotFound(Exception):
    pass


@dataclass(frozen=True)
class Route:
    label: str
    destination: LatLng
    distance_m: int
    duration_s: int
    points: list[LatLng]
    address: str | None = None


class RoutesClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http = http
        self._key = api_key

    async def compute(self, origin: LatLng, destination: LatLng, label: str) -> Route:
        body = {
            "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
            "destination": {"location": {"latLng": {"latitude": destination[0], "longitude": destination[1]}}},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "languageCode": "en-IN",
            "regionCode": "IN",
        }
        resp = await self._http.post(
            ROUTES_URL, json=body, timeout=8.0,
            headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": _FIELD_MASK},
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
        )
