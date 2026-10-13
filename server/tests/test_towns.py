from sam.towns import nearest_town


def test_a_town_is_named_with_the_district_people_actually_say():
    # Kurukshetra's city is officially Thanesar; a web search wants "Kurukshetra" too
    assert nearest_town(29.9695, 76.8783) == "Thanesar, Kurukshetra district, Haryana"


def test_a_highway_point_gets_the_nearest_town():
    assert nearest_town(12.7967, 77.3866) == "Bidadi, Ramanagara district, Karnataka"


def test_a_district_named_like_its_town_is_not_repeated():
    assert nearest_town(28.6519, 77.2315) == "Delhi"


def test_far_from_any_town_there_is_no_name():
    assert nearest_town(0.0, 0.0) is None          # mid-ocean: better nothing than a town 1,000 km away
