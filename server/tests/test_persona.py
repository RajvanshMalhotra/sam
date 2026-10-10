from datetime import datetime

from sam.modes import Mode, features
from sam.persona import system_prompt

NIGHT = datetime(2026, 10, 12, 21, 30)


def test_prompt_names_sam_and_spoken_style_rules():
    p = system_prompt(Mode.SIMPLE, NIGHT, None)
    assert "You are Sam" in p
    assert "Hinglish" in p
    assert "never invent" in p.lower()
    assert "21:30" in p
    assert "No active route" in p


def test_prompt_includes_mode_hint_and_trip_summary():
    p = system_prompt(Mode.DATE, NIGHT, "Going to Hubli, 89 km left")
    assert features(Mode.DATE).persona_hint in p
    assert "Going to Hubli, 89 km left" in p
