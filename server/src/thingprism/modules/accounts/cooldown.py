"""How long an account rests after an error. Only computing: what went wrong, how often in a row, and
the time come in; until when it rests comes out.

An error that another account would get just the same (the text is too long, the model does not exist)
is no reason to rest and never gets here.
"""

import enum
from dataclasses import dataclass
from datetime import datetime, timedelta

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason

MIN_WAIT = timedelta(seconds=5)
QUOTA_WAIT = timedelta(seconds=60)
QUOTA_WAIT_MAX = timedelta(minutes=30)
FORBIDDEN_WAIT = timedelta(minutes=30)
FAILURES_BEFORE_WAIT = 3
FAILURE_WAIT = timedelta(seconds=30)
FAILURE_WAIT_MAX = timedelta(minutes=5)

register_reasons(
    {
        "rate_limited": "请求太频繁，对方暂时不回答",
        "quota_exhausted": "额度用完了，等它重置",
        "forbidden": "被拒绝访问，先停用一会儿",
        "upstream_failing": "对方连续出错，先停用一会儿",
        "key_rejected": "API Key 不能用了",
    }
)


class ErrorKind(enum.StrEnum):
    RATE_LIMITED = "rate_limited"
    QUOTA_EXHAUSTED = "quota_exhausted"
    TOO_MANY_PARALLEL = "too_many_parallel"
    """Only too many at once: waiting a second and trying again is enough."""
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    UPSTREAM_ERROR = "upstream_error"


@dataclass(frozen=True, slots=True)
class Rest:
    until: datetime | None
    """``None``: go on using the account."""
    reason: Reason | None = None
    signed_out: bool = False
    """The key or sign-in is no longer accepted: time does not heal this, a person has to act."""


def rest(
    kind: ErrorKind,
    streak: int,
    now: datetime,
    *,
    retry_after: timedelta | None = None,
    resets_at: datetime | None = None,
) -> Rest:
    """``streak``: errors of this kind in a row, this one included."""
    match kind:
        case ErrorKind.TOO_MANY_PARALLEL:
            return Rest(None)
        case ErrorKind.UNAUTHORIZED:
            return Rest(None, reason("key_rejected"), signed_out=True)
        case ErrorKind.FORBIDDEN:
            return Rest(now + FORBIDDEN_WAIT, reason("forbidden"))
        case ErrorKind.UPSTREAM_ERROR:
            late = streak - FAILURES_BEFORE_WAIT
            if late < 0:
                return Rest(None)
            return Rest(now + _doubled(FAILURE_WAIT, late, FAILURE_WAIT_MAX), reason("upstream_failing"))
        case ErrorKind.RATE_LIMITED | ErrorKind.QUOTA_EXHAUSTED:
            why = reason("rate_limited" if kind == ErrorKind.RATE_LIMITED else "quota_exhausted")
            if retry_after is not None:
                return Rest(now + max(retry_after, MIN_WAIT), why)
            if resets_at is not None and resets_at > now:
                return Rest(resets_at, why)
            return Rest(now + _doubled(QUOTA_WAIT, streak - 1, QUOTA_WAIT_MAX), why)


def _doubled(first: timedelta, times: int, most: timedelta) -> timedelta:
    # The exponent is capped so that a long streak cannot overflow a timedelta.
    return min(first * 2 ** min(max(times, 0), 16), most)
