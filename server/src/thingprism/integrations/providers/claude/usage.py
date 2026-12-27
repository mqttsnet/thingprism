"""Tokens of Claude Code conversations, from the ``usage`` of every answer in its own files.

An answer is written line by line while it streams, each line with the usage known so far, so the
last line with a message id counts. A resumed or copied conversation repeats old answers with their
ids. Helpers' conversations are files of their own below ``projects/`` and count too.
"""

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from thingprism.core.schemas import TokenCount

from ..base import UsageBatch, UsageRecord
from ..common.jsonl import follow

FILES = ("projects/**/*.jsonl",)


class ClaudeUsage:
    def read(self, home: Path, cursor: Mapping[str, Any], limit: int) -> UsageBatch:
        return follow(home, FILES, cursor, limit, parse, wanted=lambda line: b'"usage"' in line)


def parse(line: dict[str, Any], state: dict[str, Any], memory: dict[str, Any]) -> UsageRecord | None:
    message = line.get("message")
    if line.get("type") != "assistant" or not isinstance(message, dict):
        return None
    number, usage, model = message.get("id"), message.get("usage"), message.get("model")
    if not isinstance(number, str) or not isinstance(usage, dict) or model == "<synthetic>":
        return None
    tokens = count(usage)
    if tokens is None or tokens.total == 0:
        return None
    try:
        at = datetime.fromisoformat(str(line.get("timestamp")))
    except ValueError:
        return None
    conversation = line.get("sessionId")
    return UsageRecord(
        external_id=number,
        at=at,
        model=model if isinstance(model, str) else None,
        conversation_id=conversation if isinstance(conversation, str) else None,
        project=line.get("cwd") if isinstance(line.get("cwd"), str) else None,
        tokens=tokens,
        raw=_figures(usage),
    )


def count(usage: Mapping[str, Any]) -> TokenCount | None:
    """Anthropic counts the cache apart from the input: taken as it is."""
    try:
        details = usage.get("output_tokens_details")
        thinking = details.get("thinking_tokens") if isinstance(details, dict) else None
        return TokenCount.of(
            input=int(usage.get("input_tokens") or 0),
            cache_read=int(usage.get("cache_read_input_tokens") or 0),
            cache_write=int(usage.get("cache_creation_input_tokens") or 0),
            output=int(usage.get("output_tokens") or 0),
            reasoning=int(thinking) if thinking is not None else None,
        )
    except (TypeError, ValueError):
        return None


def _figures(usage: Mapping[str, Any]) -> dict[str, Any]:
    """The usage object without anything that is not a figure or a short name."""
    kept: dict[str, Any] = {}
    for name, value in usage.items():
        if isinstance(value, dict):
            kept[name] = _figures(value)
        elif isinstance(value, int | float) or (isinstance(value, str) and len(value) <= 40):
            kept[name] = value
    return kept
