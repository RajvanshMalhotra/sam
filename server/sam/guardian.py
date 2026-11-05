"""Guardian (spec §6.4): when Sam may speak by himself, and when the drive has gone on long enough for a break.

Safety lines always play. An answer to a question waits out a turn of the road (a few seconds at most). A line Sam
says unasked (a stop on the way, a break nudge, "कैसा लगा?") waits for a calm moment: under 90 km/h, not in a turn,
and not within a minute of his last line; it is dropped once stale. All of it comes from the phone's GPS fixes
(speed and heading, every 2 s): nothing here needs the map's turn list.
"""
import math
import re
import time
from collections.abc import Callable
from datetime import datetime

FAST_KMH = 90.0
TURN_DEG = 30.0            # heading change between two fixes (2 s apart): a turn, not a bend in the highway
TURNING_KMH = 10.0         # GPS heading is noise at walking pace
TURN_HOLD_S = 6.0          # how long after a turn the road still needs the driver
QUIET_AFTER_S = 60.0       # never two unasked lines within a minute
DRIVING_KMH = 15.0
STOPPED_KMH = 3.0
REST_S = 600.0             # ten minutes stopped is a break: the driving clock starts again
BREAK_AFTER_S = 2 * 3600   # break nudge after two hours at the wheel...
NIGHT_BREAK_AFTER_S = 90 * 60   # ...or ninety minutes between 22:00 and 05:00
NUDGE_AGAIN_S = 45 * 60
OFFER_EVERY_S = 40 * 60    # Trip mode: a stop on the way at most this often
FIRST_OFFER_AFTER_S = 10 * 60   # and not in the first minutes of a drive

# a meal or tea time, and what to look for on the road ahead (navigator categories)
_MEALS = ((7, 0, 10, 0, "breakfast", "food"), (12, 30, 14, 30, "lunch", "food"),
          (16, 0, 18, 30, "chai", "coffee"), (19, 30, 22, 0, "dinner", "food"))
MEAL_HI = {"breakfast": "नाश्ते", "lunch": "lunch", "chai": "चाय", "dinner": "dinner"}

_YES = re.compile(r"(?i)^\W*(haan|han|ha|haa|hanji|haanji|ji|yes|yeah|yep|ok|okay|theek|thik|sure|chalo|kar\s*do|"
                  r"add|zaroor|bilkul|please|हाँ|हां|जी|ठीक|चलो|कर\s*दो|ज़रूर|बिल्कुल)(?=[\s,.!?।]|$)")
_NO = re.compile(r"(?i)(?<!\w)(nahi|nahin|nai|na|no|nope|mat|rehne\s*do|rehne\s*de|baad\s*mein|later|नहीं|मत|"
                 r"रहने\s*दो|बाद\s*में)(?=[\s,.!?।]|$)")


def is_yes(text: str) -> bool:
    return bool(_YES.search(text)) and not _NO.search(text)


def is_no(text: str) -> bool:
    return bool(_NO.search(text))


def meal_time(now: datetime) -> tuple[str, str] | None:
    """("lunch", "food") around a meal, ("chai", "coffee") in the late afternoon, else None."""
    minutes = now.hour * 60 + now.minute
    for h0, m0, h1, m1, meal, category in _MEALS:
        if h0 * 60 + m0 <= minutes < h1 * 60 + m1:
            return meal, category
    return None


def night(now: datetime) -> bool:
    return now.hour >= 22 or now.hour < 5


class Guardian:
    def __init__(self, clock: Callable[[], float] = time.time, now: Callable[[], datetime] = datetime.now,
                 scale: float = 1.0):
        self._clock, self._now = clock, now
        self._scale = scale      # < 1 for a demo: breaks and offers come that much sooner (SAM_GUARDIAN_SCALE)
        self.speed_kmh = 0.0
        self._heading: float | None = None
        self._turn_until = float("-inf")
        self._last_spoke = float("-inf")
        self._driving_since: float | None = None
        self._stopped_since: float | None = None
        self._nudged_at: float | None = None
        self._offered_at: float | None = None

    def update(self, speed_kmh: float, heading: float) -> None:
        t = self._clock()
        if speed_kmh >= TURNING_KMH:
            if self._heading is not None:
                turn = abs((heading - self._heading + 180) % 360 - 180)
                if turn >= TURN_DEG:
                    self._turn_until = t + TURN_HOLD_S
            self._heading = heading
        else:
            self._heading = None
        self.speed_kmh = speed_kmh
        if speed_kmh >= DRIVING_KMH:
            self._stopped_since = None
            if self._driving_since is None:
                self._driving_since = t
        elif speed_kmh <= STOPPED_KMH:
            if self._stopped_since is None:
                self._stopped_since = t
            elif t - self._stopped_since >= REST_S:    # they took a break: the clock starts again
                self._driving_since = self._nudged_at = None

    @property
    def turning(self) -> bool:
        return self._clock() < self._turn_until

    def spoke(self) -> None:
        self._last_spoke = self._clock()

    def calm(self) -> bool:
        """A moment Sam may say something nobody asked for."""
        return (self.speed_kmh < FAST_KMH and not self.turning
                and self._clock() - self._last_spoke >= QUIET_AFTER_S)

    @property
    def driving_minutes(self) -> int:
        return 0 if self._driving_since is None else int((self._clock() - self._driving_since) // 60)

    def break_due(self) -> bool:
        if self._driving_since is None:
            return False
        t = self._clock()
        limit = (NIGHT_BREAK_AFTER_S if night(self._now()) else BREAK_AFTER_S) * self._scale
        if t - self._driving_since < limit:
            return False
        return self._nudged_at is None or t - self._nudged_at >= NUDGE_AGAIN_S * self._scale

    def nudged(self) -> None:
        self._nudged_at = self._clock()

    def offer_due(self) -> bool:
        """Trip mode: time to offer a stop on the way (a meal or chai time, a while into the drive)."""
        if self._driving_since is None or self._clock() - self._driving_since < FIRST_OFFER_AFTER_S * self._scale:
            return False
        return self._offered_at is None or self._clock() - self._offered_at >= OFFER_EVERY_S * self._scale

    def offered(self) -> None:
        self._offered_at = self._clock()


def hours_said(minutes: int, english: bool = False) -> str:
    """120 → "दो घंटे", 150 → "ढाई घंटे"; in English "2 hours", "2.5 hours"."""
    halves = max(1, round(minutes / 30))
    if english:
        h = halves / 2
        return f"{h:g} hour{'s' if h != 1 else ''}"
    whole, half = divmod(halves, 2)
    names = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच", 6: "छह"}
    if half and whole == 1:
        return "डेढ़ घंटे"
    if half and whole == 2:
        return "ढाई घंटे"
    if half:
        return f"साढ़े {names.get(whole, whole)} घंटे"
    return f"{names.get(whole, whole)} घंटे"


def km_said(km: float) -> str:
    return f"{km:g}" if km < 10 else str(math.floor(km + 0.5))
