from datetime import datetime

from sam.modes import Mode, features
from sam.persona import Journey, journey_note, system_prompt

NIGHT = datetime(2026, 10, 12, 21, 30)


def test_prompt_names_sam_and_spoken_style_rules():
    p = system_prompt()
    assert "You are Sam" in p
    assert "Hinglish" in p
    assert "never invent" in p.lower()
    assert p == system_prompt()                  # fixed, so Evon's server can reuse its work


def test_journey_note_has_time_and_says_when_there_is_no_route():
    c = journey_note(Mode.SIMPLE, NIGHT, Journey("Thanesar"))
    assert "21:30" in c
    assert "no route; the car is stopped for now near Thanesar" in c


def test_journey_note_has_mode_hint_and_the_trip_so_far():
    p = journey_note(Mode.DATE, NIGHT, Journey("Thanesar", "Hubli", 89, 95, moving=True, stops=("Mannat Dhaba",)))
    assert features(Mode.DATE).persona_hint in p
    assert "driving to Hubli, 89 km and about 95 minutes left; the car is moving near Thanesar" in p
    assert "Stops: Mannat Dhaba" in p


def test_after_arriving_the_old_route_is_shown_as_finished():
    # with the route still shown as the trip, "paas mein mandir" after checking in searched the road ahead
    p = journey_note(Mode.SIMPLE, NIGHT, Journey("Chandigarh", "Chandigarh", 1, 3, arrived=True))
    assert "arrived in Chandigarh; the route is finished" in p and "km and about" not in p


def test_sam_speaks_as_a_woman_because_the_voice_is_female():
    # Timbre's Falak is a female voice; "सुन नहीं पाया" or "मैं नहीं जानता" in her voice sounds wrong
    from sam.safety import DROWSY
    from sam.turn import DIDNT_HEAR
    assert "feminine" in system_prompt()
    assert "पाई" in DIDNT_HEAR and "पाया" not in DIDNT_HEAR
    assert "देखती" in DROWSY


def test_sam_says_plainly_what_it_cannot_do_instead_of_inventing_a_substitute():
    # asked to open Spotify, Evon offered "the radio", which Sam doesn't have
    p = system_prompt()
    assert "can't do that yet" in p


def test_journey_names_the_town_the_car_is_in():
    # without it Evon searched "tourist places near Exampletown", the town from its worked examples
    c = journey_note(Mode.SIMPLE, NIGHT, Journey("Thanesar, Kurukshetra district, Haryana"))
    assert "near Thanesar, Kurukshetra district, Haryana" in c
    assert " near " not in journey_note(Mode.SIMPLE, NIGHT, Journey(None))


def test_rules_from_the_kurukshetra_conversation():
    p = system_prompt()
    assert "never suggest it again" in p            # Brahma Sarovar, after "sarovar nahi jaana"
    assert "wider search" in p                      # "pahad aaspas?" deserves Morni Hills, not "nothing found"
    assert "maps_unavailable" in p                  # Maps quota out was reported as "GPS abhi nahi mil raha"
    assert "something they like" in p               # "I like Big Chill cheesecake" got a web search


def test_sam_notices_how_long_the_car_has_been_parked_and_what_is_playing():
    # "mandir dikhao" at 6 am in a quiet car is darshan; at 7 pm with Punjabi songs it may be an outing
    c = journey_note(Mode.SIMPLE, NIGHT, Journey("Thanesar", parked_minutes=25,
                                                 music=('playing "Brown Munde" by AP Dhillon (Spotify)',)))
    assert "parked for 25 minutes near Thanesar" in c
    assert 'Music: playing "Brown Munde" by AP Dhillon (Spotify).' in c
    assert "Music" not in journey_note(Mode.SIMPLE, NIGHT, Journey("Thanesar"))
