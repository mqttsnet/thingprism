"""Token usage and quota readers for OpenCode, Kimi Code, GitHub Copilot, Grok Build and Antigravity."""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from thingprism.integrations.providers.antigravity.quota import parse as parse_agy_quota
from thingprism.integrations.providers.antigravity.usage import AntigravityUsage
from thingprism.integrations.providers.copilot.quota import CopilotQuota
from thingprism.integrations.providers.copilot.usage import CopilotUsage
from thingprism.integrations.providers.grok.quota import GrokQuota
from thingprism.integrations.providers.grok.usage import GrokUsage
from thingprism.integrations.providers.kimi_code.usage import KimiUsage
from thingprism.integrations.providers.opencode.usage import OpenCodeUsage

from .computer import Computer

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


# ------------------------------------------------------------------ OpenCode


def _make_opencode_v2_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE session_v2 (
                id TEXT PRIMARY KEY,
                fork_session_id TEXT,
                directory TEXT NOT NULL,
                time_created INTEGER NOT NULL,
                time_updated INTEGER NOT NULL
            );
            CREATE TABLE session_message (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                type TEXT NOT NULL,
                time_created INTEGER NOT NULL,
                time_updated INTEGER NOT NULL,
                data TEXT NOT NULL
            );
            CREATE TABLE credential (
                id TEXT PRIMARY KEY,
                secret TEXT NOT NULL
            );
            """
        )
        conn.execute("INSERT INTO credential VALUES ('cred-1', 'sk-never-read')")
        conn.execute(
            "INSERT INTO session_v2 VALUES (?, NULL, ?, ?, ?)",
            ("ses_1", "/code/demo", 1775000000000, 1775000045000),
        )
        # Forked session created later; copied parent message has older time_created and must be skipped.
        conn.execute(
            "INSERT INTO session_v2 VALUES (?, ?, ?, ?, ?)",
            ("ses_fork", "ses_1", "/code/demo", 1775000050000, 1775000060000),
        )
        msg1 = {
            "model": {"providerID": "anthropic", "id": "claude-sonnet-4-6"},
            "tokens": {"input": 1000, "output": 300, "reasoning": 500, "cache": {"read": 8000, "write": 600}},
            "time": {"created": 1775000010000, "completed": 1775000018500},
        }
        msg_compaction_ok = {
            "status": "completed",
            "model": {"providerID": "anthropic", "id": "claude-sonnet-4-6"},
            "tokens": {"input": 200, "output": 50, "reasoning": 0, "cache": {"read": 0, "write": 0}},
            "time": {"created": 1775000040000},
        }
        msg_compaction_fail = {
            "status": "failed",
            "tokens": {"input": 10, "output": 5, "reasoning": 0, "cache": {"read": 0, "write": 0}},
            "time": {"created": 1775000041000},
        }
        conn.execute(
            "INSERT INTO session_message VALUES (?, ?, 'assistant', ?, ?, ?)",
            ("msg_1", "ses_1", 1775000010000, 1775000018500, json.dumps(msg1)),
        )
        conn.execute(
            "INSERT INTO session_message VALUES (?, ?, 'compaction', ?, ?, ?)",
            ("msg_2", "ses_1", 1775000040000, 1775000045000, json.dumps(msg_compaction_ok)),
        )
        conn.execute(
            "INSERT INTO session_message VALUES (?, ?, 'compaction', ?, ?, ?)",
            ("msg_3", "ses_1", 1775000041000, 1775000046000, json.dumps(msg_compaction_fail)),
        )
        # Copied message inside fork (time_created < fork session's time_created) -> skipped.
        conn.execute(
            "INSERT INTO session_message VALUES (?, ?, 'assistant', ?, ?, ?)",
            ("msg_fork_copy", "ses_fork", 1775000010000, 1775000051000, json.dumps(msg1)),
        )
        conn.commit()
    finally:
        conn.close()


def test_opencode_v2_reads_managed_path_adds_reasoning_and_skips_fork_copy(tmp_path: Path) -> None:
    # Managed accounts set XDG_DATA_HOME = tmp_path, so OpenCode puts its DB under tmp_path/opencode/.
    _make_opencode_v2_db(tmp_path / "opencode" / "opencode.db")
    batch = OpenCodeUsage().read(tmp_path, {}, 100)
    assert len(batch.records) == 2
    first = next(r for r in batch.records if r.external_id == "msg_1")
    # Visible output (300) + reasoning (500) = 800; total = 1000 + 8000 + 600 + 800 = 10400.
    assert (first.tokens.input, first.tokens.cache_read, first.tokens.cache_write) == (1000, 8000, 600)
    assert (first.tokens.output, first.tokens.reasoning, first.tokens.total) == (800, 500, 10400)
    assert (first.model, first.project, first.conversation_id) == ("claude-sonnet-4-6", "/code/demo", "ses_1")
    # Second poll with cursor returns nothing new.
    again = OpenCodeUsage().read(tmp_path, batch.cursor, 100)
    assert again.records == []


def test_opencode_legacy_json_files(tmp_path: Path) -> None:
    sess = tmp_path / "storage" / "session" / "prj_1" / "ses_old.json"
    sess.parent.mkdir(parents=True)
    sess.write_text(json.dumps({"id": "ses_old", "directory": "/code/legacy"}))
    msg = tmp_path / "storage" / "message" / "ses_old" / "msg_old.json"
    msg.parent.mkdir(parents=True)
    msg.write_text(
        json.dumps(
            {
                "id": "msg_old",
                "sessionID": "ses_old",
                "role": "assistant",
                "modelID": "gpt-5.4",
                "time": {"created": 1775000010000},
                "tokens": {"input": 50, "output": 20, "reasoning": 10, "cache": {"read": 5, "write": 0}},
            }
        )
    )
    (rec,) = OpenCodeUsage().read(tmp_path, {}, 100).records
    assert (rec.external_id, rec.model, rec.project) == ("msg_old", "gpt-5.4", "/code/legacy")
    assert (rec.tokens.input, rec.tokens.output, rec.tokens.reasoning) == (50, 30, 10)


# ------------------------------------------------------------------ Kimi Code


def test_kimi_code_usage_records_skip_session_scope_and_read_legacy_status_updates(tmp_path: Path) -> None:
    (tmp_path / "session_index.jsonl").write_text(
        json.dumps({"sessionId": "s-new", "workDir": "/code/kimi-proj"}) + "\n"
    )
    new_wire = tmp_path / "sessions" / "ws1" / "s-new" / "agents" / "main" / "wire.jsonl"
    new_wire.parent.mkdir(parents=True)
    new_wire.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in (
                {
                    "type": "usage.record",
                    "model": "kimi-code/kimi-for-coding",
                    "usage": {
                        "inputOther": 300,
                        "output": 80,
                        "inputCacheRead": 1200,
                        "inputCacheCreation": 20,
                    },
                    "usageScope": "turn",
                    "time": 1782113184943,
                },
                {
                    "type": "usage.record",
                    "model": "kimi-code/kimi-for-coding",
                    "usage": {
                        "inputOther": 300,
                        "output": 80,
                        "inputCacheRead": 1200,
                        "inputCacheCreation": 20,
                    },
                    "usageScope": "session",
                    "time": 1782113184950,
                },
            )
        )
    )
    legacy_dir = "/code/legacy-kimi"
    legacy_hash = hashlib.md5(legacy_dir.encode(), usedforsecurity=False).hexdigest()
    (tmp_path / "kimi.json").write_text(json.dumps({"work_dirs": [{"path": legacy_dir}]}))
    old_wire = tmp_path / "sessions" / legacy_hash / "s-old" / "wire.jsonl"
    old_wire.parent.mkdir(parents=True)
    old_wire.write_text(
        json.dumps(
            {
                "timestamp": 1782113200.5,
                "message": {
                    "type": "SubagentEvent",
                    "payload": {
                        "event": {
                            "type": "StatusUpdate",
                            "payload": {
                                "message_id": "kimi-msg-1",
                                "token_usage": {
                                    "input_other": 100,
                                    "output": 40,
                                    "input_cache_read": 500,
                                    "input_cache_creation": 0,
                                },
                            },
                        }
                    },
                },
            }
        )
        + "\n"
    )

    batch = KimiUsage().read(tmp_path, {}, 100)
    assert len(batch.records) == 2
    by_conv = {r.conversation_id: r for r in batch.records}
    r_new = by_conv["s-new"]
    assert (r_new.model, r_new.project) == ("kimi-code/kimi-for-coding", "/code/kimi-proj")
    assert (r_new.tokens.input, r_new.tokens.cache_read, r_new.tokens.cache_write, r_new.tokens.output) == (
        300,
        1200,
        20,
        80,
    )
    r_old = by_conv["s-old"]
    assert (r_old.external_id, r_old.project, r_old.tokens.total) == ("kimi-msg-1", legacy_dir, 640)


# ------------------------------------------------------------------ GitHub Copilot CLI


def test_copilot_usage_record_and_shutdown_fallback(tmp_path: Path) -> None:
    s1 = tmp_path / "session-state" / "sess-1" / "events.jsonl"
    s1.parent.mkdir(parents=True)
    s1.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in (
                {
                    "type": "session.start",
                    "id": "e1",
                    "timestamp": "2026-12-01T10:00:00Z",
                    "data": {"sessionId": "sess-1", "context": {"cwd": "/code/cop"}},
                },
                {
                    "type": "session.usage_record",
                    "id": "e2",
                    "timestamp": "2026-12-01T10:01:00Z",
                    "data": {
                        "usage": {
                            "model": "claude-sonnet-4.5",
                            "inputTokens": 32832,
                            "outputTokens": 179,
                            "cacheReadTokens": 20623,
                            "cacheWriteTokens": 737,
                            "reasoningTokens": 119,
                            "serviceRequestId": "req-cop-1",
                            "copilotUsage": {"tokenDetails": [{"tokenType": "output", "tokenCount": 179}]},
                        }
                    },
                },
                {
                    "type": "session.shutdown",
                    "id": "e3",
                    "timestamp": "2026-12-01T10:05:00Z",
                    "data": {
                        "modelMetrics": {
                            "claude-sonnet-4.5": {
                                "usage": {"inputTokens": 32832, "outputTokens": 179, "cacheReadTokens": 20623}
                            }
                        }
                    },
                },
            )
        )
    )
    # Older session with only session.shutdown events (two shutdowns in a resumed session).
    s2 = tmp_path / "session-state" / "sess-2" / "events.jsonl"
    s2.parent.mkdir(parents=True)
    s2.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in (
                {
                    "type": "session.start",
                    "id": "a1",
                    "timestamp": "2026-12-01T11:00:00Z",
                    "data": {"sessionId": "sess-2", "context": {"cwd": "/code/old"}},
                },
                {
                    "type": "session.shutdown",
                    "id": "a2",
                    "timestamp": "2026-12-01T11:05:00Z",
                    "data": {
                        "modelMetrics": {
                            "gpt-5": {
                                "usage": {"inputTokens": 100, "outputTokens": 20, "cacheReadTokens": 30}
                            }
                        }
                    },
                },
                {
                    "type": "session.shutdown",
                    "id": "a3",
                    "timestamp": "2026-12-01T11:10:00Z",
                    "data": {
                        "modelMetrics": {
                            "gpt-5": {
                                "usage": {"inputTokens": 150, "outputTokens": 35, "cacheReadTokens": 40}
                            }
                        }
                    },
                },
            )
        )
    )

    records = CopilotUsage().read(tmp_path, {}, 100).records
    # sess-1 emits only the usage_record (skips redundant shutdown); sess-2 emits two delta shutdowns.
    assert len(records) == 3
    r1 = next(r for r in records if r.external_id == "req-cop-1")
    assert (r1.tokens.input, r1.tokens.cache_read, r1.tokens.cache_write) == (11472, 20623, 737)
    assert (r1.tokens.output, r1.tokens.reasoning) == (179, 119)
    s2_recs = [r for r in records if r.conversation_id == "sess-2"]
    assert sum(r.tokens.total for r in s2_recs) == 150 + 35


def test_copilot_quota_via_headless_rpc(tmp_path: Path) -> None:
    computer = Computer(tmp_path)
    try:
        computer.tools.install("copilot")
        computer.tools.set(
            copilot_quota={
                "quotaSnapshots": {
                    "premium_interactions": {
                        "isUnlimitedEntitlement": False,
                        "entitlementRequests": 300,
                        "usedRequests": 75,
                        "remainingPercentage": 75.0,
                        "resetDate": "2027-01-01T00:00:00Z",
                    },
                    "chat": {"isUnlimitedEntitlement": True, "remainingPercentage": 100},
                }
            }
        )
        reading = CopilotQuota().read(computer.call(computer.account("copilot", existing=True)), NOW)
        assert reading.error is None
        assert len(reading.windows) == 1
        assert (reading.windows[0].kind, reading.windows[0].scope, reading.windows[0].remaining) == (
            "month",
            "Premium",
            75,
        )
    finally:
        computer.close()


# ------------------------------------------------------------------ Grok Build


def test_grok_usage_per_turn_and_fork_cutoff(tmp_path: Path) -> None:
    encoded = quote("/code/grok-app", safe="")
    u1 = tmp_path / "sessions" / encoded / "g-1" / "usage.json"
    u1.parent.mkdir(parents=True)
    u1.write_text(
        json.dumps(
            {
                "sessionId": "g-1",
                "updatedAt": "2026-12-01T14:22:10Z",
                "turns": [
                    {
                        "turnNumber": 1,
                        "endedAt": "2026-12-01T14:22:10Z",
                        "modelUsage": {
                            "grok-4.6": {
                                "inputTokens": 18400,
                                "outputTokens": 1250,
                                "cachedReadTokens": 12000,
                                "cacheCreationTokens": 400,
                                "reasoningTokens": 650,
                            }
                        },
                    }
                ],
            }
        )
    )
    # Forked agent-host session with copied turn 1 (before fork) + new turn 2 (after fork).
    u2 = tmp_path / "agent-host" / "sessions" / "g-fork" / "usage.json"
    u2.parent.mkdir(parents=True)
    (u2.parent / "meta.json").write_text(
        json.dumps({"cwd": "/code/grok-app", "forkedFrom": "g-1", "createdAt": "2026-12-01T14:30:00Z"})
    )
    u2.write_text(
        json.dumps(
            {
                "sessionId": "g-fork",
                "turns": [
                    {
                        "turnNumber": 1,
                        "endedAt": "2026-12-01T14:22:10Z",
                        "primaryModelId": "grok-4.6",
                        "inputTokens": 18400,
                        "outputTokens": 1250,
                    },
                    {
                        "turnNumber": 2,
                        "endedAt": "2026-12-01T14:35:00Z",
                        "primaryModelId": "grok-4.6",
                        "inputTokens": 500,
                        "outputTokens": 100,
                        "cachedReadTokens": 200,
                    },
                ],
            }
        )
    )
    batch = GrokUsage().read(tmp_path, {}, 100)
    assert len(batch.records) == 2
    by_id = {r.external_id: r for r in batch.records}
    t1 = by_id["grok:g-1:turn:1:grok-4.6"]
    assert (t1.tokens.input, t1.tokens.cache_read, t1.tokens.cache_write) == (6000, 12000, 400)
    assert (t1.tokens.output, t1.tokens.reasoning, t1.project) == (1250, 650, "/code/grok-app")
    assert "grok:g-fork:turn:2:grok-4.6" in by_id
    assert "grok:g-fork:turn:1:grok-4.6" not in by_id


def test_grok_quota_via_acp_and_cli_fallback(tmp_path: Path) -> None:
    computer = Computer(tmp_path)
    try:
        computer.tools.install("grok")
        computer.tools.set(
            grok_billing={
                "subscription_tier": "SuperGrok",
                "config": {
                    "creditUsagePercent": 38.4,
                    "currentPeriod": {
                        "type": "USAGE_PERIOD_TYPE_WEEKLY",
                        "end": "2027-01-04T00:00:00Z",
                    },
                    "prepaidBalance": {"val": 1250},
                },
            }
        )
        acc = computer.account("grok", existing=True)
        reading = GrokQuota().read(computer.call(acc), NOW)
        assert reading.error is None and reading.plan == "SuperGrok"
        assert [(w.kind, w.remaining, w.amount) for w in reading.windows] == [
            ("week", 62, None),
            ("credits", None, "12.50 USD"),
        ]

        # When ACP returns -32601, falls back to `grok usage --json`.
        computer.tools.set(
            grok_billing_error={"code": -32601, "message": "Method not found"},
            grok_usage_json={
                "status": "ok",
                "partialFailure": None,
                "usedPercent": 20.0,
                "period": "monthly",
                "resetsAt": "2027-02-01T00:00:00Z",
                "plan": "SuperGrok Heavy",
            },
        )
        fallback = GrokQuota().read(computer.call(acc), NOW)
        assert fallback.error is None and fallback.source == "grok_usage"
        assert fallback.plan == "SuperGrok Heavy"
        assert (fallback.windows[0].kind, fallback.windows[0].remaining) == ("month", 80)
    finally:
        computer.close()


# ------------------------------------------------------------------ Antigravity


def test_antigravity_usage_and_list_quota_shape(tmp_path: Path) -> None:
    log = tmp_path / "brain" / "conv-1" / ".system_generated" / "logs" / "transcript.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in (
                {"step_index": 0, "type": "CHECKPOINT", "created_at": "2026-12-07T04:00:00Z"},
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "created_at": "2026-12-07T04:01:00Z",
                    "model": "gemini-3-flash-a",
                    "input_tokens": 1420,
                    "cache_read_tokens": 18500,
                    "cache_write_tokens": 0,
                    "output_tokens": 340,
                    "thinking_output_tokens": 210,
                    "response_output_tokens": 130,
                },
            )
        )
    )
    (rec,) = AntigravityUsage().read(tmp_path, {}, 100).records
    assert (rec.external_id, rec.model, rec.conversation_id) == (
        "antigravity:conv-1:step:1",
        "gemini-3-flash-a",
        "conv-1",
    )
    assert (rec.tokens.input, rec.tokens.cache_read, rec.tokens.output, rec.tokens.reasoning) == (
        1420,
        18500,
        340,
        210,
    )

    # List-based `command.data.groups[].buckets[]` shape in newer agy releases.
    list_shape: dict[str, Any] = {
        "command": {
            "data": {
                "plan_tier": "Google AI Ultra",
                "groups": [
                    {
                        "buckets": [
                            {
                                "id": "gemini-argon-wtu-weekly",
                                "remaining_fraction": 0.85,
                                "reset_time": "2027-01-01T00:00:00Z",
                            },
                            {
                                "id": "3p-5h",
                                "remaining_fraction": 0.5,
                                "reset_time": "2026-12-28T17:00:00Z",
                            },
                        ]
                    }
                ],
            }
        }
    }
    reading = parse_agy_quota(list_shape, NOW)
    assert reading.error is None and reading.plan == "Google AI Ultra"
    assert [(w.kind, w.scope, w.remaining) for w in reading.windows] == [
        ("week", "Gemini", 85),
        ("five_hour", "Claude · GPT", 50),
    ]
