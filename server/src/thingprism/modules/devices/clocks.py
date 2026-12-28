"""Computers whose clock is wrong. What they tell carries their time, so it is moved into ours: else a
quota they read would count as hours old, or a window as opened tomorrow."""

from datetime import datetime, timedelta
from typing import Any

from thingprism.core.schemas import Reason
from thingprism.runner.protocol import CommandResult, Happened

from .reasons import reason

THEIR_TIME = frozenset({"at", "began_at", "observed_at", "started_at", "ended_at", "updated_at", "last_at"})
"""What the computer measured. When a limit resets is not among them: the vendor says that."""


def ahead(theirs: datetime | None, now: datetime) -> int:
    """By how many seconds their clock is ahead, in whole minutes. Less than one is the way here."""
    return round((theirs - now).total_seconds() / 60) * 60 if theirs is not None else 0


def note(seconds: int) -> Reason | None:
    if not seconds:
        return None
    return reason("device_clock_ahead" if seconds > 0 else "device_clock_behind", minutes=abs(seconds) // 60)


def answer_in_our_time(result: CommandResult, seconds: int) -> CommandResult:
    return result.model_copy(update={"result": _moved(result.result, seconds)}) if seconds else result


def news_in_our_time(news: Happened, seconds: int) -> Happened:
    return Happened.model_validate(_moved(news.model_dump(mode="json"), seconds)) if seconds else news


def _moved(value: Any, seconds: int) -> Any:
    if isinstance(value, list):
        return [_moved(one, seconds) for one in value]
    if not isinstance(value, dict):
        return value
    return {k: _earlier(v, seconds) if k in THEIR_TIME else _moved(v, seconds) for k, v in value.items()}


def _earlier(value: Any, seconds: int) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return (datetime.fromisoformat(value) - timedelta(seconds=seconds)).isoformat()
    except (ValueError, OverflowError):
        return value
