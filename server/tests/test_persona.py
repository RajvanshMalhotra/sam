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
