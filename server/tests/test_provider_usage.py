"""Counting tokens from the tools' own files: every answer once, whatever happens to the files."""

import json
import os
import time
from pathlib import Path
from typing import Any

from thingprism.integrations.providers.claude.usage import ClaudeUsage
from thingprism.integrations.providers.codex.usage import CodexUsage


def touch(path: Path, at: float) -> None:
    os.utime(path, (at, at))


# ------------------------------------------------------------------ Codex


def rollout(home: Path, number: str, *lines: dict[str, Any]) -> Path:
    path = home / "sessions" / "2026/12/27" / f"rollout-2026-12-27T10-00-00-{number}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def meta(number: str, parent: str | None = None) -> dict[str, Any]:
    payload = {"id": number, "cwd": "/code/shop"} | ({"forked_from_id": parent} if parent else {})
    return {"timestamp": "2026-12-27T10:00:00Z", "type": "session_meta", "payload": payload}


Figures = tuple[int, int, int, int]
NAMES = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def tokens(last: Figures, total: Figures, at: str = "10:01") -> dict[str, Any]:
    info = {
        "last_token_usage": dict(zip(NAMES, last, strict=True)),
        "total_token_usage": dict(zip(NAMES, total, strict=True)),
    }
    payload = {"type": "token_count", "info": info, "rate_limits": None}
    return {"timestamp": f"2026-12-27T{at}:00Z", "type": "event_msg", "payload": payload}


MODEL = {"timestamp": "x", "type": "turn_context", "payload": {"model": "gpt-5.5-codex", "cwd": "/code/shop"}}


def test_codex_tokens_are_split_into_classes_that_do_not_overlap(tmp_path: Path) -> None:
    rollout(tmp_path, "0" * 36, meta("one"), MODEL, tokens((100, 60, 20, 5), (100, 60, 20, 5)))
    (record,) = CodexUsage().read(tmp_path, {}, 100).records
    count = record.tokens
    assert (count.input, count.cache_read, count.output, count.reasoning, count.total) == (40, 60, 20, 5, 120)
    assert (record.model, record.project, record.conversation_id) == ("gpt-5.5-codex", "/code/shop", "one")
    assert record.raw["last"]["input_tokens"] == 100


def test_codex_repeats_and_forks_count_once(tmp_path: Path) -> None:
    first, second = tokens((10, 0, 1, 0), (10, 0, 1, 0)), tokens((20, 10, 2, 0), (30, 10, 3, 0), "10:05")
    parent = rollout(tmp_path, "1" * 36, meta("one"), first, first, second)
    # The fork copies the history, with the time of the copy, and goes on.
    copied = [line | {"timestamp": "2026-12-27T11:00:00Z"} for line in (first, second)]
    own = tokens((40, 30, 4, 0), (70, 40, 7, 0), "11:01")
    fork = rollout(tmp_path, "2" * 36, meta("two", "one"), meta("one"), *copied, own)
    # A fork of the fork, copied from both.
    last = tokens((50, 40, 5, 0), (120, 80, 12, 0), "12:01")
    rollout(tmp_path, "3" * 36, meta("three", "two"), meta("two", "one"), *copied, own, last)
    touch(parent, time.time() - 60)
    touch(fork, time.time() - 30)
    records = CodexUsage().read(tmp_path, {}, 100).records
    assert len({r.external_id for r in records}) == len(records) == 4
    assert sum(r.tokens.total for r in records) == 11 + 22 + 44 + 55


def test_codex_two_conversations_with_equal_figures_are_two(tmp_path: Path) -> None:
    same = tokens((10, 0, 1, 0), (10, 0, 1, 0))
    rollout(tmp_path, "1" * 36, meta("one"), same)
    rollout(tmp_path, "2" * 36, meta("two"), same)
    assert len(CodexUsage().read(tmp_path, {}, 100).records) == 2


# ------------------------------------------------------------------ Claude Code


def answer(number: str, output: int, **more: Any) -> dict[str, Any]:
    usage = {"input_tokens": 3, "cache_creation_input_tokens": 50, "cache_read_input_tokens": 1000,
             "output_tokens": output, "service_tier": "standard"}  # fmt: skip
    content = [{"type": "text", "text": "what was said"}]
    message = {"id": number, "model": "claude-opus-5", "usage": usage, "content": content}
    return {"type": "assistant", "sessionId": "s", "cwd": "/code", "timestamp": "2026-12-27T10:00:00Z",
            "message": message} | more  # fmt: skip


def write(home: Path, name: str, *lines: dict[str, Any], tail: str = "") -> Path:
    path = home / "projects" / "-code" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines) + tail)
    return path


def test_claude_the_last_line_of_a_message_counts(tmp_path: Path) -> None:
    write(tmp_path, "a", answer("m1", 1), answer("m1", 90), answer("m2", 5))
    write(tmp_path, "b", answer("m1", 90))  # resumed: the old answer again
    batch = ClaudeUsage().read(tmp_path, {}, 100)
    found = {r.external_id: r.tokens for r in batch.records}
    assert {k: v.output for k, v in found.items()} == {"m1": 90, "m2": 5}
    assert (found["m1"].input, found["m1"].cache_write, found["m1"].cache_read) == (3, 50, 1000)
    assert found["m1"].reasoning is None
    assert "what was said" not in batch.model_dump_json()


def test_claude_what_is_not_an_answer_of_a_model_is_left_out(tmp_path: Path) -> None:
    made_up = answer("m1", 1)
    made_up["message"]["model"] = "<synthetic>"
    user = {
        "type": "user",
        "message": {"id": "m2", "usage": {"input_tokens": 1}},
        "timestamp": "2026-12-27T10:00:00Z",
    }
    write(
        tmp_path,
        "a",
        made_up,
        user,
        {"type": "assistant", "usage": 1},
        answer("m3", 1, timestamp="yesterday"),
    )
    assert ClaudeUsage().read(tmp_path, {}, 100).records == []


# ------------------------------------------------------------------ reading on


def test_reading_goes_on_where_it_stopped(tmp_path: Path) -> None:
    reader, half = ClaudeUsage(), json.dumps(answer("m2", 7))
    path = write(tmp_path, "a", answer("m1", 1), tail=half[:40])
    first = reader.read(tmp_path, {}, 100)
    assert [r.external_id for r in first.records] == ["m1"]
    assert reader.read(tmp_path, first.cursor, 100).records == []
    with path.open("a") as out:
        out.write(half[40:] + "\n")
    # The cursor travels as JSON.
    second = reader.read(tmp_path, json.loads(json.dumps(first.cursor)), 100)
    assert [r.external_id for r in second.records] == ["m2"]
    assert reader.read(tmp_path, second.cursor, 100).records == []


def test_a_rewritten_file_is_read_again(tmp_path: Path) -> None:
    reader = ClaudeUsage()
    write(tmp_path, "a", answer("m1", 1), answer("m2", 1))
    cursor = reader.read(tmp_path, {}, 100).cursor
    write(tmp_path, "a", answer("m3", 1))  # shorter
    shorter = reader.read(tmp_path, cursor, 100)
    assert [r.external_id for r in shorter.records] == ["m3"]
    write(tmp_path, "a", *(answer(f"n{i}", 1) for i in range(5)))  # longer, but not the same any more
    assert len(reader.read(tmp_path, shorter.cursor, 100).records) == 5


def test_reading_in_parts_loses_nothing(tmp_path: Path) -> None:
    reader = ClaudeUsage()
    for number in range(10):
        write(tmp_path, f"f{number}", *(answer(f"m{number}-{i}", 1) for i in range(3)))
    cursor: dict[str, Any] = {}
    seen: list[str] = []
    for _ in range(50):
        batch = reader.read(tmp_path, cursor, 4)
        seen += [r.external_id for r in batch.records]
        cursor = batch.cursor
        if not batch.more:
            break
    assert len(seen) == len(set(seen)) == 30


def test_files_nobody_touched_for_long_are_left_out(tmp_path: Path) -> None:
    path = write(tmp_path, "old", answer("m1", 1))
    touch(path, time.time() - 90 * 86400)
    reader = ClaudeUsage()
    batch = reader.read(tmp_path, {}, 100)
    assert batch.records == []
    with path.open("a") as out:  # resumed: now all of it counts
        out.write(json.dumps(answer("m2", 1)) + "\n")
    assert len(reader.read(tmp_path, batch.cursor, 100).records) == 2
