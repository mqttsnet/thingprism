"""What is left of a Grok Build plan, from its own ACP stdio interface.

Spawns ``grok agent stdio``, sends newline-delimited JSON-RPC 2.0 ``initialize`` followed by
``_x.ai/billing``, and parses the returned ``BillingConfigResponse``. When an installation returns
JSON-RPC ``-32601`` (method not found), falls back to ``grok usage --json``. ThingPrism never reads
``auth.json`` or browser cookies.
"""

import json
import threading
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from ..base import QuotaReading, QuotaWindow, ToolCall, ToolFailed
from ..common.run import Output, end_tree, run, spawn
from ..reasons import reason

SOURCE = "grok_acp"
SOURCE_CLI = "grok_usage"
TOOL = "Grok Build"
METHOD_NOT_FOUND = -32601


class _MethodMissing(Exception):
    pass


class GrokQuota:
    def read(self, call: ToolCall, now: datetime) -> QuotaReading:
        try:
            answer = _ask_acp(call)
            return parse_billing(answer, now)
        except _MethodMissing:
            return _ask_usage_json(call, now)
        except ToolFailed as exc:
            return QuotaReading(source=SOURCE, observed_at=now, error=exc.reason)


def _ask_acp(call: ToolCall) -> Mapping[str, Any]:
    arrived = threading.Condition()
    answers: dict[int, dict[str, Any]] = {}

    def on_line(text: str) -> None:
        if not text.startswith("{"):
            return
        try:
            msg = json.loads(text)
        except ValueError:
            return
        if isinstance(msg, dict) and isinstance(msg.get("id"), int):
            with arrived:
                answers[msg["id"]] = msg
                arrived.notify_all()

    process = spawn(call.program, ["agent", "stdio"], env=call.env, tool=call.tool, cwd=call.homes.used)
    output = Output(process, on_line)
    try:
        stdin = process.stdin
        if stdin is None:
            raise ToolFailed(reason("tool_answer", tool=TOOL))

        def send(req: dict[str, Any]) -> None:
            try:
                stdin.write((json.dumps(req) + "\n").encode())
                stdin.flush()
            except OSError as exc:
                raise ToolFailed(reason("tool_answer", tool=TOOL)) from exc

        def wait_for(req_id: int) -> dict[str, Any]:
            deadline = time.monotonic() + call.timeout
            with arrived:
                while req_id not in answers:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise ToolFailed(reason("tool_timeout", tool=TOOL))
                    if process.poll() is not None:
                        break
                    arrived.wait(min(0.1, left))
                if req_id in answers:
                    return answers.pop(req_id)
            raise ToolFailed(reason("quota_not_reported", tool=TOOL))

        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "1",
                    "clientCapabilities": {
                        "fs": {"readTextFile": False, "writeTextFile": False},
                        "terminal": False,
                    },
                },
            }
        )
        init_reply = wait_for(1)
        if "error" in init_reply:
            _raise_rpc_error(init_reply["error"])

        send({"jsonrpc": "2.0", "id": 2, "method": "_x.ai/billing", "params": {}})
        billing_reply = wait_for(2)
        if "error" in billing_reply:
            _raise_rpc_error(billing_reply["error"])
        result = billing_reply.get("result")
        if not isinstance(result, Mapping):
            raise ToolFailed(reason("quota_not_reported", tool=TOOL))
        return result
    finally:
        end_tree(process, grace=1.0)
        output.join()


def _raise_rpc_error(error: Any) -> None:
    if not isinstance(error, Mapping):
        raise ToolFailed(reason("quota_not_reported", tool=TOOL))
    code = int(error.get("code") or 0)
    message = str(error.get("message") or "").lower()
    if code == METHOD_NOT_FOUND:
        raise _MethodMissing()
    if (
        code in (401, 403)
        or "sign in" in message
        or "unauthenticated" in message
        or "unauthorized" in message
    ):
        raise ToolFailed(reason("sign_in_needed", tool=TOOL))
    raise ToolFailed(reason("quota_not_reported", tool=TOOL))


def _ask_usage_json(call: ToolCall, now: datetime) -> QuotaReading:
    try:
        done = run(call, ["usage", "--json"], cwd=call.homes.used)
    except ToolFailed as exc:
        return QuotaReading(source=SOURCE_CLI, observed_at=now, error=exc.reason)
    try:
        data = json.loads(done.out)
    except ValueError:
        text = (done.out + done.err).lower()
        if "sign in" in text or "login" in text or "401" in text:
            return QuotaReading(source=SOURCE_CLI, observed_at=now, error=reason("sign_in_needed", tool=TOOL))
        return QuotaReading(source=SOURCE_CLI, observed_at=now, error=reason("quota_not_reported", tool=TOOL))
    return parse_usage_json(data, now)


def parse_billing(answer: Mapping[str, Any], now: datetime) -> QuotaReading:
    config = answer.get("config")
    config = config if isinstance(config, Mapping) else answer
    windows: list[QuotaWindow] = []

    used_pct = config.get("creditUsagePercent")
    raw_period = config.get("currentPeriod")
    period: Mapping[str, Any] = raw_period if isinstance(raw_period, Mapping) else {}
    kind = _period_kind(period.get("type"))
    resets = _time(period.get("end") or config.get("billingPeriodEnd"))

    if isinstance(used_pct, int | float) and not isinstance(used_pct, bool):
        remaining = round(min(100, max(0, 100 - used_pct)))
        windows.append(QuotaWindow(kind=kind, remaining=remaining, resets_at=resets))
    else:
        limit_val = _val(config.get("monthlyLimit"))
        used_val = _val(config.get("used"))
        if limit_val is not None and limit_val > 0 and used_val is not None:
            remaining = round(min(100, max(0, (1 - used_val / limit_val) * 100)))
            windows.append(QuotaWindow(kind="month", remaining=remaining, resets_at=resets))

    prepaid = _val(config.get("prepaidBalance"))
    if prepaid is not None:
        windows.append(QuotaWindow(kind="credits", amount=f"{prepaid / 100:.2f} USD"))

    plan = answer.get("subscription_tier") or answer.get("subscriptionTier") or config.get("subscriptionTier")
    return QuotaReading(
        windows=windows,
        source=SOURCE,
        observed_at=now,
        plan=plan.strip()[:40] if isinstance(plan, str) and plan.strip() else None,
        error=None if windows else reason("quota_not_reported", tool=TOOL),
    )


def parse_usage_json(data: Any, now: datetime) -> QuotaReading:
    if not isinstance(data, Mapping):
        return QuotaReading(source=SOURCE_CLI, observed_at=now, error=reason("quota_not_reported", tool=TOOL))
    if data.get("status") != "ok" or data.get("partialFailure") is not None:
        return QuotaReading(source=SOURCE_CLI, observed_at=now, error=reason("quota_not_reported", tool=TOOL))
    used_pct = data.get("usedPercent")
    windows: list[QuotaWindow] = []
    if isinstance(used_pct, int | float) and not isinstance(used_pct, bool):
        windows.append(
            QuotaWindow(
                kind=_period_kind(data.get("period")),
                remaining=round(min(100, max(0, 100 - used_pct))),
                resets_at=_time(data.get("resetsAt")),
            )
        )
    plan = data.get("plan")
    return QuotaReading(
        windows=windows,
        source=SOURCE_CLI,
        observed_at=now,
        plan=plan.strip()[:40] if isinstance(plan, str) and plan.strip() else None,
        error=None if windows else reason("quota_not_reported", tool=TOOL),
    )


def _period_kind(value: Any) -> Literal["week", "month"]:
    text = str(value or "").lower()
    if "week" in text:
        return "week"
    return "month"


def _val(obj: Any) -> float | None:
    if isinstance(obj, int | float) and not isinstance(obj, bool):
        return float(obj)
    if isinstance(obj, Mapping):
        inner = obj.get("val")
        if isinstance(inner, int | float) and not isinstance(inner, bool):
            return float(inner)
    return None


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
