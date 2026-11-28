import json

import httpx
import pytest
import respx

from sam.geo import encode_polyline
from sam.google_places import PLACES_URL, PlacesClient
from sam.google_routes import ROUTES_URL, RouteNotFound, RoutesClient

ROUTE_PTS = [(12.97, 77.59), (12.80, 77.40), (12.30, 76.64)]


@respx.mock
async def test_compute_route_parses_first_route():
    route = respx.post(ROUTES_URL).mock(return_value=httpx.Response(200, json={"routes": [{
        "distanceMeters": 145000, "duration": "10800s",
        "polyline": {"encodedPolyline": encode_polyline(ROUTE_PTS)},
        "legs": [{"endLocation": {"latLng": {"latitude": 12.30, "longitude": 76.64}}}],
    }]}))
    async with httpx.AsyncClient() as http:
        result = await RoutesClient(http, "KEY").compute((12.97, 77.59), (12.30, 76.64), "Mysuru Palace")
    sent = route.calls.last.request
    assert sent.headers["X-Goog-Api-Key"] == "KEY"
    assert "routes.polyline.encodedPolyline" in sent.headers["X-Goog-FieldMask"]
    body = json.loads(sent.content)
    assert body["destination"] == {"location": {"latLng": {"latitude": 12.30, "longitude": 76.64}}}
    assert body["travelMode"] == "DRIVE"
    assert (result.label, result.distance_m, result.duration_s) == ("Mysuru Palace", 145000, 10800)
    assert result.destination == (12.30, 76.64)
    assert result.points == pytest.approx(ROUTE_PTS)


@respx.mock
async def test_compute_route_with_no_routes_raises_route_not_found():
    respx.post(ROUTES_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        with pytest.raises(RouteNotFound):
            await RoutesClient(http, "KEY").compute((12.97, 77.59), (0.0, 0.0), "Middle of the sea")


@respx.mock
async def test_compute_route_bad_address_400_raises_route_not_found():
    respx.post(ROUTES_URL).mock(return_value=httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT"}}))
    async with httpx.AsyncClient() as http:
        with pytest.raises(RouteNotFound):
            await RoutesClient(http, "KEY").compute((12.97, 77.59), (0.0, 0.0), "Nowhere")


PLACES_RESPONSE = {"places": [
    {"id": "p1", "displayName": {"text": "HP Petrol Pump"},
     "location": {"latitude": 12.85, "longitude": 77.45}, "rating": 4.1,
     "formattedAddress": "NH 275, Bidadi, Karnataka",
     "currentOpeningHours": {"openNow": True}},
    {"id": "p2", "displayName": {"text": "IOCL"}, "location": {"latitude": 12.5, "longitude": 77.0}},
]}


@respx.mock
async def test_search_along_sends_route_polyline_and_parses_places():
    call = respx.post(PLACES_URL).mock(return_value=httpx.Response(200, json=PLACES_RESPONSE))
    async with httpx.AsyncClient() as http:
        places = await PlacesClient(http, "KEY").search_along("petrol pump", ROUTE_PTS, limit=5)
    body = json.loads(call.calls.last.request.content)
    assert body["textQuery"] == "petrol pump" and body["pageSize"] == 5
    assert body["searchAlongRouteParameters"]["polyline"]["encodedPolyline"] == encode_polyline(ROUTE_PTS)
    assert [p.name for p in places] == ["HP Petrol Pump", "IOCL"]
    assert places[0].open_now is True and places[1].rating is None and places[1].open_now is None
    assert places[0].address == "NH 275, Bidadi, Karnataka" and places[1].address is None
    assert "places.formattedAddress" in call.calls.last.request.headers["X-Goog-FieldMask"]


@respx.mock
async def test_search_near_biases_to_circle():
    call = respx.post(PLACES_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        places = await PlacesClient(http, "KEY").search_near("cafe", (12.97, 77.59), radius_m=5000)
    body = json.loads(call.calls.last.request.content)
    assert body["locationBias"]["circle"]["radius"] == 5000
    assert places == []


@respx.mock
async def test_a_wide_search_keeps_the_circle_google_accepts():
    # within_km=150 sent a 150 km circle; Google answered 400 and Sam said "Maps abhi nahi chal raha" (2026-10-14)
    call = respx.post(PLACES_URL).mock(return_value=httpx.Response(200, json={}))
    async with httpx.AsyncClient() as http:
        await PlacesClient(http, "KEY").search_near("lake", (29.97, 76.88), radius_m=150_000)
    assert json.loads(call.calls.last.request.content)["locationBias"]["circle"]["radius"] == 50_000


@respx.mock
async def test_a_route_with_turns_asks_for_steps_and_keeps_them_in_order():
    route = respx.post(ROUTES_URL).mock(return_value=httpx.Response(200, json={"routes": [{
        "distanceMeters": 1200, "duration": "240s",
        "polyline": {"encodedPolyline": encode_polyline(ROUTE_PTS)},
        "legs": [
            {"endLocation": {"latLng": {"latitude": 12.80, "longitude": 77.40}}, "steps": [
                {"distanceMeters": 300, "startLocation": {"latLng": {"latitude": 12.97, "longitude": 77.59}},
                 "navigationInstruction": {"maneuver": "DEPART", "instructions": "Head north"}},
                {"distanceMeters": 500, "startLocation": {"latLng": {"latitude": 12.90, "longitude": 77.50}},
                 "navigationInstruction": {"maneuver": "TURN_LEFT", "instructions": "Turn left onto MG Road"}}]},
            {"endLocation": {"latLng": {"latitude": 12.30, "longitude": 76.64}}, "steps": [
                {"distanceMeters": 400, "startLocation": {"latLng": {"latitude": 12.80, "longitude": 77.40}}}]},
        ],
    }]}))
    async with httpx.AsyncClient() as http:
        result = await RoutesClient(http, "KEY").compute((12.97, 77.59), (12.30, 76.64), "", via=[(12.80, 77.40)],
                                                         steps=True)
    sent = route.calls.last.request
    assert "routes.legs.steps.navigationInstruction" in sent.headers["X-Goog-FieldMask"]
    assert json.loads(sent.content)["intermediates"] == [{"location": {"latLng": {"latitude": 12.80, "longitude": 77.40}}}]
    assert [(s.maneuver, s.distance_m) for s in result.steps] == [("DEPART", 300), ("TURN_LEFT", 500), ("STRAIGHT", 400)]
    assert result.steps[1].instruction == "Turn left onto MG Road"
    assert result.steps[1].start == (12.90, 77.50)


@respx.mock
async def test_a_plain_route_does_not_pay_for_steps():
    route = respx.post(ROUTES_URL).mock(return_value=httpx.Response(200, json={"routes": [{
        "distanceMeters": 1, "duration": "1s", "polyline": {"encodedPolyline": encode_polyline(ROUTE_PTS)},
        "legs": [{"endLocation": {"latLng": {"latitude": 12.30, "longitude": 76.64}}}]}]}))
    async with httpx.AsyncClient() as http:
        result = await RoutesClient(http, "KEY").compute((12.97, 77.59), (12.30, 76.64), "x")
    assert "steps" not in route.calls.last.request.headers["X-Goog-FieldMask"]
    assert "intermediates" not in json.loads(route.calls.last.request.content)
    assert result.steps == ()


@respx.mock
async def test_places_carry_how_many_reviewed_and_the_price_level_to_compare_hotels():
    hotels = {"places": [
        {"id": "h1", "displayName": {"text": "Hotel Saffron"}, "location": {"latitude": 29.96, "longitude": 76.88},
         "rating": 4.5, "userRatingCount": 2310, "priceLevel": "PRICE_LEVEL_MODERATE"},
        {"id": "h2", "displayName": {"text": "Noor Mahal"}, "location": {"latitude": 29.7, "longitude": 76.9},
         "rating": 4.7, "userRatingCount": 9800, "priceLevel": "PRICE_LEVEL_VERY_EXPENSIVE"},
        {"id": "h3", "displayName": {"text": "Guest House"}, "location": {"latitude": 29.9, "longitude": 76.8}},
    ]}
    call = respx.post(PLACES_URL).mock(return_value=httpx.Response(200, json=hotels))
    async with httpx.AsyncClient() as http:
        found = await PlacesClient(http, "KEY").search_along("hotel", ROUTE_PTS, limit=5)
    mask = call.calls.last.request.headers["X-Goog-FieldMask"]
    assert "places.userRatingCount" in mask and "places.priceLevel" in mask
    assert (found[0].reviews, found[0].price) == (2310, "moderate")
    assert found[1].price == "very expensive" and (found[2].reviews, found[2].price) == (None, None)
