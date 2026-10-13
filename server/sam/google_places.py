from dataclasses import dataclass
from typing import Any

import httpx

from sam.geo import LatLng, encode_polyline

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
_FIELD_MASK = ("places.id,places.displayName,places.location,places.rating,"
               "places.currentOpeningHours.openNow,places.formattedAddress")

CATEGORY_QUERIES: dict[str, str] = {
    "fuel": "petrol pump",
    "food": "restaurant dhaba",
    "coffee": "cafe",
    "washroom": "public toilet",
    "atm": "ATM",
    "hospital": "hospital",
    "mechanic": "car repair",
    "hotel": "hotel",
    "sights": "tourist attraction",
}


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    location: LatLng
    rating: float | None
    open_now: bool | None
    address: str | None = None


class PlacesClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self._http = http
        self._key = api_key

    async def search_along(self, query: str, route_points: list[LatLng], limit: int = 10) -> list[Place]:
        return await self._search({
            "textQuery": query,
            "pageSize": limit,
            "searchAlongRouteParameters": {"polyline": {"encodedPolyline": encode_polyline(route_points)}},
        })

    async def search_near(self, query: str, center: LatLng, radius_m: float = 10_000, limit: int = 10) -> list[Place]:
        return await self._search({
            "textQuery": query,
            "pageSize": limit,
            "locationBias": {"circle": {
                "center": {"latitude": center[0], "longitude": center[1]}, "radius": radius_m,
            }},
        })

    async def _search(self, body: dict[str, Any]) -> list[Place]:
        body |= {"languageCode": "en", "regionCode": "IN"}
        resp = await self._http.post(
            PLACES_URL, json=body, timeout=8.0,
            headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": _FIELD_MASK},
        )
        resp.raise_for_status()
        return [
            Place(
                id=p["id"],
                name=p.get("displayName", {}).get("text", "Unnamed place"),
                location=(p["location"]["latitude"], p["location"]["longitude"]),
                rating=p.get("rating"),
                open_now=p.get("currentOpeningHours", {}).get("openNow"),
                address=p.get("formattedAddress"),
            )
            for p in resp.json().get("places", [])
        ]
