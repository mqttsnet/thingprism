"""What is left, from ``agy usage --json``.

The documentation names the command and says what it tells: for each group of models a five-hour and a
weekly limit, how much is left and when it resets. It does not describe the JSON. The names read here
are those the program itself hands to a status line (reported in its repository). Anything else is not
recognised, which is unknown and never zero.
"""

import json
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from ..base import QuotaReading, QuotaWindow, ToolCall, ToolFailed
from ..common.run import run
from ..reasons import reason
from .isolation import is_signed_in

SOURCE = "agy_usage"
TOOL = "Antigravity"
GROUPS = {"gemini": "Gemini", "3p": "Claude · GPT"}
KINDS: dict[str, Literal["five_hour", "week"]] = {"5h": "five_hour", "weekly": "week"}


class AntigravityQuota:
    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        try:
            done = run(call, ["usage", "--json"], cwd=call.machine.home)
            if done.code != 0 and not is_signed_in(call):
                raise ToolFailed(reason("sign_in_needed", tool=TOOL))
            return parse(_json(done.out), now)
        except ToolFailed as exc:
            return QuotaReading(source=SOURCE, observed_at=now, error=exc.reason)


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None


def parse(answer: Any, now: datetime) -> QuotaReading:
    windows = [w for name, bucket in _buckets(answer) if (w := _window(name, bucket)) is not None]
    plan = answer.get("plan_tier") if isinstance(answer, Mapping) else None
    return QuotaReading(
        windows=windows,
        source=SOURCE,
        observed_at=now,
        plan=plan.strip()[:40] if isinstance(plan, str) and plan.strip() else None,
        error=None if windows else reason("quota_not_reported", tool=TOOL),
    )


def _buckets(value: Any) -> Iterator[tuple[str, Mapping[str, Any]]]:
    """Every named entry that says how much is left, wherever it is in the answer."""
    if not isinstance(value, Mapping):
        return
    for name, inside in value.items():
        if isinstance(inside, Mapping):
            if "remaining_fraction" in inside:
                yield str(name), inside
            else:
                yield from _buckets(inside)


def _window(name: str, bucket: Mapping[str, Any]) -> QuotaWindow | None:
    group, _, length = name.rpartition("-")
    left = bucket.get("remaining_fraction")
    if (
        length not in KINDS
        or isinstance(left, bool)
        or not isinstance(left, int | float)
        or not 0 <= left <= 1
    ):
        return None
    return QuotaWindow(
        kind=KINDS[length],
        scope=GROUPS.get(group, group)[:64],
        remaining=round(left * 100),
        resets_at=_time(bucket.get("reset_time")),
    )


def _time(value: object) -> datetime | None:
    try:
        found = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return found.astimezone(UTC) if found is not None and found.tzinfo is not None else None
