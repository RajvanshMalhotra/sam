"""What they listen to, learnt from the songs their music app plays (now_playing), never from audio.

After a couple of drives Sam knows the kind of music for the moment: Arijit in the evening, devotional at 6 am,
Punjabi with friends. Kept per account in var/, with the part of the day and who was in the car; Evon reads it in
the journey note and plays that kind when asked for music without a name, and a pickup plays what the two of them
played together.

Each play also keeps when and where it played (to ~10 m, the town, the place Sam found there, whether the car was
stopped), so Sam remembers what they don't: "the song at that waterfall yesterday", "where were we when Roobaroo
played".
"""
import hashlib
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

MAX_PLAYS = 500
MIN_DRIVES = 2          # one drive is a mood; two are a habit


def part_of_day(now: datetime) -> str:
    h = now.hour
    return "early morning" if 4 <= h < 8 else "morning" if h < 12 else "afternoon" if h < 17 else \
        "evening" if h < 21 else "night"


class Taste:
    def __init__(self, folder: Path):
        self._folder = Path(folder)

    def _file(self, user_id: str) -> Path:        # hashed: a user id never reaches outside the folder
        return self._folder / (hashlib.sha256(user_id.encode()).hexdigest()[:32] + ".json")

    def plays(self, user_id: str) -> list[dict]:
        try:
            plays = json.loads(self._file(user_id).read_text())
        except (OSError, ValueError):
            return []
        return plays if isinstance(plays, list) else []

    def record(self, user_id: str, title: str, artist: str, trip: str, now: datetime,
               with_: tuple[str, ...] = (), at: tuple[float, float] | None = None, town: str | None = None,
               place: str | None = None, stopped: bool = False) -> None:
        title, artist = " ".join(title.split())[:120], " ".join(artist.split())[:120]
        if not title:
            return
        plays = self.plays(user_id)
        if plays and plays[-1].get("title") == title and plays[-1].get("trip") == trip:
            return                                   # the same song again (paused and resumed)
        plays.append({"title": title, "artist": artist, "trip": trip, "part": part_of_day(now),
                      "with": sorted(with_), "on": now.isoformat(timespec="minutes"),
                      "at": [round(at[0], 4), round(at[1], 4)] if at else None, "town": town, "place": place,
                      "stopped": stopped})
        self._folder.mkdir(parents=True, exist_ok=True)
        self._file(user_id).write_text(json.dumps(plays[-MAX_PLAYS:], ensure_ascii=False))

    def forget(self, user_id: str) -> None:
        """Every song they played and where: part of "forget everything"."""
        self._file(user_id).unlink(missing_ok=True)

    def usual(self, user_id: str, now: datetime) -> list[str]:
        """The artists they play most at this part of the day, once they've done it on two drives; else across the
        day, once that is a habit; else nothing."""
        plays = self.plays(user_id)
        for chosen in ([p for p in plays if p.get("part") == part_of_day(now)], plays):
            if len({p.get("trip") for p in chosen}) >= MIN_DRIVES:
                return _top(chosen)
        return []

    def together(self, user_id: str, person: str) -> list[str]:
        """What played while this person was in the car, most played first."""
        who = person.casefold()
        return _top([p for p in self.plays(user_id) if who in (w.casefold() for w in p.get("with", []))])

    def recall(self, user_id: str, now: datetime, song: str | None = None, place: str | None = None,
               day: str | None = None) -> list[dict]:
        """Plays matching a song, a place or town, and a day ("today", "yesterday" or "2026-11-08"), newest first,
        each with when ("yesterday evening") and where it played."""
        on = _day(day, now)
        found = []
        for p in reversed(self.plays(user_id)):
            if song and song.casefold() not in p.get("title", "").casefold():
                continue
            if place and not any(place.casefold() in (p.get(k) or "").casefold() for k in ("place", "town")):
                continue
            if on and (p.get("on") or "")[:10] != on:
                continue
            found.append({"title": p.get("title"), "artist": p.get("artist"), "when": _when(p, now),
                          "place": p.get("place"), "town": p.get("town"), "at": p.get("at"),
                          "stopped": bool(p.get("stopped"))})
        return found

    def note(self, user_id: str, now: datetime) -> str | None:
        artists = self.usual(user_id, now)
        if not artists:
            return None
        return (f"From their past drives, at this time of day they usually play {', '.join(artists)}. If they ask for "
                f"music without naming any, play that kind (music, with an artist or song of that kind).")


def _day(day: str | None, now: datetime) -> str | None:
    if not day:
        return None
    named = {"today": now.date(), "yesterday": now.date() - timedelta(days=1)}.get(day.strip().casefold())
    if named:
        return named.isoformat()
    try:
        return date.fromisoformat(day.strip()).isoformat()
    except ValueError:
        return None


def _when(play: dict, now: datetime) -> str:
    """"yesterday evening", "today morning" or "Sun 8 Nov, evening"; a play kept before dates were, its part of day."""
    try:
        at = datetime.fromisoformat(play["on"])
    except (KeyError, TypeError, ValueError):
        return play.get("part", "")
    gone = (now.date() - at.date()).days
    if gone in (0, 1):
        return f"{'today' if gone == 0 else 'yesterday'} {part_of_day(at)}"
    return f"{at:%a} {at.day} {at:%b}, {part_of_day(at)}"


def _top(plays: list[dict], most: int = 3) -> list[str]:
    """Artists by how often they played; a song with no artist counts by its title."""
    counts = Counter(p.get("artist") or p.get("title") for p in plays)
    return [name for name, _ in counts.most_common(most) if name]
