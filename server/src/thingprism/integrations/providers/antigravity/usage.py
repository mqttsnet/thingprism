"""Tokens of Antigravity CLI conversations, from its local ``transcript.jsonl`` logs.

Only ``PLANNER_RESPONSE`` lines with numeric token fields are read; conversation text and tool output
are never inspected or stored.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.jsonl import follow, newest_first

FILES = ("brain/*/.system_generated/logs/transcript.jsonl",)


class AntigravityUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        files_cursor: dict[str, Any] = dict(cursor.get("files") or {})
        memory: dict[str, Any] = dict(cursor.get("memory") or {})
        records: dict[str, UsageRecord] = {}
        more = False

        for path, _info in reversed(newest_first(home, FILES)):
            rel = path.relative_to(home).as_posix()
            parts = rel.split("/")
            conversation_id = parts[1] if len(parts) > 2 else ""
            single_cursor = {
                "files": {rel: files_cursor[rel]} if rel in files_cursor else {},
                "memory": memory,
            }

            def _parse(
                line: dict[str, Any],
                state: dict[str, Any],
                mem: dict[str, Any],
                *,
                cid: str = conversation_id,
            ) -> UsageRecord | None:
                return parse(line, state, mem, conversation_id=cid)

            remaining = limit - len(records)
            if remaining <= 0:
                more = True
                break
            batch = follow(
                home,
                (rel,),
                single_cursor,
                remaining,
                _parse,
                wanted=lambda raw: b'"PLANNER_RESPONSE"' in raw,
            )
            files_cursor.update(batch.cursor.get("files") or {})
            memory = dict(batch.cursor.get("memory") or {})
            for record in batch.records:
                records.pop(record.external_id, None)
                records[record.external_id] = record
            if batch.more:
                more = True
                break

        return UsageBatch(
            records=list(records.values()),
            cursor={"files": files_cursor, "memory": memory},
            more=more,
        )


def parse(
    line: dict[str, Any],
    state: dict[str, Any],
    memory: dict[str, Any],
    *,
    conversation_id: str = "",
) -> UsageRecord | None:
    if line.get("type") != "PLANNER_RESPONSE":
        return None
    step = line.get("step_index")
    if not isinstance(step, int) or isinstance(step, bool):
        return None
    tokens = count(line)
    if tokens is None or tokens.total == 0:
        return None
    at = _timestamp(line.get("created_at"))
    if at is None:
        return None
    model = line.get("model")
    if isinstance(model, str) and model:
        state["model"] = model
    else:
        model = state.get("model")
    return UsageRecord(
        external_id=f"antigravity:{conversation_id}:step:{step}"[:200],
        at=at,
        model=model[:120] if isinstance(model, str) and model else None,
        conversation_id=conversation_id[:128] if conversation_id else None,
        project=None,
        tokens=tokens,
        raw=_figures(line),
    )


def count(line: Mapping[str, Any]) -> TokenCount | None:
    """Antigravity reports non-cached input separately, and ``output_tokens`` includes thinking."""
    try:
        inp = max(0, int(line.get("input_tokens") or 0))
        cache_read = max(0, int(line.get("cache_read_tokens") or 0))
        cache_write = max(0, int(line.get("cache_write_tokens") or line.get("cache_creation_tokens") or 0))
        has_thinking = "thinking_output_tokens" in line and line.get("thinking_output_tokens") is not None
        thinking = max(0, int(line.get("thinking_output_tokens") or 0))
        if line.get("output_tokens") is not None:
            output = max(0, int(line["output_tokens"]))
        else:
            response = max(0, int(line.get("response_output_tokens") or 0))
            output = response + thinking
        return TokenCount.of(
            input=inp,
            cache_read=cache_read,
            cache_write=cache_write,
            output=output,
            reasoning=thinking if has_thinking else None,
        )
    except (TypeError, ValueError):
        return None


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _figures(line: Mapping[str, Any]) -> dict[str, Any]:
    keys = (
        "input_tokens",
        "cache_read_tokens",
        "cache_write_tokens",
        "cache_creation_tokens",
        "output_tokens",
        "thinking_output_tokens",
        "response_output_tokens",
    )
    return {
        k: line[k]
        for k in keys
        if k in line and isinstance(line[k], int | float) and not isinstance(line[k], bool)
    }
