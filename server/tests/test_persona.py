from datetime import datetime

from sam.modes import Mode, features
from sam.persona import context_note, system_prompt

NIGHT = datetime(2026, 10, 12, 21, 30)


def test_prompt_names_sam_and_spoken_style_rules():
    p = system_prompt()
    assert "You are Sam" in p
    assert "Hinglish" in p
    assert "never invent" in p.lower()
    assert p == system_prompt()                  # fixed, so Evon's server can reuse its work


def test_context_note_has_time_and_route():
    c = context_note(Mode.SIMPLE, NIGHT, None)
    assert "21:30" in c
    assert "No active route" in c


def test_prompt_includes_mode_hint_and_trip_summary():
    p = context_note(Mode.DATE, NIGHT, "Going to Hubli, 89 km left")
    assert features(Mode.DATE).persona_hint in p
    assert "Going to Hubli, 89 km left" in p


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


def test_context_names_the_town_the_car_is_in():
    # without it Evon searched "tourist places near Exampletown", the town from its worked examples
    c = context_note(Mode.SIMPLE, NIGHT, None, near="Thanesar, Kurukshetra district, Haryana")
    assert "Car is near Thanesar, Kurukshetra district, Haryana" in c
    assert "Car is near" not in context_note(Mode.SIMPLE, NIGHT, None)


def test_rules_from_the_kurukshetra_conversation():
    p = system_prompt()
    assert "never suggest it again" in p            # Brahma Sarovar, after "sarovar nahi jaana"
    assert "wider search" in p                      # "pahad aaspas?" deserves Morni Hills, not "nothing found"
    assert "maps_unavailable" in p                  # Maps quota out was reported as "GPS abhi nahi mil raha"
    assert "something they like" in p               # "I like Big Chill cheesecake" got a web search
