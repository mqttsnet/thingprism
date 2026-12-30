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

    # 5. Inspect detects non-secret active endpoint/model and revert cleans only ThingPrism entries.
    for provider, expected_url, expected_model in (
        (claude, "https://thingroute.com", "claude-opus-4-6"),
        (codex, "https://thingroute.com/v1", "gpt-5.4"),
        (opencode, "https://thingroute.com/v1", "gpt-5"),
        (kimi, "https://thingroute.com", "kimi-k2.5"),
    ):
        assert provider.cli is not None and provider.cli.api_switch is not None
        assert provider.cli.api_switch.inspect is not None
        assert provider.cli.api_switch.revert is not None
        seen_cfg = provider.cli.api_switch.inspect(machine)
        assert seen_cfg is not None
        assert seen_cfg.base_url == expected_url
        assert seen_cfg.model == expected_model
        assert seen_cfg.managed is True
        provider.cli.api_switch.revert(machine, backups)
        assert provider.cli.api_switch.inspect(machine) is None

    # Existing user keys survive revert.
    assert json.loads(claude_file.read_text())["env"]["KEEP_ME"] == "1"
    assert tomllib.loads(codex_cfg.read_text())["approval_policy"] == "on-request"
    assert json.loads(oc_file.read_text())["theme"] == "system"

    # 6. Gemini CLI, WorkBuddy, DeepSeek Harness and TRAE: install metadata, toolkit and config switch.
    gemini = registry.get("gemini")
    assert gemini is not None and gemini.cli is not None and gemini.cli.api_switch is not None
    assert "@google/gemini-cli" in " ".join(gemini.cli.install["macos"])
    assert gemini.toolkit is not None
    gemini_env = home / ".gemini" / ".env"
    gemini_env.parent.mkdir(parents=True)
    gemini_env.write_text('USER_FLAG="keep"\n')
    gemini.cli.api_switch.apply(
        machine, "chat", "https://thingroute.com/v1", "sk-canary-gem-1", "gemini-2.5-pro", backups
    )
    assert gemini.cli.api_switch.inspect is not None and gemini.cli.api_switch.revert is not None
    gem_seen = gemini.cli.api_switch.inspect(machine)
    assert gem_seen is not None and gem_seen.base_url == "https://thingroute.com/v1"
    assert gem_seen.model == "gemini-2.5-pro" and gem_seen.managed is True
    gemini.cli.api_switch.revert(machine, backups)
    assert gemini.cli.api_switch.inspect(machine) is None
    assert 'USER_FLAG="keep"' in gemini_env.read_text()

    wb = registry.get("workbuddy")
    assert wb is not None and wb.cli is not None and wb.cli.api_switch is not None
    assert "@tencent-ai/codebuddy-code" in " ".join(wb.cli.install["macos"])
    assert wb.toolkit is not None
    wb_file = home / ".workbuddy" / "models.json"
    wb_file.parent.mkdir(parents=True)
    wb_file.write_text('{\n  "models": [{"id": "keep-user", "name": "Mine"}]\n}\n')
    wb.cli.api_switch.apply(
        machine, "chat", "https://thingroute.com/v1", "sk-canary-wb-1", "deepseek-v3", backups
    )
    assert wb.cli.api_switch.inspect is not None and wb.cli.api_switch.revert is not None
    wb_seen = wb.cli.api_switch.inspect(machine)
    assert wb_seen is not None and wb_seen.base_url == "https://thingroute.com/v1"
    assert wb_seen.model == "deepseek-v3" and wb_seen.managed is True
    wb.cli.api_switch.revert(machine, backups)
    assert wb.cli.api_switch.inspect(machine) is None
    assert [m["id"] for m in json.loads(wb_file.read_text())["models"]] == ["keep-user"]

    dsh = registry.get("deepseek_dsh")
    assert dsh is not None and dsh.cli is not None and dsh.cli.api_switch is not None
    assert "@deepseek-ai/dsh" in " ".join(dsh.cli.install["macos"])
    assert dsh.toolkit is not None
    dsh_env = home / ".dsh" / ".env"
    dsh_env.parent.mkdir(parents=True)
    dsh_env.write_text('CUSTOM_DSH="stay"\n')
    dsh.cli.api_switch.apply(
        machine, "chat", "https://thingroute.com/v1", "sk-canary-dsh-1", "deepseek-reasoner", backups
    )
    assert dsh.cli.api_switch.inspect is not None and dsh.cli.api_switch.revert is not None
    dsh_seen = dsh.cli.api_switch.inspect(machine)
    assert dsh_seen is not None and dsh_seen.base_url == "https://thingroute.com/v1"
    assert dsh_seen.model == "deepseek-reasoner" and dsh_seen.managed is True
    dsh.cli.api_switch.revert(machine, backups)
    assert dsh.cli.api_switch.inspect(machine) is None
    assert 'CUSTOM_DSH="stay"' in dsh_env.read_text()

    trae = registry.get("trae")
    assert trae is not None and trae.cli is not None and trae.toolkit is not None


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


def test_device_apply_gateway_pool_and_revert_account(hub: Hub) -> None:
    hub.serve_keys()
    computer = hub.computer()
    pool_id = hub.call(
        "POST",
        "/pools",
        status=201,
        json={"name": "主力池", "use": "gateway"},
    )["id"]
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})

    seen: list[Command] = []

    def answer_next(count: int) -> None:
        handled = 0
        for _ in range(80):
            cmds = computer.commands()
            for cmd in cmds:
                seen.append(cmd)
                computer.answer(cmd, ok=True, config_path="/home/me/.claude/settings.json", tools=[])
                handled += 1
            if handled >= count:
                return
            threading.Event().wait(0.05)

    worker = threading.Thread(target=answer_next, args=(3,), daemon=True)
    worker.start()

    first = hub.call(
        "POST",
        f"/devices/{computer.id}/tools/claude/apply-gateway",
        json={"pool_id": pool_id, "model": "claude-opus-4-6"},
    )
    assert first["ok"] is True
    assert first["protocol"] == "messages"
    assert first["base_url"].startswith("http://127.0.0.1:")

    # Second switch reuses and rotates the same gateway app instead of creating duplicates.
    hub.call(
        "POST",
        f"/devices/{computer.id}/tools/claude/apply-gateway",
        json={"pool_id": pool_id},
    )
    apps_list = hub.call("GET", "/gateway/apps")
    assert len(apps_list) == 1
    assert apps_list[0]["pool_id"] == pool_id

    reverted = hub.call("POST", f"/devices/{computer.id}/tools/claude/revert-account")
    worker.join(timeout=5)
    assert reverted == {
        "ok": True,
        "provider": "claude",
        "config_path": "/home/me/.claude/settings.json",
    }
    assert [c.kind for c in seen] == [
        Kind.TOOL_APPLY_ACCOUNT,
        Kind.TOOL_APPLY_ACCOUNT,
        Kind.TOOL_REVERT_ACCOUNT,
    ]
    assert seen[0].payload["api_key"].startswith("tpg_")
    assert seen[0].payload["api_key"] != seen[1].payload["api_key"]
