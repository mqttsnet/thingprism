"""What is left of a Claude plan, as Claude Code itself reports it.

By itself only from what is documented or already there, the newer one counts: the ``rate_limits`` that a
running window hands to its status line (https://code.claude.com/docs/en/statusline), and Claude Code's
own note of its last ``/usage``. Nothing is started for it, so an account nobody uses keeps its last
reading, with its age.

When a person asks for it (``call.asked``), ``claude -p /usage`` is run, at most once in five minutes.
That is not documented: https://code.claude.com/docs/en/commands marks the commands that work with ``-p``,
and /usage is not among them. Versions known so far answer it themselves, without a model. One that does
not know it would send "/usage" to a model as a question, and since June 2026 ``claude -p`` is paid for
apart from the plan (https://code.claude.com/docs/en/headless). So the answer is looked at: if it says
that a model was asked, this way is over for that version on this computer.

Nothing here reads a token. The call is adapted from CC Switch (MIT, farion1231/cc-switch,
``services/claude_account/usage.rs``).
"""

import json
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
ASKED_EVERY = timedelta(minutes=5)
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
    def __init__(self) -> None:
        self._asked: dict[Path, datetime] = {}

    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        known = self._known(call)
        if known is not None and now - known.observed_at < FRESH:
            return known
        before = self._asked.get(call.homes.used)
        if not call.asked or (before is not None and now - before < ASKED_EVERY):
            why = reason("quota_when_used", tool=call.tool)
            return known or QuotaReading(source=USAGE, observed_at=now, error=why)
        self._asked[call.homes.used] = now
        return self._ask(call, now, known)

    def _ask(self, call: ToolCall, now: datetime, known: QuotaReading | None) -> QuotaReading:
        error: Reason | None = None
        cost = False
        try:
            env = {k: v for k, v in call.env.items() if k != "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"}
            done = run(
                ToolCall(
                    program=call.program, homes=call.homes, env=env | QUIET, machine=call.machine,
                    timeout=call.timeout, tool=call.tool,
                ),
                ARGS,
            )  # fmt: skip
            error, cost = _said(done.out + done.err), asked_a_model(done.out)
        except ToolFailed as exc:
            error = exc.reason
        newer = self._known(call)
        if newer is not None and (known is None or newer.observed_at > known.observed_at):
            return newer.model_copy(update={"asked_a_model": cost})
        error = error or reason("quota_not_reported", tool="Claude Code")
        if known is None:
            return QuotaReading(source=USAGE, observed_at=now, error=error, asked_a_model=cost)
        return known.model_copy(update={"error": error, "asked_a_model": cost})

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


def asked_a_model(output: str) -> bool:
    """Whether the answer of ``claude -p`` says that it cost something: a turn, a token, money."""
    try:
        answer = json.loads(output)
    except ValueError:
        return False
    if isinstance(answer, list):  # every message, the result last
        answer = answer[-1] if answer else None
    if not isinstance(answer, dict):
        return False
    usage = answer.get("usage")
    counts = [answer.get("num_turns"), answer.get("total_cost_usd")]
    counts += [usage.get(k) for k in usage if str(k).endswith("tokens")] if isinstance(usage, dict) else []
    return bool(answer.get("modelUsage")) or any(isinstance(n, int | float) and n > 0 for n in counts)
