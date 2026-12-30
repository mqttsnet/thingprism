"""Local CLI app management: install/upgrade metadata, atomic config switching, and API routes."""

import json
import os
import stat
import sys
import threading
import tomllib
import uuid
from pathlib import Path
from typing import Any

from thingprism.integrations.providers.base import Machine
from thingprism.integrations.providers.registry import registry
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


def test_cli_config_switch_writes_atomically_with_backups_preserving_existing_keys(tmp_path: Path) -> None:
    home = tmp_path / "home"
    backups = tmp_path / "backups"
    machine = _machine(home)

    # 1. Claude Code: ~/.claude/settings.json preserves existing user keys and creates a backup.
    claude_file = home / ".claude" / "settings.json"
    claude_file.parent.mkdir(parents=True)
    claude_file.write_text('{\n  "theme": "dark",\n  "env": {\n    "KEEP_ME": "1"\n  }\n}\n')
    claude = registry.get("claude")
    assert claude is not None and claude.cli is not None and claude.cli.api_switch is not None
    written = claude.cli.api_switch.apply(
        machine, "messages", "https://thingroute.com", "sk-canary-claude-1", "claude-opus-4-6", backups
    )
    assert written == claude_file
    data = json.loads(claude_file.read_text())
    assert data["theme"] == "dark"
    assert data["env"]["KEEP_ME"] == "1"
    assert data["env"]["ANTHROPIC_BASE_URL"] == "https://thingroute.com"
    assert data["env"]["ANTHROPIC_AUTH_TOKEN"] == "sk-canary-claude-1"
    assert data["env"]["ANTHROPIC_MODEL"] == "claude-opus-4-6"
    assert any(backups.rglob("*"))

    # 2. Codex: ~/.codex/config.toml preserves comments/tables and sets ~/.codex/auth.json mode 0o600.
    codex_dir = home / ".codex"
    codex_dir.mkdir(parents=True)
    codex_cfg = codex_dir / "config.toml"
    codex_cfg.write_text('# user comment\napproval_policy = "on-request"\n')
    codex = registry.get("codex")
    assert codex is not None and codex.cli is not None and codex.cli.api_switch is not None
    written = codex.cli.api_switch.apply(
        machine, "responses", "https://thingroute.com/v1", "sk-canary-codex-1", "gpt-5.4", backups
    )
    assert written == codex_cfg
    text = codex_cfg.read_text()
    assert "# user comment" in text
    parsed = tomllib.loads(text)
    assert parsed["approval_policy"] == "on-request"
    assert parsed["model_provider"] == "thingprism"
    assert parsed["model"] == "gpt-5.4"
    assert parsed["model_providers"]["thingprism"]["base_url"] == "https://thingroute.com/v1"
    assert parsed["model_providers"]["thingprism"]["wire_api"] == "responses"
    auth_file = codex_dir / "auth.json"
    assert json.loads(auth_file.read_text())["OPENAI_API_KEY"] == "sk-canary-codex-1"
    if sys.platform != "win32":
        assert stat.S_IMODE(auth_file.stat().st_mode) == 0o600

    # 3. OpenCode: ~/.config/opencode/opencode.json preserves existing mcp settings.
    oc_file = home / ".config" / "opencode" / "opencode.json"
    oc_file.parent.mkdir(parents=True)
    oc_file.write_text('{\n  "theme": "system"\n}\n')
    opencode = registry.get("opencode")
    assert opencode is not None and opencode.cli is not None and opencode.cli.api_switch is not None
    written = opencode.cli.api_switch.apply(
        machine, "chat", "https://thingroute.com/v1", "sk-canary-oc-1", "gpt-5", backups
    )
    assert written == oc_file
    oc_data = json.loads(oc_file.read_text())
    assert oc_data["theme"] == "system"
    assert oc_data["provider"]["thingprism"]["options"]["baseURL"] == "https://thingroute.com/v1"
    assert oc_data["provider"]["thingprism"]["options"]["apiKey"] == "sk-canary-oc-1"
    assert oc_data["model"] == "thingprism/gpt-5"

    # 4. Kimi Code: ~/.kimi/config.toml sets providers.thingprism + default_model.
    kimi = registry.get("kimi_code")
    assert kimi is not None and kimi.cli is not None and kimi.cli.api_switch is not None
    kimi_cfg = kimi.cli.api_switch.apply(
        machine, "messages", "https://thingroute.com", "sk-canary-kimi-1", "kimi-k2.5", backups
    )
    kimi_data = tomllib.loads(kimi_cfg.read_text())
    assert kimi_data["providers"]["thingprism"]["type"] == "anthropic"
    assert kimi_data["providers"]["thingprism"]["base_url"] == "https://thingroute.com"
    assert kimi_data["default_model"] == "thingprism"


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

    # Apply account via runner writes file cleanly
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
        for _ in range(40):
            cmds = computer.commands()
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
