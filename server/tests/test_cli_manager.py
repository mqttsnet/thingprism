"""Local CLI app management: install/upgrade metadata, atomic config switching, and API routes."""

import os
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

from thingprism.integrations.providers.base import Machine
from thingprism.runner.host import Host
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.protocol import Command, Kind

from .hub import Hub


def _machine(home: Path, commands: dict[str, Path] | None = None) -> Machine:
    table = commands or {}
    return Machine(
        system="macos" if sys.platform == "darwin" else "linux",
        home=home,
        environ={"PATH": os.environ.get("PATH", "")},
        find_command=lambda name: table.get(name),
    )


def test_runner_install_upgrade_and_apply_account(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    fake_npm = tmp_path / "fake-npm"
    fake_npm.write_text("#!/bin/sh\necho installed $@\n")
    fake_npm.chmod(0o755)

    host = Host(Profiles(tmp_path / "profiles"), machine=lambda: _machine(home, {"npm": fake_npm}))
    answers: list[tuple[bool, dict[str, Any], Any]] = []

    def reply(result: dict[str, Any], *, final: bool = True, ok: bool = True, reason: Any = None) -> None:
        del final
        answers.append((ok, result, reason))

    # Install codex via fixed official npm argv
    host.handle(Command(id=uuid.uuid4(), kind=Kind.TOOL_INSTALL, payload={"provider": "codex"}), reply)
    ok, payload, why = answers[-1]
    assert ok is True and why is None
    assert "@openai/codex" in payload["output"]

    # Missing installer reports tool_installer_missing cleanly
    host_no_uv = Host(Profiles(tmp_path / "profiles2"), machine=lambda: _machine(home, {}))
    host_no_uv.handle(
        Command(id=uuid.uuid4(), kind=Kind.TOOL_INSTALL, payload={"provider": "kimi_code"}), reply
    )
    ok, _, why = answers[-1]
    assert ok is False and why is not None and why.code == "tool_installer_missing"

    # Switching to an API key writes the tool's own file.
    host.handle(
        Command(
            id=uuid.uuid4(),
            kind=Kind.TOOL_APPLY_ACCOUNT,
            payload={
                "provider": "claude",
                "protocol": "messages",
                "base_url": "https://thingroute.com",
                "api_key": "sk-canary-runner-secret-999",
            },
        ),
        reply,
    )
    ok, payload, why = answers[-1]
    assert ok is True and why is None
    assert payload["config_path"].endswith(".claude/settings.json")


def test_device_apply_account_api_resolves_protocol_and_rejects_incompatible(hub: Hub) -> None:
    hub.serve_keys()
    computer = hub.computer()
    # Add ThingRoute (auto: chat/messages/responses) and OpenAI (chat/responses only)
    tr_id = hub.call(
        "POST",
        "/accounts",
        status=201,
        json={
            "provider": "thingroute",
            "name": "ThingRoute 主力",
            "api_key": "sk-good-tr-0001",
            "options": {"speaks": "auto"},
        },
    )["id"]
    openai_id = hub.call(
        "POST",
        "/accounts",
        status=201,
        json={"provider": "openai", "name": "OpenAI Direct", "api_key": "sk-good-oa-0001"},
    )["id"]

    # Incompatible protocol (OpenAI chat/responses -> Claude Code messages-only) rejected before device call
    err = hub.refused(
        "POST",
        f"/devices/{computer.id}/tools/claude/apply-account",
        json={"account_id": openai_id},
    )
    assert err["code"] == "tool_switch_incompatible"

    # Compatible ThingRoute account -> Claude Code receives messages + https://thingroute.com
    seen: list[Command] = []

    def answer_device() -> None:
        for _ in range(200):
            # The server asks a computer for other things by itself, and may do so first.
            cmds = [c for c in computer.commands() if c.kind == Kind.TOOL_APPLY_ACCOUNT]
            if cmds:
                seen.extend(cmds)
                computer.answer(cmds[0], ok=True, config_path="/home/me/.claude/settings.json")
                return
            threading.Event().wait(0.05)

    worker = threading.Thread(target=answer_device, daemon=True)
    worker.start()
    out = hub.call(
        "POST",
        f"/devices/{computer.id}/tools/claude/apply-account",
        json={"account_id": tr_id, "model": "claude-opus-4-6"},
    )
    worker.join(timeout=5)
    assert out == {
        "ok": True,
        "provider": "claude",
        "account_name": "ThingRoute 主力",
        "protocol": "messages",
        "base_url": "https://thingroute.com",
        "config_path": "/home/me/.claude/settings.json",
    }
    assert len(seen) == 1
    assert seen[0].kind == Kind.TOOL_APPLY_ACCOUNT
    assert seen[0].payload["protocol"] == "messages"
    assert seen[0].payload["base_url"] == "https://thingroute.com"
    assert seen[0].payload["api_key"] == "sk-good-tr-0001"
