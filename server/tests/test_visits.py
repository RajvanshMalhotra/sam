from sam.google_places import Place
from sam.visits import VisitWatch, place_near

DHABA = Place("d1", "Suraj Dhaba", (28.70, 77.10), 3.7, True)
PUMP = Place("p1", "HP Pump", (28.80, 77.10), 4.2, True)
AT_DHABA = (28.7005, 77.1003)        # ~60 m away: the car park
ELSEWHERE = (28.75, 77.10)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def watch():
    clock = Clock()
    return VisitWatch(dwell_s=120, clock=clock), clock


def test_staying_two_minutes_at_a_known_place_is_a_visit_and_driving_off_is_leaving():
    w, clock = watch()
    assert w.update(AT_DHABA, 0, [DHABA, PUMP]) is None
    clock.t = 119
    assert w.update(AT_DHABA, 0, [DHABA, PUMP]) is None          # not long enough yet
    clock.t = 121
    assert w.update(AT_DHABA, 0, [DHABA, PUMP]) == ("arrived", DHABA)
    clock.t = 200
    assert w.update(AT_DHABA, 0, [DHABA, PUMP]) is None          # said once
    assert w.update(AT_DHABA, 35, [DHABA, PUMP]) == ("left", DHABA)
    assert w.update(ELSEWHERE, 60, [DHABA, PUMP]) is None


def test_a_red_light_or_a_jam_is_not_a_visit():
    w, clock = watch()
    w.update(AT_DHABA, 0, [DHABA])
    clock.t = 60
    assert w.update(AT_DHABA, 25, [DHABA]) is None               # moved on before two minutes
    clock.t = 400
    assert w.update(AT_DHABA, 25, [DHABA]) is None


def test_stopping_far_from_any_place_sam_knows_is_nothing():
    w, clock = watch()
    w.update(ELSEWHERE, 0, [DHABA, PUMP])
    clock.t = 500
    assert w.update(ELSEWHERE, 0, [DHABA, PUMP]) is None
    assert w.update(ELSEWHERE, 50, [DHABA, PUMP]) is None


def test_the_same_place_is_visited_once_per_trip():
    w, clock = watch()
    w.update(AT_DHABA, 0, [DHABA]); clock.t = 130
    assert w.update(AT_DHABA, 0, [DHABA]) == ("arrived", DHABA)
    assert w.update(AT_DHABA, 40, [DHABA]) == ("left", DHABA)
    clock.t = 200; w.update(AT_DHABA, 0, [DHABA]); clock.t = 400
    assert w.update(AT_DHABA, 0, [DHABA]) is None


def test_the_place_the_car_is_at_is_the_nearest_one_sam_found_within_a_car_park():
    assert place_near(AT_DHABA, [PUMP, DHABA]) == DHABA
    assert place_near(ELSEWHERE, [PUMP, DHABA]) is None
    assert place_near(AT_DHABA, []) is None
