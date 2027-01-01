"""Pointing the user's own copy of a tool at an API key or the gateway, and back to what it was."""

import json
import stat
import sys
import tomllib
import uuid
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.core.errors import Conflict
from thingprism.integrations.providers.base import CliApiSwitch, Machine, ToolFailed
from thingprism.integrations.providers.claude.profile import without_other_service
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit import editing
from thingprism.integrations.toolkit.editing import EditFailed
from thingprism.modules.devices import service
from thingprism.modules.identity.models import User
from thingprism.runner.host import Host
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.protocol import Command, Kind

from .conftest import OWNER, add_member, login_as
from .hub import Hub

KEY = "sk-canary-0123456789abcdef"
ADDRESS = "https://relay.example"
SIGNED_IN = '{"auth_mode": "chatgpt", "OPENAI_API_KEY": null, "tokens": {"access_token": "canary-token"}}'


class Here:
    """A person's computer with the settings they have."""

    def __init__(self, folder: Path) -> None:
        self.home, self.backups = folder / "home", folder / "backups"
        self.machine = Machine(
            system="macos" if sys.platform == "darwin" else "linux",
            home=self.home,
            environ={},
            find_command=lambda _name: None,
        )

    def write(self, name: str, text: str) -> Path:
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def switch(self, tool: str, model: str | None = None, *, address: str = ADDRESS, **more: Any) -> Path:
        found = switcher(tool)
        protocol, key = more.get("protocol", found.protocols[0]), more.get("key", KEY)
        return found.point(self.machine, protocol, address, key, model, self.backups, more.get("small"))

    def back(self, tool: str) -> Path | None:
        revert = switcher(tool).revert
        assert revert is not None
        return revert(self.machine, self.backups)

    def seen(self, tool: str) -> tuple[str | None, str | None, bool] | None:
        inspect = switcher(tool).inspect
        assert inspect is not None
        found = inspect(self.machine, self.backups)
        return (found.base_url, found.model, found.managed) if found else None


def switcher(tool: str) -> CliApiSwitch:
    provider = registry.get(tool)
    assert provider is not None and provider.cli is not None and provider.cli.api_switch is not None
    return provider.cli.api_switch


@pytest.fixture
def here(tmp_path: Path) -> Here:
    return Here(tmp_path)


# ---------------------------------------------------------------- every tool

MINE = {
    "codex": (
        ".codex/config.toml",
        '# mine\nmodel_provider = "other"\nmodel = "other-1"\napproval_policy = "never"\n\n'
        '[model_providers.other]\nname = "Other"\nbase_url = "https://other.example/v1"\n',
    ),
    "claude": (
        ".claude/settings.json",
        '{\n  // mine\n  "theme": "dark",\n  "env": {\n    "KEEP": "1",\n'
        '    "ANTHROPIC_BASE_URL": "https://other.example",\n    "ANTHROPIC_AUTH_TOKEN": "sk-mine",\n'
        '    "ANTHROPIC_MODEL": "other-1",\n    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "other-0",\n'
        '    "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"\n  }\n}\n',
    ),
    "opencode": (
        ".config/opencode/opencode.json",
        '{\n  "theme": "system",\n  "provider": {"other": {"name": "Other"}},\n  "model": "other/one"\n}\n',
    ),
    "kimi_code": (
        ".kimi-code/config.toml",
        '# mine\ndefault_model = "k3"\n\n[providers.other]\ntype = "kimi"\nbase_url = "https://other.example"\n'
        '\n[models.k3]\nprovider = "other"\nmodel = "k3"\nmax_context_size = 1000\n',
    ),
    "workbuddy": (
        ".workbuddy/models.json",
        '{\n  "models": [{"id": "own", "name": "Mine"}],\n  "availableModels": ["own"]\n}\n',
    ),
    "gemini": (".gemini/.env", '# mine\nGEMINI_API_KEY="sk-mine"\nOTHER="1"\n'),
    "deepseek_dsh": (".dsh/.env", '# mine\nDEEPSEEK_API_KEY="sk-mine"\nOTHER="1"\n'),
}


def loaded(path: Path) -> Any:
    text = path.read_text()
    if path.suffix == ".toml":
        return tomllib.loads(text)
    if path.name == ".env":
        return text
    return json.loads("\n".join(line for line in text.splitlines() if "// mine" not in line))


def test_every_tool_that_can_be_switched_is_here() -> None:
    assert {p.id for p in registry.all() if p.cli and p.cli.api_switch} == set(MINE)


@pytest.mark.parametrize("tool", MINE)
def test_there_and_back(here: Here, tool: str) -> None:
    name, text = MINE[tool]
    path = here.write(name, text)
    mine = loaded(path)
    assert here.switch(tool, "big") == path
    assert loaded(path) != mine and KEY in path.read_text()
    assert ("mine" in text) == ("mine" in path.read_text()), "comments stay"
    seen = here.seen(tool)
    assert seen is not None and (seen[0] or "").startswith(ADDRESS) and seen[2]
    here.switch(tool, "small", address="https://second.example")  # twice, before going back once
    assert ADDRESS not in path.read_text()
    assert here.back(tool) == path
    assert loaded(path) == mine and KEY not in path.read_text()
    again = here.seen(tool)
    assert again is None or not again[2]
    assert here.back(tool) is None, "there is nothing left of ours"
    assert loaded(path) == mine


@pytest.mark.parametrize("tool", MINE)
def test_where_there_was_nothing(here: Here, tool: str) -> None:
    path = here.switch(tool, "big")
    if here.machine.system != "windows":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, "it holds a key"
    here.back(tool)
    assert loaded(path) in ({}, "", {"env": {}}, {"provider": {}})
    assert here.seen(tool) is None


@pytest.mark.parametrize("tool", MINE)
def test_a_key_is_kept_where_only_the_user_reads_it(here: Here, tool: str) -> None:
    here.write(*MINE[tool])
    here.switch(tool, "big")
    here.switch(tool, "small")
    for path in here.backups.rglob("*"):
        if path.is_file():
            assert stat.S_IMODE(path.stat().st_mode) == 0o600, path


def kept(here: Here) -> list[str]:
    return [p.read_text() for p in here.backups.rglob("*") if p.is_file()]


@pytest.mark.parametrize("tool", MINE)
def test_no_backup_has_a_key_of_ours(here: Here, tool: str) -> None:
    """The file forgets the key when it is taken back, and the backups would have kept it for months."""
    name, text = MINE[tool]
    path = here.write(name, text)
    here.switch(tool, "big")
    here.switch(tool, "small")
    editing.change(path, lambda now: now + "\n", here.backups)  # as when an MCP server is added meanwhile
    assert not any(KEY in each for each in kept(here)) and any(editing.BLANK in each for each in kept(here))
    here.back(tool)
    assert not any(KEY in each for each in kept(here))
    assert text in kept(here), "what was there before anything of ours is whole"


@pytest.mark.parametrize("tool", MINE)
def test_a_key_of_the_gateway_from_an_earlier_version_goes_from_the_backups_as_well(
    here: Here, tool: str
) -> None:
    """That version kept the whole file, and did not write down which key was ours. One of our gateway shows
    it; any other may be one that the user has put there."""
    here.write(*MINE[tool])
    ours = editing.GATEWAY_KEY + "0123456789abcdef"
    with pytest.MonkeyPatch.context() as before:
        before.setattr(editing, "ours", lambda *_: None)
        here.switch(tool, "big", key=ours)
        here.switch(tool, "small", address="https://second.example", key=ours)
    assert any(ours in each for each in kept(here))
    here.back(tool)
    assert not any(ours in each for each in kept(here))


@pytest.mark.parametrize("tool", MINE)
def test_a_key_that_the_user_has_put_there_since_is_not_lost(here: Here, tool: str) -> None:
    """It goes from the settings with everything of ours, and the backup may be the only other place."""
    here.write(*MINE[tool])
    path = here.switch(tool, "big")
    theirs = "sk-theirs-0123456789abcdef"
    file = next(p for p in (path, *here.home.rglob("*")) if p.is_file() and KEY in p.read_text())
    file.write_text(file.read_text().replace(KEY, theirs))
    here.back(tool)
    assert theirs not in file.read_text() and any(theirs in each for each in kept(here))
    assert not any(KEY in each for each in kept(here))


def test_a_key_that_the_user_had_already_stays_in_their_backup(here: Here) -> None:
    """They had set up the service by hand, and have given the same key to ThingPrism."""
    mine = json.dumps({"env": {"ANTHROPIC_AUTH_TOKEN": KEY, "ANTHROPIC_BASE_URL": "https://mine.example"}})
    path = here.write(".claude/settings.json", mine)
    other = here.write(".codex/config.toml", 'model = "gpt"\n')
    here.switch("claude")
    here.switch("codex", "big")
    here.back("claude")
    here.back("codex")
    assert mine in kept(here) and loaded(path) == json.loads(mine), "also where the other file has it from us"
    assert KEY not in other.read_text()
    assert not any(KEY in p.read_text() for p in (here.backups / "codex-config.toml").glob("*"))


def test_the_users_own_key_stays_in_their_backup(here: Here) -> None:
    mine = '{"env": {"ANTHROPIC_AUTH_TOKEN": "sk-mine-0123456789abcdef", "ANTHROPIC_BASE_URL": "https://mine.example"}}'
    path = here.write(".claude/settings.json", mine)
    here.switch("claude")
    here.back("claude")
    assert mine in kept(here) and loaded(path) == json.loads(mine)


# ---------------------------------------------------------------- one by one


def test_codex_never_sends_a_sign_in_to_another_service(here: Here) -> None:
    auth = here.write(".codex/auth.json", SIGNED_IN)
    path = here.switch("codex")
    ours = tomllib.loads(path.read_text())["model_providers"]["thingprism"]
    assert not ours.get("requires_openai_auth"), "Codex would send the ChatGPT sign-in there"
    assert ours["experimental_bearer_token"] == KEY and ours["wire_api"] == "responses"
    here.back("codex")
    assert auth.read_text() == SIGNED_IN
    assert not any("canary-token" in p.read_text() for p in here.backups.rglob("*") if p.is_file())


def test_codex_keeps_the_users_model_unless_one_is_named(here: Here) -> None:
    path = here.write(".codex/config.toml", 'model = "gpt-5.5"\n')
    here.switch("codex")
    assert tomllib.loads(path.read_text())["model"] == "gpt-5.5"
    here.switch("codex", "big")
    here.switch("codex")
    assert tomllib.loads(path.read_text())["model"] == "gpt-5.5", "not the one of the last service"


def test_a_service_of_the_users_own_is_not_called_ours(here: Here) -> None:
    here.write(*MINE["claude"])
    assert here.seen("claude") == ("https://other.example", "other-1", False)
    here.switch("claude")
    path = here.write(*MINE["claude"])  # they set their own again, by hand
    assert here.back("claude") is None
    assert "sk-mine" in path.read_text()


ASKED = {
    # What Claude Code asks for -> the variable that says which model that is, and what it is without it.
    "the conversation": ("ANTHROPIC_MODEL", "claude-opus-4-8"),
    "a title": ("ANTHROPIC_DEFAULT_HAIKU_MODEL", "claude-haiku-4-5"),
    "a plan": ("ANTHROPIC_DEFAULT_OPUS_MODEL", "claude-opus-4-8"),
    "a subagent for sonnet": ("ANTHROPIC_DEFAULT_SONNET_MODEL", "claude-sonnet-4-6"),
    "a subagent for fable": ("ANTHROPIC_DEFAULT_FABLE_MODEL", "claude-fable-5"),
}


def claude_env(here: Here) -> dict[str, str]:
    return loaded(here.home / ".claude/settings.json").get("env", {})


def asked_for(env: dict[str, str]) -> dict[str, str]:
    return {what: env.get(name, usual) for what, (name, usual) in ASKED.items()}


def test_claude_asks_another_service_for_nothing_it_does_not_have(here: Here) -> None:
    here.switch("claude", "deepseek-chat")
    assert set(asked_for(claude_env(here)).values()) == {"deepseek-chat"}
    here.switch("claude", "deepseek-chat", small="deepseek-lite")
    asked = asked_for(claude_env(here))
    assert asked.pop("a title") == "deepseek-lite" and set(asked.values()) == {"deepseek-chat"}
    inspect = switcher("claude").inspect
    found = inspect(here.machine, here.backups) if inspect else None
    assert found is not None and (found.model, found.small_model) == ("deepseek-chat", "deepseek-lite")
    here.switch("claude", "deepseek-chat")
    found = inspect(here.machine, here.backups) if inspect else None
    assert found is not None and found.small_model is None, "the same one is not worth a word"
    here.back("claude")
    assert claude_env(here) == {}


def test_without_a_model_the_service_knows_the_names_of_anthropic(here: Here) -> None:
    here.switch("claude")
    assert asked_for(claude_env(here)) == {what: usual for what, (_, usual) in ASKED.items()}
    here.write(*MINE["claude"])
    here.switch("claude")
    assert claude_env(here)["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "other-0", "as the user had it"
    here.switch("claude", "big")
    here.switch("claude")
    assert claude_env(here)["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "other-0", "not the one of the last service"


def test_what_follows_the_conversation_is_only_said_where_it_was(here: Here) -> None:
    here.switch("claude", "big")
    assert "CLAUDE_CODE_SUBAGENT_MODEL" not in claude_env(here)
    here.back("claude")
    mine = {
        "CLAUDE_CODE_SUBAGENT_MODEL": "claude-sonnet-4-6",
        "ANTHROPIC_SMALL_FAST_MODEL": "claude-haiku-4-5",
    }
    here.write(".claude/settings.json", json.dumps({"env": mine}))
    here.switch("claude", "big", small="little")
    env = claude_env(here)
    assert (env["CLAUDE_CODE_SUBAGENT_MODEL"], env["ANTHROPIC_SMALL_FAST_MODEL"]) == ("big", "little")
    here.back("claude")
    assert claude_env(here) == mine


def test_a_switch_from_before_this_gives_everything_back(here: Here) -> None:
    """0.2.0 left the other models as they were and wrote down only what it had changed itself."""
    mine = {"ANTHROPIC_DEFAULT_HAIKU_MODEL": "mine-small", "ANTHROPIC_MODEL": "mine"}
    now = {**mine, "ANTHROPIC_BASE_URL": ADDRESS, "ANTHROPIC_AUTH_TOKEN": KEY, "ANTHROPIC_MODEL": "big"}
    kept = {"values": {"ANTHROPIC_MODEL": "mine"}, "ours": [ADDRESS]}
    for again in (False, True):
        here.write(".claude/settings.json", json.dumps({"env": now}))
        note = here.backups / "switched" / "claude.json"
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(json.dumps(kept))
        if again:
            here.switch("claude", "bigger")
            assert claude_env(here)["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "bigger"
        here.back("claude")
        assert claude_env(here) == mine


def test_windows_of_an_account_ask_for_no_model_of_that_service(here: Here) -> None:
    here.write(*MINE["claude"])
    here.switch("claude", "deepseek-chat", small="deepseek-lite")
    clean = without_other_service(loaded(here.home / ".claude/settings.json"))
    assert clean["env"] == {"KEEP": "1"} and "deepseek" not in json.dumps(clean)
    own = {"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"}}
    assert without_other_service(own) == own, "what the user has chosen for Anthropic itself stays"


@pytest.mark.parametrize("tool", MINE)
def test_a_tool_with_one_model_passes_over_the_second(here: Here, tool: str) -> None:
    here.write(*MINE[tool])
    path = here.switch(tool, "big", small="little")
    assert ("little" in path.read_text()) is (tool == "claude")
    provider = registry.get(tool)
    assert provider is not None and provider.describe().cli_switch_small_model is (tool == "claude")


def test_opencode_speaks_each_format_with_its_own_package(here: Here) -> None:
    for protocol, package, address in (
        ("chat", "@ai-sdk/openai-compatible", "https://relay.example"),
        ("responses", "@ai-sdk/openai", "https://relay.example"),
        ("messages", "@ai-sdk/anthropic", "https://relay.example/v1"),
    ):
        ours = json.loads(here.switch("opencode", "big", protocol=protocol).read_text())["provider"][
            "thingprism"
        ]
        assert (ours["npm"], ours["options"]["baseURL"]) == (package, address)
        assert list(ours["models"]) == ["big"]


def test_kimi_code_and_its_predecessor(here: Here) -> None:
    former = here.write(".kimi/config.toml", "")
    assert here.switch("kimi_code", "big") == former
    assert tomllib.loads(former.read_text())["providers"]["thingprism"]["type"] == "openai_legacy"
    now = here.write(".kimi-code/config.toml", "")
    assert here.switch("kimi_code", "big") == now
    assert tomllib.loads(now.read_text())["providers"]["thingprism"]["type"] == "openai"


def test_workbuddy_gets_a_model_in_the_documented_form(here: Here) -> None:
    path = here.write(*MINE["workbuddy"])
    here.switch("workbuddy", "big", address="https://relay.example/v1")
    whole = json.loads(path.read_text())
    assert whole["models"][0] == {
        "id": "big",
        "name": "big · ThingPrism",
        "vendor": "ThingPrism",
        "url": "https://relay.example/v1/chat/completions",
        "apiKey": KEY,
        "supportsToolCall": True,
    }
    assert whole["availableModels"] == ["own", "big"]


SIGNED_IN_WITH_GOOGLE = (
    '{\n  // mine\n  "ui": {"theme": "GitHub"},\n'
    '  "security": {"auth": {"selectedType": "oauth-personal"}}\n}\n'
)


def gemini_settings(here: Here) -> dict[str, Any]:
    return loaded(here.home / ".gemini/settings.json")


def test_gemini_uses_the_key_although_google_was_chosen(here: Here) -> None:
    """The choice made once wins over every variable, and a project's own ``.env`` hides ours."""
    path = here.write(".gemini/settings.json", SIGNED_IN_WITH_GOOGLE)
    google = here.write(".gemini/oauth_creds.json", '{"access_token": "canary-token"}')
    written = here.switch("gemini", "big").read_text()
    for line in (f'GEMINI_API_KEY="{KEY}"', f'GOOGLE_GEMINI_BASE_URL="{ADDRESS}"', 'GEMINI_MODEL="big"'):
        assert line in written
    ours = gemini_settings(here)
    assert ours["security"]["auth"]["selectedType"] == "gemini-api-key"
    assert ours["advanced"]["ignoreLocalEnv"] is True and "// mine" in path.read_text()
    here.switch("gemini", address="https://second.example")
    here.back("gemini")
    assert path.read_text() == SIGNED_IN_WITH_GOOGLE and "canary-token" in google.read_text()
    assert not any("canary-token" in p.read_text() for p in here.backups.rglob("*") if p.is_file())


@pytest.mark.parametrize(
    "mine",
    [
        {},
        {"security": {}},
        {"security": {"auth": {"selectedType": "gemini-api-key"}, "folderTrust": {"enabled": True}}},
        {"advanced": {"ignoreLocalEnv": False}, "security": {"auth": {}}},
        {"advanced": {"ignoreLocalEnv": True}},
    ],
)
def test_geminis_settings_come_back_as_they_were(here: Here, mine: dict[str, Any]) -> None:
    here.write(".gemini/settings.json", json.dumps(mine))
    here.switch("gemini")
    assert gemini_settings(here) != mine or "advanced" in mine
    here.back("gemini")
    assert gemini_settings(here) == mine


def test_who_signs_in_to_google_again_keeps_that(here: Here) -> None:
    here.switch("gemini")
    changed = gemini_settings(here)
    changed["security"]["auth"]["selectedType"] = "oauth-personal"  # chosen in the program itself
    here.write(".gemini/settings.json", json.dumps(changed))
    assert (here.seen("gemini") or ("", "", False))[2], "it can still be taken back"
    here.back("gemini")
    assert gemini_settings(here) == {"security": {"auth": {"selectedType": "oauth-personal"}}}
    here.switch("gemini")
    here.back("gemini")
    assert gemini_settings(here) == {"security": {"auth": {"selectedType": "oauth-personal"}}}


@pytest.mark.parametrize("name", ["GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL"])
def test_a_key_in_the_shell_is_not_sent_to_another_service(here: Here, name: str) -> None:
    here.machine = replace(here.machine, environ={name: "mine"})
    with pytest.raises(ToolFailed) as caught:
        here.switch("gemini")
    assert (
        caught.value.reason.code == "tool_switch_shell_first" and caught.value.reason.params["name"] == name
    )
    assert not (here.home / ".gemini").exists()


def test_settings_that_cannot_be_read_leave_no_half_of_a_switch(here: Here) -> None:
    here.write(".gemini/settings.json", "{ broken")
    env = here.write(*MINE["gemini"])
    with pytest.raises(EditFailed):
        here.switch("gemini")
    assert env.read_text() == MINE["gemini"][1]


def test_a_block_without_an_end_takes_nothing_along(here: Here) -> None:
    path = here.write(".dsh/.env", '# thingprism:start\nMINE="1"\n')
    here.switch("deepseek_dsh")
    here.back("deepseek_dsh")
    assert 'MINE="1"' in path.read_text()


# ---------------------------------------------------------------- on the computer


def asked(host: Host, **payload: Any) -> tuple[dict[str, Any], str | None]:
    answers: list[tuple[dict[str, Any], str | None]] = []

    def reply(result: dict[str, Any], *, final: bool = True, ok: bool = True, reason: Any = None) -> None:
        answers.append((result, reason.code if reason else None))

    host.handle(Command(id=uuid.uuid4(), kind=Kind.TOOL_APPLY_ACCOUNT, payload=payload), reply)
    return answers[-1]


@pytest.mark.parametrize(
    ("server", "only_there", "address", "why"),
    [
        ("http://127.0.0.1:8736", True, "http://127.0.0.1:8736/v1", None),
        ("http://localhost:9000/", True, "http://localhost:9000/v1", None),
        ("https://hub.example.com", False, "https://hub.example.com/v1", None),
        ("https://hub.example.com", True, None, "tool_gateway_only_there"),
    ],
)
def test_the_gateway_is_where_this_computer_reaches_the_server(
    here: Here, tmp_path: Path, server: str, only_there: bool, address: str | None, why: str | None
) -> None:
    host = Host(Profiles(tmp_path / "profiles"), machine=lambda: here.machine, server=server)
    at = {"path": "/v1", "only_there": only_there}
    result, refused = asked(host, provider="codex", protocol="responses", gateway=at, api_key=KEY)
    assert refused == why and result.get("base_url") == address
    config = here.home / ".codex/config.toml"
    assert config.exists() == (why is None)


def test_a_tool_that_has_to_be_told_a_model(here: Here, tmp_path: Path) -> None:
    host = Host(Profiles(tmp_path / "profiles"), machine=lambda: here.machine)
    _, refused = asked(host, provider="opencode", protocol="chat", base_url=ADDRESS, api_key=KEY)
    assert refused == "tool_switch_needs_model"


# ---------------------------------------------------------------- on the server


def person(hub: Hub, email: str) -> uuid.UUID:
    with hub.session() as session:
        return session.scalars(select(User.id).where(User.email == email)).one()


@pytest.fixture
def answered(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> Callable[[], list[dict[str, Any]]]:
    """Every question to a computer is answered at once. Returns what was asked."""
    seen: list[dict[str, Any]] = []

    def ask(_session: Any, _device: uuid.UUID, kind: Kind, payload: dict[str, Any], **_more: Any) -> Any:
        seen.append({"kind": kind, **payload})
        return {
            "ok": True,
            "config_path": "/home/me/x",
            "base_url": payload.get("base_url") or "http://there/v1",
        }

    monkeypatch.setattr(service, "ask", ask)
    return lambda: seen


def test_each_computer_has_a_key_of_its_own_for_the_gateway(
    hub: Hub, answered: Callable[[], list[dict[str, Any]]]
) -> None:
    hub.serve_keys()
    pool = hub.call("POST", "/pools", status=201, json={"name": "Main", "use": "gateway"})["id"]
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})
    me = person(hub, OWNER["email"])
    first, second = (hub.computer(name, owner_id=me, embedded=False) for name in ("Desk", "Laptop"))
    for computer in (first, second, first):
        done = hub.call(
            "POST", f"/devices/{computer.id}/tools/codex/apply-gateway", json={"pool_id": pool, "model": None}
        )
        assert done["base_url"] == "http://there/v1", "as the computer said"
    keys = [one["api_key"] for one in answered()]
    assert len(set(keys)) == 3 and all(
        one["gateway"] == {"path": "/v1", "only_there": True} for one in answered()
    )
    apps = hub.call("GET", "/gateway/apps")
    assert len(apps) == 2 and {a["pool_id"] for a in apps} == {pool}


@pytest.mark.parametrize("way", ["revert-account", "apply-account"])
def test_the_gateways_key_ends_when_the_tool_works_with_something_else(
    hub: Hub, answered: Callable[[], list[dict[str, Any]]], way: str
) -> None:
    """Only the settings of the tool had it. It would stay valid, and nobody would know what it is for."""
    hub.serve_keys()
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})
    me = person(hub, OWNER["email"])
    desk, laptop = (hub.computer(name, owner_id=me, embedded=False) for name in ("Desk", "Laptop"))
    new = {"provider": "thingroute", "name": "T", "api_key": "sk-good-1"}
    account = hub.call("POST", "/accounts", status=201, json=new)["id"]
    for computer, tool in ((desk, "claude"), (desk, "codex"), (laptop, "claude")):
        hub.call("POST", f"/devices/{computer.id}/tools/{tool}/apply-gateway", json={"pool_id": None})
    hub.call("POST", "/gateway/apps", status=201, json={"name": "Claude Code"})

    def apps() -> set[str]:
        return {a["name"] for a in hub.call("GET", "/gateway/apps")}

    others = {"Codex · Desk", "Claude Code · Laptop", "Claude Code"}
    assert apps() == {"Claude Code · Desk", *others}
    body = {"account_id": account} if way == "apply-account" else None
    hub.call("POST", f"/devices/{desk.id}/tools/claude/{way}", json=body)
    assert apps() == others
    hub.call("POST", f"/devices/{desk.id}/tools/claude/{way}", json=body)
    assert apps() == others, "there is none to end any more"


def test_a_key_stays_valid_when_the_computer_could_not_take_it_back(
    hub: Hub, answered: Callable[[], list[dict[str, Any]]], monkeypatch: pytest.MonkeyPatch
) -> None:
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})
    desk = hub.computer("Desk", owner_id=person(hub, OWNER["email"]), embedded=False)
    hub.call("POST", f"/devices/{desk.id}/tools/claude/apply-gateway", json={"pool_id": None})

    def fails(*_: Any, **_more: Any) -> Any:
        raise Conflict("busy", code="toolkit_file_busy")

    monkeypatch.setattr(service, "ask", fails)
    assert hub.refused("POST", f"/devices/{desk.id}/tools/claude/revert-account")["status"] == 409
    assert [a["name"] for a in hub.call("GET", "/gateway/apps")] == ["Claude Code · Desk"]


def test_the_second_model_goes_along_when_somebody_has_chosen_one(
    hub: Hub, answered: Callable[[], list[dict[str, Any]]]
) -> None:
    hub.serve_keys()
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "local"})
    computer = hub.computer(owner_id=person(hub, OWNER["email"]), embedded=False)
    key = hub.call(
        "POST", "/accounts", status=201, json={"provider": "thingroute", "name": "T", "api_key": "sk-good-1"}
    )["id"]
    for path, chosen in (("apply-gateway", {}), ("apply-account", {"account_id": key})):
        url = f"/devices/{computer.id}/tools/claude/{path}"
        hub.call("POST", url, json={"model": "a", **chosen})
        assert "small_model" not in answered()[-1]
        hub.call("POST", url, json={"model": "a", "small_model": " b ", **chosen})
        assert (answered()[-1]["model"], answered()[-1]["small_model"]) == ("a", "b")


def test_who_may_not_see_a_key_cannot_have_it_written_down(
    hub: Hub, answered: Callable[[], list[dict[str, Any]]]
) -> None:
    hub.serve_keys()
    key = hub.call(
        "POST", "/accounts", status=201, json={"provider": "openai", "name": "Team", "api_key": "sk-good-1"}
    )["id"]
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    computer = hub.computer(owner_id=person(hub, "member@example.com"), embedded=False)
    login_as(hub.client, "member@example.com")
    url = f"/devices/{computer.id}/tools/codex/apply-account"
    assert hub.refused("POST", url, json={"account_id": key})["status"] == 403
    assert answered() == []
