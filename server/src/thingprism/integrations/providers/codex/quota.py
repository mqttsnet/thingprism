"""What is left of a Codex plan, from ``account/rateLimits/read``."""

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from ..base import QuotaReading, QuotaWindow, Resets, ToolCall, ToolFailed
from ..reasons import reason
from .app_server import AppServer, RpcError
from .errors import explain
from .isolation import read_workspace

SOURCE = "codex_app_server"
Kind = Literal["five_hour", "day", "week", "month"]


class CodexQuota:
    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        try:
            with AppServer(call) as server:
                return read_quota(server, now)
        except RpcError as exc:
            return QuotaReading(source=SOURCE, observed_at=now, error=explain(exc))
        except ToolFailed as exc:
            return QuotaReading(source=SOURCE, observed_at=now, error=exc.reason)


def read_quota(server: AppServer, now: datetime) -> QuotaReading:
    reading = parse(server.request("account/rateLimits/read"), now)
    return reading.model_copy(update={"workspace": read_workspace(server)[0]})


def parse(answer: Mapping[str, Any], now: datetime) -> QuotaReading:
    main = answer.get("rateLimits") or {}
    by_id = answer.get("rateLimitsByLimitId") or {}
    windows = _windows(main, scope="")
    for limit_id, limit in by_id.items():
        if isinstance(limit, Mapping) and limit_id != main.get("limitId"):
            windows += _windows(limit, scope=str(limit.get("limitName") or limit_id)[:64], credits=False)
    plan = main.get("planType")
    error = None
    if not windows:
        error = reason("quota_not_reported", tool="Codex")
    return QuotaReading(
        windows=windows,
        source=SOURCE,
        observed_at=now,
        plan=str(plan).title() if plan and plan != "unknown" else None,
        resets=_resets(answer.get("rateLimitResetCredits")),
        error=error,
    )


def _resets(said: object) -> Resets | None:
    """The resets OpenAI has given this account. The rows may be missing, or fewer than the number says; the
    number counts."""
    count = said.get("availableCount") if isinstance(said, Mapping) else None
    if not isinstance(said, Mapping) or not isinstance(count, int) or count < 0:
        return None
    rows = [row for row in said.get("credits") or [] if isinstance(row, Mapping)]
    ends = [row.get("expiresAt") for row in rows if row.get("status", "available") == "available"]
    return Resets(
        count=count,
        until=sorted(datetime.fromtimestamp(at, UTC) for at in ends if isinstance(at, int | float)),
    )


def _windows(limit: Mapping[str, Any], *, scope: str, credits: bool = True) -> list[QuotaWindow]:
    found: list[QuotaWindow] = []
    for name in ("primary", "secondary"):
        window = limit.get(name)
        if not isinstance(window, Mapping):
            continue
        used = window.get("usedPercent")
        resets = window.get("resetsAt")
        found.append(
            QuotaWindow(
                kind=_kind(window.get("windowDurationMins"), name),
                scope=scope,
                remaining=None if not isinstance(used, int | float) else round(min(100, max(0, 100 - used))),
                resets_at=datetime.fromtimestamp(resets, UTC) if isinstance(resets, int | float) else None,
            )
        )
    money = limit.get("credits")
    if credits and isinstance(money, Mapping) and money.get("hasCredits"):
        amount = "不限" if money.get("unlimited") else money.get("balance")
        found.append(QuotaWindow(kind="credits", scope=scope, amount=str(amount)[:64] if amount else None))
    return found


def _kind(minutes: object, name: str) -> Kind:
    if not isinstance(minutes, int | float):
        return "five_hour" if name == "primary" else "week"
    if minutes <= 12 * 60:
        return "five_hour"
    if minutes <= 2 * 24 * 60:
        return "day"
    return "week" if minutes <= 10 * 24 * 60 else "month"
