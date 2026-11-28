from dataclasses import dataclass
from typing import Any

import httpx

from sam.geo import LatLng, encode_polyline

PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
# reviews and price level are billed in the same tier as rating: comparing hotels costs nothing more
_FIELD_MASK = ("places.id,places.displayName,places.location,places.rating,places.userRatingCount,places.priceLevel,"
               "places.currentOpeningHours.openNow,places.formattedAddress,places.types")
_PRICES = {"PRICE_LEVEL_FREE": "free", "PRICE_LEVEL_INEXPENSIVE": "cheap", "PRICE_LEVEL_MODERATE": "moderate",
           "PRICE_LEVEL_EXPENSIVE": "expensive", "PRICE_LEVEL_VERY_EXPENSIVE": "very expensive"}

CATEGORY_QUERIES: dict[str, str] = {
    "fuel": "petrol pump",
    "food": "restaurant dhaba",
    "coffee": "cafe",
    "washroom": "public toilet",
    "atm": "ATM",
    "hospital": "hospital",
    "mechanic": "car repair",
    "hotel": "hotel",
}


# Google place types that are somewhere to go and see; a matching business name ("Peaceful Yoga Academy") isn't
SIGHT_TYPES = frozenset({
    "tourist_attraction", "park", "national_park", "state_park", "natural_feature", "lake", "beach", "hiking_area",
    "historical_landmark", "historical_place", "monument", "museum", "art_gallery", "hindu_temple", "place_of_worship",
    "church", "mosque", "gurudwara", "zoo", "botanical_garden", "garden", "amusement_park", "aquarium",
    "cultural_landmark", "observation_deck", "scenic_spot", "planetarium", "wildlife_park", "wildlife_refuge"})


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    location: LatLng
    rating: float | None
    open_now: bool | None
    address: str | None = None
    types: tuple[str, ...] = ()
    reviews: int | None = None       # how many rated it: 4.7 from 12 is not 4.5 from 2,300
    price: str | None = None         # "cheap", "moderate", "expensive"...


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
            "locationBias": {"circle": {   # Google refuses a circle over 50 km (asked for 150 km: maps_unavailable)
                "center": {"latitude": center[0], "longitude": center[1]}, "radius": min(radius_m, 50_000),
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
                types=tuple(p.get("types", ())),
                reviews=p.get("userRatingCount"),
                price=_PRICES.get(p.get("priceLevel", "")),
            )
            for p in resp.json().get("places", [])
        ]
