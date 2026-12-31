"""What is left of a GitHub Copilot plan, from its own headless SDK JSON-RPC server.

Invokes ``copilot --headless --no-auto-update --stdio`` and sends a single ``account.getQuota``
request over ``Content-Length`` framed JSON-RPC 2.0, as the SDK does. That is the documented way ("Usage and
billing" of the Copilot SDK, docs.github.com), and opens no session. Copilot uses its own sign-in; ThingPrism
never reads a GitHub OAuth token or calls internal GitHub endpoints directly.
"""

import json
import threading
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from ..base import QuotaReading, QuotaWindow, ToolCall, ToolFailed
from ..common.run import end_tree, spawn
from ..reasons import reason

SOURCE = "copilot_rpc"
TOOL = "GitHub Copilot"
ARGS = ("--headless", "--no-auto-update", "--stdio")
SCOPES = {
    "premium_interactions": "Premium",
    "chat": "Chat",
    "completions": "Completions",
}


class CopilotQuota:
    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        try:
            answer = _ask_quota(call)
        except ToolFailed as exc:
            return QuotaReading(source=SOURCE, observed_at=now, error=exc.reason)
        return parse(answer, now)


def _ask_quota(call: ToolCall) -> Mapping[str, Any]:
    process = spawn(call.program, ARGS, env=call.env, tool=call.tool, cwd=call.machine.home)
    result_box: dict[str, Any] = {}
    err_box: list[str] = []

    def reader() -> None:
        if process.stdout is None:
            return
        while True:
            msg = _read_frame(process.stdout)
            if msg is None:
                return
            if msg.get("id") == 1:
                result_box["msg"] = msg
                return

    thread = threading.Thread(target=reader, name="copilot-rpc-read", daemon=True)
    thread.start()
    try:
        if process.stdin is None:
            raise ToolFailed(reason("tool_answer", tool=TOOL))
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "account.getQuota", "params": {}}).encode()
        frame = f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload
        try:
            process.stdin.write(frame)
            process.stdin.flush()
        except OSError as exc:
            err_box.append(str(exc))
            raise ToolFailed(reason("tool_answer", tool=TOOL)) from exc
        deadline = time.monotonic() + call.timeout
        while thread.is_alive() and time.monotonic() < deadline:
            thread.join(min(0.1, max(0.0, deadline - time.monotonic())))
        if thread.is_alive():
            raise ToolFailed(reason("tool_timeout", tool=TOOL))
    finally:
        end_tree(process, grace=1.0)
        thread.join(1.0)

    msg = result_box.get("msg")
    if not isinstance(msg, Mapping):
        raise ToolFailed(reason("quota_not_reported", tool=TOOL))
    if "error" in msg and isinstance(msg["error"], Mapping):
        error = msg["error"]
        code = int(error.get("code") or 0)
        text = str(error.get("message") or "").lower()
        if code in (401, 403) or "sign in" in text or "not authenticated" in text or "unauthorized" in text:
            raise ToolFailed(reason("sign_in_needed", tool=TOOL))
        raise ToolFailed(reason("quota_not_reported", tool=TOOL))
    res = msg.get("result")
    if not isinstance(res, Mapping):
        raise ToolFailed(reason("quota_not_reported", tool=TOOL))
    return res


def _read_frame(stream: Any) -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        raw = stream.readline()
        if not raw:
            return None
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            if headers:
                break
            continue
        if line.startswith("{"):
            # Fallback if a build writes newline-delimited JSON instead of Content-Length framing.
            try:
                parsed = json.loads(line)
                return parsed if isinstance(parsed, dict) else None
            except ValueError:
                continue
        key, sep, val = line.partition(":")
        if sep:
            headers[key.strip().lower()] = val.strip()
    length_str = headers.get("content-length")
    if not length_str or not length_str.isdigit():
        return None
    body = stream.read(int(length_str))
    if not body:
        return None
    try:
        parsed = json.loads(body.decode("utf-8", errors="replace"))
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def parse(answer: Mapping[str, Any], now: datetime) -> QuotaReading:
    windows: list[QuotaWindow] = []
    snapshots = answer.get("quotaSnapshots")
    if isinstance(snapshots, Mapping):
        for bucket_name, snap in snapshots.items():
            if not isinstance(snap, Mapping):
                continue
            window = _snapshot_window(str(bucket_name), snap)
            if window is not None:
                windows.append(window)
    if not windows:
        meters = answer.get("meters")
        if isinstance(meters, list):
            for meter in meters:
                if not isinstance(meter, Mapping):
                    continue
                window = _meter_window(meter)
                if window is not None:
                    windows.append(window)
    return QuotaReading(
        windows=windows,
        source=SOURCE,
        observed_at=now,
        error=None if windows else reason("quota_not_reported", tool=TOOL),
    )


def _snapshot_window(name: str, snap: Mapping[str, Any]) -> QuotaWindow | None:
    if snap.get("isUnlimitedEntitlement") is True or snap.get("entitlementRequests") == -1:
        return None
    pct = snap.get("remainingPercentage")
    if isinstance(pct, int | float) and not isinstance(pct, bool):
        remaining: int | None = round(min(100, max(0, pct)))
    else:
        ent = snap.get("entitlementRequests")
        used = snap.get("usedRequests")
        if (
            isinstance(ent, int | float)
            and not isinstance(ent, bool)
            and ent > 0
            and isinstance(used, int | float)
            and not isinstance(used, bool)
        ):
            remaining = round(min(100, max(0, (1 - used / ent) * 100)))
        else:
            remaining = None
    if remaining is None:
        return None
    return QuotaWindow(
        kind="month",
        scope=SCOPES.get(name, name)[:64],
        remaining=remaining,
        resets_at=_time(snap.get("resetDate")),
    )


def _meter_window(meter: Mapping[str, Any]) -> QuotaWindow | None:
    if meter.get("unlimited") is True:
        return None
    name = str(meter.get("name") or meter.get("id") or "")
    pct = meter.get("remainingPercentage")
    if not isinstance(pct, int | float) or isinstance(pct, bool):
        return None
    return QuotaWindow(
        kind="month",
        scope=SCOPES.get(name, name)[:64],
        remaining=round(min(100, max(0, pct))),
        resets_at=_time(meter.get("resetDate") or meter.get("resetsAt")),
    )


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
