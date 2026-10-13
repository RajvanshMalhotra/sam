"""Real Swiggy search after scripts/swiggy_login.py: run with -m live."""
from pathlib import Path

import httpx
import pytest

from sam.config import Settings
from sam.swiggy import SwiggyAuth, SwiggyFood

pytestmark = pytest.mark.live
KURUKSHETRA = (29.9695, 76.8783)


async def test_salad_near_kurukshetra():
    path = Path(Settings().swiggy_token_path)
    assert path.exists(), "run scripts/swiggy_login.py first"
    async with httpx.AsyncClient() as http:
        found = await SwiggyFood(http, SwiggyAuth(http, path)).search("salad", KURUKSHETRA)
    assert found and all(r.km_away is None or r.km_away < 30 for r in found)
    print([(r.name, r.km_away, r.open_now, r.rating, r.dishes) for r in found])
