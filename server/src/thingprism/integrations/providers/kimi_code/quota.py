"""What is left of a Kimi plan, from the local server of Kimi Code.

The answer has a window for five hours, one for seven days and two for the month (everything together, and
Kimi Code alone), each with the part that was used. Whatever is not recognised is unknown, never zero.

It is asked only when a person wants to know (``call.asked``), and at most once in five minutes for an
account: the page that described this way has been taken offline, so it is not documented any more. Kimi Code
notes nothing about its quota down by itself, so in between the last reading stays, with its age.
"""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from thingprism.core.reasons import register_reasons

from ..base import QuotaReading, QuotaWindow, ToolCall, ToolFailed
from ..reasons import reason
from .local_server import LocalServer

register_reasons(
    {
        "quota_when_asked": "{tool} 的额度只在你点「刷新」的时候读取",
        "quota_asked_lately": "{tool} 的额度最多 5 分钟读一次，过一会儿再点「刷新」",
    }
)

SOURCE = "kimi_local_server"
ASKED_EVERY = timedelta(minutes=5)
PATH = "/api/v1/oauth/usage"
SHORT: tuple[tuple[str, Literal["five_hour", "week"]], ...] = (("limit5h", "five_hour"), ("limit7d", "week"))


class KimiQuota:
    def __init__(self) -> None:
        self._asked: dict[Path, datetime] = {}

    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        if not call.asked:
            return QuotaReading(
                source=SOURCE, observed_at=now, error=reason("quota_when_asked", tool="Kimi Code")
            )
        before = self._asked.get(call.homes.used)
        if before is not None and now - before < ASKED_EVERY:
            why = reason("quota_asked_lately", tool="Kimi Code")
            return QuotaReading(source=SOURCE, observed_at=now, error=why)
        self._asked[call.homes.used] = now
        try:
            with LocalServer(call) as server:
                answer = server.get(PATH)
        except ToolFailed as exc:
            return QuotaReading(source=SOURCE, observed_at=now, error=exc.reason)
        return parse(answer or {}, now)


def parse(answer: Mapping[str, Any], now: datetime) -> QuotaReading:
    data = answer.get("data")
    data = data if isinstance(data, Mapping) else answer
    if data.get("kind") == "error":
        signed_out = data.get("status") in (401, 403)
        why = (
            reason("sign_in_needed", tool="Kimi Code") if signed_out else reason("vendor_busy", vendor="Kimi")
        )
        return QuotaReading(source=SOURCE, observed_at=now, error=why)
    quota = data.get("quota")
    quota = quota if isinstance(quota, Mapping) else {}
    windows = _windows(quota.get("usages"))
    money = _balance(quota.get("extraUsage"))
    if money is not None:
        windows.append(QuotaWindow(kind="credits", amount=money))
    return QuotaReading(
        windows=windows,
        source=SOURCE,
        observed_at=now,
        error=None if windows else reason("quota_not_reported", tool="Kimi Code"),
    )


def _windows(usages: object) -> list[QuotaWindow]:
    if not isinstance(usages, Mapping):
        return []
    found: list[QuotaWindow] = []
    for name, kind in SHORT:
        window = usages.get(name)
        if isinstance(window, Mapping):
            found.append(QuotaWindow(kind=kind, remaining=_left(window), resets_at=_resets(window)))
    # Two pots for one month: work stops when the first of them is empty, so that one is shown.
    months = [w for w in (usages.get("monthTotal"), usages.get("monthCode")) if isinstance(w, Mapping)]
    known = [w for w in months if _left(w) is not None] or months[:1]
    if known:
        scarce = min(known, key=lambda w: _left(w) or 0)
        found.append(QuotaWindow(kind="month", remaining=_left(scarce), resets_at=_resets(scarce)))
    return found


def _left(window: Mapping[str, Any]) -> int | None:
    used = window.get("usedRatio")
    if not isinstance(used, int | float) or isinstance(used, bool):
        return None
    left = round(100 * (1 - min(1.0, max(0.0, used))))
    return left if used >= 1 else max(1, left)  # a little is not nothing


def _resets(window: Mapping[str, Any]) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(window.get("resetAt")))
    except ValueError:
        return None
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)


def _balance(extra: object) -> str | None:
    if not isinstance(extra, Mapping):
        return None
    cents = extra.get("balanceCents")
    if not isinstance(cents, int) or isinstance(cents, bool):
        return None
    return f"{cents / 100:.2f} {str(extra.get('currency') or '')[:8]}".strip()
