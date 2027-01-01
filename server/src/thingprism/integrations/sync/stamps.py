"""When something was changed: a hybrid logical clock.

A stamp is the time in milliseconds, a counter, and the computer. A computer that has seen a stamp never
gives an earlier one afterwards, so whoever changes what they have seen changed it later, however wrong the
clocks are. Clocks decide only between two who did not know of each other.
"""

import re
import time
import uuid
from collections.abc import Callable

STAMP = re.compile(r"[0-7][0-9a-f]{23}")
"""12 digits of time, 4 of the counter, 8 of the computer. They sort as text. Time never begins with a
digit above 7, so that there is always a later one."""
_MOST = 0xFFFF


def of_the_wall() -> int:
    return time.time_ns() // 1_000_000


class Clock:
    def __init__(self, computer: uuid.UUID, last: str = "", *, wall: Callable[[], int] = of_the_wall) -> None:
        self._computer = computer.hex[-8:]  # the end of our IDs is random, the beginning is the time
        self._wall = wall
        self.last = last

    def now(self) -> str:
        """Later than every stamp given or seen before."""
        before, count = _parts(self.last)
        ms = max(self._wall(), 0)
        if ms <= before:
            ms, count = (before, count + 1) if count < _MOST else (before + 1, 0)
        else:
            count = 0
        self.last = f"{ms:012x}{count:04x}{self._computer}"
        return self.last

    def seen(self, stamp: str) -> None:
        self.last = max(self.last, stamp)


def moment(stamp: str) -> float:
    """Seconds since 1970, as the clock of that computer had it. For showing only."""
    return _parts(stamp)[0] / 1000


def _parts(stamp: str) -> tuple[int, int]:
    return (int(stamp[:12], 16), int(stamp[12:16], 16)) if stamp else (-1, 0)
