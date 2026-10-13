import pytest
from pydantic import ValidationError

from sam.modes import Mode
from sam.protocol import (
    Context, DebugText, Navigate, NavPoint, Priority, SosRequest, TripStart, UtteranceStart,
    parse_phone_message,
)


def test_parses_trip_start_with_defaults():
    msg = parse_phone_message('{"type": "trip.start", "user_id": "u1"}')
    assert isinstance(msg, TripStart)
    assert msg.mode is Mode.SIMPLE and msg.destination is None


def test_parses_context():
    msg = parse_phone_message(
        '{"type": "context", "lat": 12.97, "lng": 77.59, "speed_kmh": 42.5}'
    )
    assert isinstance(msg, Context)
    assert msg.is_parked is False


def test_parses_debug_text_with_hindi():
    msg = parse_phone_message('{"type": "debug.text", "text": "पेट्रोल पंप कितना दूर है"}')
    assert isinstance(msg, DebugText) and msg.text.startswith("पेट्रोल")


def test_rejects_unknown_type():
    with pytest.raises(ValidationError):
        parse_phone_message('{"type": "launch.rockets"}')


def test_rejects_bad_mode():
    with pytest.raises(ValidationError):
        parse_phone_message('{"type": "mode.set", "mode": "turbo"}')


def test_server_messages_serialise_with_type():
    start = UtteranceStart(id="a1", priority=Priority.ANSWER, expires_at=None,
                           text="6 km.", sample_rate=16000)
    assert '"type":"utterance.start"' in start.model_dump_json()
    nav = Navigate(destination=NavPoint(lat=15.36, lng=75.12, label="Hubli"), waypoints=[])
    assert nav.model_dump()["type"] == "navigate"


def test_sos_request_is_just_its_type():
    assert SosRequest().model_dump_json() == '{"type":"sos.request"}'
