import re
import time
from collections.abc import Callable

_BOUNDARY = re.compile(r"(?<=[.!?।])\s+")


class SentenceSplitter:
    """Cuts streamed LLM text into speakable sentences as early as possible."""

    def __init__(self, min_chars: int = 8):
        self._min = min_chars
        self._buf = ""

    def feed(self, delta: str) -> list[str]:
        self._buf += delta
        parts = _BOUNDARY.split(self._buf)
        complete, self._buf = parts[:-1], parts[-1]
        out: list[str] = []
        carry = ""
        for part in complete:
            carry = f"{carry} {part.strip()}" if carry else part.strip()
            if len(carry) >= self._min:
                out.append(carry)
                carry = ""
        if carry:
            self._buf = f"{carry} {self._buf}"
        return out

    def flush(self) -> str | None:
        rest, self._buf = self._buf.strip(), ""
        return rest or None


class TurnTimer:
    """Milliseconds from end of user speech to each pipeline stage."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._t0: float | None = None
        self.marks: dict[str, int] = {}

    def start(self) -> None:
        self._t0 = self._clock()
        self.marks = {}

    def mark(self, stage: str) -> None:
        if self._t0 is not None and stage not in self.marks:
            self.marks[stage] = round((self._clock() - self._t0) * 1000)
