"""Tokens of GitHub Copilot CLI sessions, from ``session-state/<id>/events.jsonl``.

Uses durable per-request ``session.usage_record`` events when present, and falls back to cumulative
``session.shutdown`` ``modelMetrics`` deltas for earlier CLI versions that did not write per-request
records. ``inputTokens`` includes ``cacheReadTokens`` and ``cacheWriteTokens``, so those are subtracted
out to obtain non-cached input.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.jsonl import follow

FILES = ("session-state/*/events.jsonl",)
MARKS = (
    b'"session.start"',
    b'"session.context_changed"',
    b'"session.model_change"',
    b'"session.usage_record"',
    b'"session.shutdown"',
)


class CopilotUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        return follow(home, FILES, cursor, limit, parse, wanted=lambda line: any(m in line for m in MARKS))


def parse(line: dict[str, Any], state: dict[str, Any], memory: dict[str, Any]) -> UsageRecord | None:
    kind = line.get("type")
    data = line.get("data")
    if not isinstance(data, Mapping):
        return None
    if kind == "session.start":
        if isinstance(data.get("sessionId"), str) and data["sessionId"]:
            state["session_id"] = data["sessionId"]
        ctx = data.get("context")
        if isinstance(ctx, Mapping):
            cwd = ctx.get("cwd") or ctx.get("gitRoot")
            if isinstance(cwd, str) and cwd:
                state["cwd"] = cwd
        selected = data.get("selectedModel")
        if isinstance(selected, str) and selected:
            state["model"] = selected
        return None
    if kind == "session.context_changed":
        if isinstance(data.get("cwd"), str) and data["cwd"]:
            state["cwd"] = data["cwd"]
        return None
    if kind == "session.model_change":
        if isinstance(data.get("newModel"), str) and data["newModel"]:
            state["model"] = data["newModel"]
        return None
    if kind == "session.usage_record":
        state["has_records"] = True
        return _usage_record(line, data, state)
    if kind == "session.shutdown" and not state.get("has_records"):
        return _shutdown_fallback(line, data, state)
    return None


def _usage_record(
    line: Mapping[str, Any], data: Mapping[str, Any], state: Mapping[str, Any]
) -> UsageRecord | None:
    usage = data.get("usage")
    if not isinstance(usage, Mapping):
        return None
    tokens = count(usage)
    if tokens is None or tokens.total == 0:
        return None
    at = _timestamp(line.get("timestamp"))
    if at is None:
        return None
    session_id = str(state.get("session_id") or "")
    event_id = str(line.get("id") or "")
    req_id = usage.get("serviceRequestId")
    if isinstance(req_id, str) and req_id:
        external_id = req_id[:200]
    elif event_id:
        external_id = f"copilot:{session_id}:{event_id}"[:200]
    else:
        return None
    model = _first_str(usage, ("model", "copilot_usage_model", "modelDisplayName")) or (
        state.get("model") if isinstance(state.get("model"), str) else None
    )
    cwd = state.get("cwd") if isinstance(state.get("cwd"), str) else None
    return UsageRecord(
        external_id=external_id,
        at=at,
        model=model[:120] if model else None,
        conversation_id=session_id[:128] if session_id else None,
        project=cwd[:1024] if cwd else None,
        tokens=tokens,
        raw=_figures(usage),
    )


def _shutdown_fallback(
    line: Mapping[str, Any], data: Mapping[str, Any], state: dict[str, Any]
) -> UsageRecord | None:
    metrics = data.get("modelMetrics")
    if not isinstance(metrics, Mapping) or not metrics:
        return None
    at = _timestamp(line.get("timestamp"))
    if at is None:
        return None
    prev: dict[str, dict[str, int]] = state.setdefault("shutdown_totals", {})
    delta_in = delta_cr = delta_cw = delta_out = delta_r = 0
    has_reasoning = False
    chosen_model: str | None = None
    for model_name, entry in metrics.items():
        if not isinstance(entry, Mapping):
            continue
        usage = entry.get("usage")
        if not isinstance(usage, Mapping):
            continue
        tokens = count(usage)
        if tokens is None:
            continue
        old = prev.get(str(model_name)) or {}
        d_in = max(0, tokens.input - int(old.get("input", 0)))
        d_cr = max(0, tokens.cache_read - int(old.get("cache_read", 0)))
        d_cw = max(0, tokens.cache_write - int(old.get("cache_write", 0)))
        d_out = max(0, tokens.output - int(old.get("output", 0)))
        d_r = max(0, (tokens.reasoning or 0) - int(old.get("reasoning", 0)))
        prev[str(model_name)] = {
            "input": tokens.input,
            "cache_read": tokens.cache_read,
            "cache_write": tokens.cache_write,
            "output": tokens.output,
            "reasoning": tokens.reasoning or 0,
        }
        if d_in + d_cr + d_cw + d_out > 0:
            chosen_model = chosen_model or str(model_name)
            delta_in += d_in
            delta_cr += d_cr
            delta_cw += d_cw
            delta_out += d_out
            if tokens.reasoning is not None:
                has_reasoning = True
                delta_r += d_r
    total = TokenCount.of(
        input=delta_in,
        cache_read=delta_cr,
        cache_write=delta_cw,
        output=delta_out,
        reasoning=delta_r if has_reasoning else None,
    )
    if total.total == 0:
        return None
    session_id = str(state.get("session_id") or "")
    event_id = str(line.get("id") or int(at.timestamp() * 1000))
    cwd = state.get("cwd") if isinstance(state.get("cwd"), str) else None
    return UsageRecord(
        external_id=f"copilot:{session_id}:shutdown:{event_id}"[:200],
        at=at,
        model=chosen_model[:120] if chosen_model else None,
        conversation_id=session_id[:128] if session_id else None,
        project=cwd[:1024] if cwd else None,
        tokens=total,
        raw={"shutdown": True},
    )


def count(usage: Mapping[str, Any]) -> TokenCount | None:
    """``inputTokens`` includes ``cacheReadTokens`` and ``cacheWriteTokens``. ``outputTokens``
    typically includes ``reasoningTokens`` unless ``tokenDetails`` lists reasoning separately."""
    try:
        whole_in = max(0, int(usage.get("inputTokens") or 0))
        cache_read = max(0, int(usage.get("cacheReadTokens") or 0))
        cache_write = max(0, int(usage.get("cacheWriteTokens") or 0))
        out_raw = max(0, int(usage.get("outputTokens") or 0))
        has_reasoning = "reasoningTokens" in usage and usage.get("reasoningTokens") is not None
        reasoning = max(0, int(usage.get("reasoningTokens") or 0))
        fresh_in = _fresh_input_from_details(usage)
        inp = fresh_in if fresh_in is not None else max(0, whole_in - cache_read - cache_write)
        output = out_raw
        if has_reasoning and _reasoning_separate_in_details(usage, out_raw, reasoning):
            output = out_raw + reasoning
        return TokenCount.of(
            input=inp,
            cache_read=cache_read,
            cache_write=cache_write,
            output=output,
            reasoning=reasoning if has_reasoning else None,
        )
    except (TypeError, ValueError):
        return None


def _fresh_input_from_details(usage: Mapping[str, Any]) -> int | None:
    copilot_usage = usage.get("copilotUsage")
    if not isinstance(copilot_usage, Mapping):
        return None
    details = copilot_usage.get("tokenDetails")
    if not isinstance(details, list):
        return None
    for item in details:
        if isinstance(item, Mapping) and item.get("tokenType") == "input":
            val = item.get("tokenCount")
            if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                return val
    return None


def _reasoning_separate_in_details(usage: Mapping[str, Any], out_raw: int, reasoning: int) -> bool:
    if reasoning <= 0:
        return False
    copilot_usage = usage.get("copilotUsage")
    if not isinstance(copilot_usage, Mapping):
        return False
    details = copilot_usage.get("tokenDetails")
    if not isinstance(details, list):
        return False
    types = {
        str(item.get("tokenType") or "").lower(): int(item.get("tokenCount") or 0)
        for item in details
        if isinstance(item, Mapping) and isinstance(item.get("tokenCount"), int)
    }
    return "reasoning" in types and types.get("output") == out_raw and out_raw < reasoning


def _first_str(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        val = mapping.get(key)
        if isinstance(val, str) and val:
            return val
    return None


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _figures(usage: Mapping[str, Any]) -> dict[str, Any]:
    return {str(k): v for k, v in usage.items() if isinstance(v, int | float) and not isinstance(v, bool)}
