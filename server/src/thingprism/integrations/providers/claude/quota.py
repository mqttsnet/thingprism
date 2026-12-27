"""What is left of a Claude plan, as Claude Code itself reports it.

Two places, the newer one counts: what a running window writes down through its status line, and
Claude Code's own note of its last ``/usage``. When both are old, ``claude -p /usage`` is run: Claude
Code answers that itself, without a model and without using quota, and renews its sign-in if it has
to. Nothing here reads a token.

The ``/usage`` call is adapted from CC Switch (MIT, farion1231/cc-switch,
``services/claude_account/usage.rs``).
"""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from thingprism.core.schemas import Reason

from ..base import QuotaReading, QuotaWindow, ToolCall, ToolFailed
from ..common.files import read_json
from ..common.run import run
from ..reasons import reason
from .launch import STATUS_FILE
from .profile import profile_of

STATUS_LINE = "claude_status_line"
USAGE = "claude_usage"
FRESH = timedelta(minutes=3)
ARGS = (
    "-p", "/usage", "--output-format", "json", "--tools", "", "--strict-mcp-config",
    "--setting-sources", "", "--no-session-persistence",
)  # fmt: skip
QUIET = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "DISABLE_AUTOUPDATER": "1",
}
Kind = Literal["five_hour", "week"]
WINDOWS: tuple[tuple[str, Kind, str], ...] = (
    ("five_hour", "five_hour", ""),
    ("seven_day", "week", ""),
    ("seven_day_opus", "week", "Opus"),
    ("seven_day_sonnet", "week", "Sonnet"),
)


class ClaudeQuota:
    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        known = self._known(call)
        if known is not None and now - known.observed_at < FRESH:
            return known
        error: Reason | None = None
        try:
            env = {k: v for k, v in call.env.items() if k != "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"}
            done = run(
                ToolCall(
                    program=call.program, homes=call.homes, env=env | QUIET, machine=call.machine,
                    timeout=call.timeout, tool=call.tool,
                ),
                ARGS,
            )  # fmt: skip
            error = _said(done.out + done.err)
        except ToolFailed as exc:
            error = exc.reason
        newer = self._known(call)
        if newer is not None and (known is None or newer.observed_at > known.observed_at):
            return newer
        error = error or reason("quota_not_reported", tool="Claude Code")
        if known is None:
            return QuotaReading(source=USAGE, observed_at=now, error=error)
        return known.model_copy(update={"error": error})

    @staticmethod
    def _known(call: ToolCall) -> QuotaReading | None:
        readings = [
            _status_line(call.homes.used / STATUS_FILE),
            _cached(profile_of(call.homes, call.machine)),
        ]
        return max((r for r in readings if r is not None), key=lambda r: r.observed_at, default=None)


def _status_line(path: Path) -> QuotaReading | None:
    try:
        at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return None
    value = read_json(path)
    limits = value.get("rate_limits") if isinstance(value, dict) else None
    if not isinstance(limits, Mapping):
        return None
    return parse(limits, at, source=STATUS_LINE, used="used_percentage")


def _cached(profile: Path) -> QuotaReading | None:
    value = read_json(profile)
    cached = value.get("cachedUsageUtilization") if isinstance(value, dict) else None
    if not isinstance(value, dict) or not isinstance(cached, dict):
        return None
    account = value.get("oauthAccount") or {}
    if cached.get("accountUuid") != account.get("accountUuid"):
        return None  # left over from another account that was signed in here
    limits, at = cached.get("utilization"), cached.get("fetchedAtMs")
    if not isinstance(limits, Mapping) or not isinstance(at, int | float):
        return None
    return parse(limits, datetime.fromtimestamp(at / 1000, UTC), source=USAGE, used="utilization")


def parse(limits: Mapping[str, Any], at: datetime, *, source: str, used: str) -> QuotaReading | None:
    windows: list[QuotaWindow] = []
    for name, kind, scope in WINDOWS:
        window = limits.get(name)
        if not isinstance(window, Mapping):
            continue
        percent = window.get(used)
        windows.append(
            QuotaWindow(
                kind=kind,
                scope=scope,
                remaining=round(min(100, max(0, 100 - percent)))
                if isinstance(percent, int | float)
                else None,
                resets_at=_time(window.get("resets_at")),
            )
        )
    return QuotaReading(windows=windows, source=source, observed_at=at) if windows else None


def _time(value: object) -> datetime | None:
    try:
        if isinstance(value, int | float):
            return datetime.fromtimestamp(value, UTC)
        if isinstance(value, str):
            at = datetime.fromisoformat(value)
            return at if at.tzinfo else at.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError):
        pass
    return None


def _said(output: str) -> Reason | None:
    text = output.lower()
    if "/login" in text or "not logged in" in text or "authentication_error" in text or "401" in text:
        return reason("sign_in_needed", tool="Claude Code")
    if "enotfound" in text or "econnrefused" in text or "etimedout" in text or "fetch failed" in text:
        return reason("vendor_unreachable", vendor="Anthropic")
    return None
