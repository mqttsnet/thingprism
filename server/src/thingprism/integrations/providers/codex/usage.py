"""Tokens of Codex conversations, from the ``token_count`` events in its own files.

Such an event carries running totals and the figures of the last request. The last request is what
is counted. It has no id of its own, so one is made of the conversation it began in and the
running totals: a fork, a copy or a repeated event has the same ones and is counted once.

Codex may compress what nobody has gone on with for a week (``codex-rs/rollout/src/compression.rs``).
"""

import hashlib
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.jsonl import follow

FILES = (
    "sessions/**/rollout-*.jsonl",
    "sessions/**/rollout-*.jsonl.zst",
    "archived_sessions/**/rollout-*.jsonl",
    "archived_sessions/**/rollout-*.jsonl.zst",
)
MARKS = (b'"token_count"', b'"session_meta"', b'"turn_context"')


class CodexUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        return follow(home, FILES, cursor, limit, parse, wanted=lambda line: any(m in line for m in MARKS))


def parse(line: dict[str, Any], state: dict[str, Any], memory: dict[str, Any]) -> UsageRecord | None:
    payload = line.get("payload")
    if not isinstance(payload, dict):
        return None
    kind = line.get("type")
    if kind == "session_meta":
        _begin(payload, state, memory)
        return None
    if kind == "turn_context":
        state["model"] = payload.get("model") or state.get("model")
        state["cwd"] = payload.get("cwd") or state.get("cwd")
        return None
    if kind != "event_msg" or payload.get("type") != "token_count":
        return None
    info = payload.get("info")
    if not isinstance(info, dict) or "root" not in state:
        return None
    last, total = info.get("last_token_usage"), info.get("total_token_usage")
    if not isinstance(last, dict) or not isinstance(total, dict):
        return None
    tokens = count(last)
    if tokens is None or tokens.total == 0:
        return None
    try:
        at = datetime.fromisoformat(str(line.get("timestamp")))
    except ValueError:
        return None
    return UsageRecord(
        external_id=_number(state["root"], total, last),
        at=at,
        model=state.get("model"),
        conversation_id=state["id"],
        project=state.get("cwd"),
        tokens=tokens,
        raw={"last": last, "total": total},
    )


def _begin(meta: dict[str, Any], state: dict[str, Any], memory: dict[str, Any]) -> None:
    """The first line names the conversation. Later ones come from the conversation it was forked
    from, whose history is copied in below."""
    number = meta.get("id")
    if not isinstance(number, str) or "id" in state:
        return
    state["id"], state["cwd"] = number, meta.get("cwd")
    parent = meta.get("forked_from_id")
    roots: dict[str, str] = memory.setdefault("roots", {})
    root = roots.get(parent, parent) if isinstance(parent, str) else number
    state["root"] = root
    if root != number:
        roots[number] = root


def _number(root: str, total: Mapping[str, Any], last: Mapping[str, Any]) -> str:
    names = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
    figures = ",".join(str(usage.get(name, 0)) for usage in (total, last) for name in names)
    return f"{root}:{hashlib.sha256(figures.encode()).hexdigest()[:24]}"


def count(usage: Mapping[str, Any]) -> TokenCount | None:
    """OpenAI's input includes what came from the cache and what was written to it."""
    try:
        whole = int(usage["input_tokens"])
        cached = int(usage.get("cached_input_tokens") or 0)
        written = int(usage.get("cache_write_input_tokens") or 0)
        output = int(usage["output_tokens"])
        reasoning = usage.get("reasoning_output_tokens")
        return TokenCount.of(
            input=max(0, whole - cached - written),
            cache_read=cached,
            cache_write=written,
            output=output,
            reasoning=int(reasoning) if reasoning is not None else None,
        )
    except (KeyError, TypeError, ValueError):
        return None
