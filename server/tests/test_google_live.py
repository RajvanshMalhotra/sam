import httpx
import pytest

from sam.config import Settings
from sam.google_places import PlacesClient
from sam.google_routes import RoutesClient

pytestmark = pytest.mark.live
BENGALURU = (12.9716, 77.5946)


async def test_real_route_and_places_along_it():
    key = Settings().google_maps_api_key
    assert key, "set SAM_GOOGLE_MAPS_API_KEY in server/.env"
    async with httpx.AsyncClient() as http:
        route = await RoutesClient(http, key).compute(BENGALURU, "Mysuru, Karnataka")
        assert 120_000 < route.distance_m < 180_000
        places = await PlacesClient(http, key).search_along("petrol pump", route.points[:200], limit=5)
    assert places, "expected petrol pumps along Bengaluru–Mysuru"
