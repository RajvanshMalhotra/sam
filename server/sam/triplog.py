"""Tamper-evident log of trip events — and nothing else.

Only events a trip needs on record (destination, stops, reminders given, safety alerts) are kept: no
transcripts, no audio, and the user id is stored as a keyed fingerprint, not a name. Each line carries
an HMAC-SHA256 over its content plus the previous line's MAC, so editing, deleting, reordering or adding
a line breaks the chain from that point and `verify` names the first bad line. Only someone holding the
key (kept outside the data, in SAM_TRIPLOG_KEY) can write a valid line. One file per day; days older
than the retention period are deleted whole.
"""
import datetime as dt
import hashlib
import hmac
import json
import time
from collections.abc import Callable
from pathlib import Path

EVENTS = frozenset({"trip_started", "trip_ended", "destination_set", "reminder_fired",
                    "safety_alert", "phone_action"})   # a call, a song: the kind of action only, never who or what
_GENESIS = "0" * 64


def _mac(key: bytes, body: dict) -> str:
    return hmac.new(key, json.dumps(body, sort_keys=True, ensure_ascii=False).encode(), hashlib.sha256).hexdigest()


class TripLog:
    def __init__(self, directory: Path, key: bytes, clock: Callable[[], float] = time.time, keep_days: int = 90):
        self._dir, self._key, self._clock = Path(directory), key, clock
        self._dir.mkdir(parents=True, exist_ok=True)
        cutoff = dt.date.fromtimestamp(clock()) - dt.timedelta(days=keep_days)
        for old in self._dir.glob("*.jsonl"):
            try:
                if dt.date.fromisoformat(old.stem) < cutoff:
                    old.unlink()
            except ValueError:
                continue

    def _who(self, user_id: str) -> str:
        return hmac.new(self._key, f"user:{user_id}".encode(), hashlib.sha256).hexdigest()[:16]

    def record(self, user_id: str, event: str, **details: str | int | float) -> None:
        if event not in EVENTS:
            raise ValueError(f"not a trip event: {event}")
        if any(not isinstance(v, (str, int, float)) for v in details.values()):
            raise ValueError("trip event details must be plain values")
        now = self._clock()
        path = self._dir / f"{dt.date.fromtimestamp(now).isoformat()}.jsonl"
        seq, prev = 0, _GENESIS
        if path.exists() and (lines := path.read_text().splitlines()):
            last = json.loads(lines[-1])
            seq, prev = last["seq"] + 1, last["mac"]
        body = {"seq": seq, "ts": int(now), "who": self._who(user_id), "event": event, "details": details,
                "prev": prev}
        with path.open("a") as f:
            f.write(json.dumps(body | {"mac": _mac(self._key, body)}, ensure_ascii=False) + "\n")

    @staticmethod
    def verify(path: Path, key: bytes) -> int | None:
        """Index of the first line that was altered, removed, reordered or forged; None if intact."""
        prev = _GENESIS
        for i, line in enumerate(Path(path).read_text().splitlines()):
            row = json.loads(line)
            mac = row.pop("mac", "")
            if row.get("seq") != i or row.get("prev") != prev or not hmac.compare_digest(mac, _mac(key, row)):
                return i
            prev = mac
        return None


if __name__ == "__main__":   # python -m sam.triplog [day.jsonl ...]  → checks every day's chain with SAM_TRIPLOG_KEY
    import sys

    from sam.config import Settings

    settings = Settings()
    files = [Path(a) for a in sys.argv[1:]] or sorted(Path(settings.triplog_dir).glob("*.jsonl"))
    for f in files:
        bad = TripLog.verify(f, bytes.fromhex(settings.triplog_key))
        print(f"{f.name}: {'intact' if bad is None else f'TAMPERED at line {bad + 1}'}")
