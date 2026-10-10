from sam.modes import Mode, features, parse_mode


def test_simple_mode_is_wake_word_only():
    f = features(Mode.SIMPLE)
    assert (f.trigger_phrases, f.proactive_suggestions, f.commentary) == (False, False, False)


def test_trip_mode_enables_everything():
    f = features(Mode.TRIP)
    assert (f.trigger_phrases, f.proactive_suggestions, f.commentary) == (True, True, True)


def test_date_mode_listens_but_stays_quiet():
    f = features(Mode.DATE)
    assert (f.trigger_phrases, f.proactive_suggestions, f.commentary) == (True, False, False)


def test_every_mode_has_a_persona_hint():
    assert all(features(m).persona_hint for m in Mode)


def test_parse_mode_accepts_names_and_aliases():
    assert parse_mode(" Trip ") is Mode.TRIP
    assert parse_mode("family") is Mode.TRIP
    assert parse_mode("romantic") is Mode.DATE
    assert parse_mode("normal") is Mode.SIMPLE
    assert parse_mode("turbo") is None
