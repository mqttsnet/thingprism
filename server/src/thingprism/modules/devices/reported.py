"""The log lines a computer sends, before they go anywhere. It is a member's own computer, so a line may hold
anything, also what no database takes."""

from collections.abc import Iterable, Iterator
from datetime import timedelta
from typing import Any

from pydantic import ValidationError

from thingprism.core.db import utcnow
from thingprism.core.trace import LogEvent

LONGEST_MS = 2**31 - 1
OLDEST = timedelta(days=400)
AHEAD = timedelta(days=1)


def events(lines: Iterable[dict[str, Any]]) -> Iterator[LogEvent]:
    """Those that are events. A time or a duration that cannot be is replaced, the rest of the line stays."""
    for line in lines:
        try:
            found = LogEvent.model_validate(_without_nul(line))
        except ValidationError:
            continue
        now = utcnow()
        change: dict[str, Any] = {}
        if not now - OLDEST < found.at < now + AHEAD:
            change["at"] = now
        if found.duration_ms is not None and not 0 <= found.duration_ms <= LONGEST_MS:
            change["duration_ms"] = None
        yield found.model_copy(update=change)


def _without_nul(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\0", "")
    if isinstance(value, list):
        return [_without_nul(one) for one in value]
    if isinstance(value, dict):
        return {_without_nul(k): _without_nul(v) for k, v in value.items()}
    return value
