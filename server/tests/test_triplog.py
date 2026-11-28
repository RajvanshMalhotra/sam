import json

import pytest

from sam.triplog import TripLog

KEY = b"k" * 32


def _lines(path):
    return path.read_text().splitlines()


def test_events_are_chained_and_verify(tmp_path):
    log = TripLog(tmp_path, KEY, clock=lambda: 1_791_850_000)
    log.record("rajvansh", "trip_started", mode="trip")
    log.record("rajvansh", "destination_set", destination="Delhi")
    log.record("rajvansh", "safety_alert", kind="drowsy")
    path = next(tmp_path.glob("*.jsonl"))
    assert TripLog.verify(path, KEY) is None
    rows = [json.loads(l) for l in _lines(path)]
    assert [r["event"] for r in rows] == ["trip_started", "destination_set", "safety_alert"]
    assert "rajvansh" not in path.read_text()                # user id is a one-way fingerprint


@pytest.mark.parametrize("tamper", ["edit", "delete", "reorder", "append_forged"])
def test_any_tampering_is_detected(tmp_path, tamper):
    log = TripLog(tmp_path, KEY, clock=lambda: 1_791_850_000)
    for d in ["Delhi", "Agra", "Jaipur"]:
        log.record("u", "destination_set", destination=d)
    path = next(tmp_path.glob("*.jsonl"))
    lines = _lines(path)
    if tamper == "edit":
        lines[1] = lines[1].replace("Agra", "Goa")
    elif tamper == "delete":
        del lines[1]
    elif tamper == "reorder":
        lines[1], lines[2] = lines[2], lines[1]
    else:
        forged = json.loads(lines[-1]) | {"seq": 3, "details": {"destination": "Goa"}}
        lines.append(json.dumps(forged))
    path.write_text("\n".join(lines) + "\n")
    assert TripLog.verify(path, KEY) is not None


def test_a_different_key_cannot_vouch_for_the_log(tmp_path):
    TripLog(tmp_path, KEY, clock=lambda: 1_791_850_000).record("u", "trip_ended")
    assert TripLog.verify(next(tmp_path.glob("*.jsonl")), b"x" * 32) == 0


def test_only_known_trip_events_with_plain_details_can_be_recorded(tmp_path):
    log = TripLog(tmp_path, KEY)
    with pytest.raises(ValueError):
        log.record("u", "transcript", text="anything the user said")
    with pytest.raises(ValueError):
        log.record("u", "destination_set", destination={"nested": "data"})


def test_the_chain_continues_after_a_restart(tmp_path):
    TripLog(tmp_path, KEY, clock=lambda: 1_791_850_000).record("u", "trip_started", mode="simple")
    TripLog(tmp_path, KEY, clock=lambda: 1_791_850_100).record("u", "trip_ended")
    assert TripLog.verify(next(tmp_path.glob("*.jsonl")), KEY) is None


def test_old_days_are_deleted_after_the_retention_period(tmp_path):
    old = tmp_path / "2026-01-01.jsonl"
    old.write_text("")
    TripLog(tmp_path, KEY, clock=lambda: 1_791_850_000, keep_days=90)
    assert not old.exists()


def test_trip_log_is_off_without_a_key_and_on_with_one(tmp_path):
    from sam.app import triplog_from
    from sam.config import Settings
    assert triplog_from(Settings(_env_file=None)) is None
    log = triplog_from(Settings(_env_file=None, triplog_key="ab" * 32, triplog_dir=str(tmp_path / "t")))
    assert isinstance(log, TripLog) and (tmp_path / "t").exists()


def test_a_phone_action_is_a_trip_event():
    # every call and song failed to log, "not a trip event: phone_action", since 2026-10-16
    from sam.triplog import EVENTS
    assert "phone_action" in EVENTS
