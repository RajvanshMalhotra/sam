import pytest

from sam.geo import (
    cumulative_m, decode_polyline, distance_along_m, encode_polyline, haversine_m,
    nearest_index, slice_ahead,
)

# Google's documented example polyline
GOOGLE_EXAMPLE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
GOOGLE_POINTS = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]

# A straight road north along the equator's meridian: 11 points, ~11.12 km apart
ROAD = [(i / 10, 0.0) for i in range(11)]


def test_one_degree_of_latitude_is_about_111_km():
    assert haversine_m((0.0, 0.0), (1.0, 0.0)) == pytest.approx(111_195, abs=1)


def test_decode_matches_google_example():
    assert decode_polyline(GOOGLE_EXAMPLE) == pytest.approx(GOOGLE_POINTS)


def test_encode_matches_google_example():
    assert encode_polyline(GOOGLE_POINTS) == GOOGLE_EXAMPLE


def test_round_trip_preserves_points_to_5_decimals():
    pts = [(12.97161, 77.59456), (12.29581, 76.63943), (15.36472, 75.12395)]
    assert decode_polyline(encode_polyline(pts)) == pytest.approx(pts)


def test_cumulative_distance_grows_along_road():
    cum = cumulative_m(ROAD)
    assert cum[0] == 0 and cum[-1] == pytest.approx(111_195, abs=2)


def test_nearest_index_snaps_to_closest_vertex():
    assert nearest_index(ROAD, (0.31, 0.001)) == 3


def test_slice_ahead_takes_about_requested_length():
    cum = cumulative_m(ROAD)
    ahead = slice_ahead(ROAD, cum, start_idx=2, length_m=30_000)
    assert ahead[0] == ROAD[2] and ahead[-1] == ROAD[5]  # 3 segments ≈ 33 km ≥ 30 km


def test_slice_ahead_stops_at_route_end():
    cum = cumulative_m(ROAD)
    assert slice_ahead(ROAD, cum, start_idx=9, length_m=50_000) == ROAD[9:]


def test_distance_along_is_negative_for_places_behind():
    cum = cumulative_m(ROAD)
    assert distance_along_m(ROAD, cum, 5, (0.8, 0.0)) == pytest.approx(33_358, abs=5)
    assert distance_along_m(ROAD, cum, 5, (0.2, 0.0)) < 0
