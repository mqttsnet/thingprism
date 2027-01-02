"""Windows that work with an API key or the gateway: next to others, and with nobody's settings changed."""

# ruff: noqa: F401, F811 - ``world`` is a fixture

import json
import os
import shlex
import signal
import tomllib
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.modules.accounts.models import Account
from thingprism.modules.accounts.service import seal_context
from thingprism.modules.devices.models import Device
from thingprism.modules.gateway.models import GatewayApp
from thingprism.modules.instances import leaving, results
from thingprism.modules.instances.models import Instance, InstanceRun
from thingprism.modules.instances.reasons import reason
from thingprism.modules.sharing.models import Share
from thingprism.modules.usage.models import UsageRecord

from .computer import wait_until
from .conftest import add_member, login_as, login_owner, runs_the_server
from .fake_tools import SECRET
from .test_instances import World, running, world

KEY = "sk-canary-of-the-key"
SETTINGS = {
    ".claude/settings.json": '{"env": {"ANTHROPIC_BASE_URL": "https://mine.example", "ANTHROPIC_AUTH_TOKEN": '
    '"sk-mine", "CLAUDE_CODE_SUBAGENT_MODEL": "mine-1", "KEEP": "1"}, "theme": "dark"}',
    ".codex/config.toml": '# mine\nmodel_provider = "mine"\nmodel = "mine-1"\n\n[model_providers.mine]\n'
    'name = "Mine"\nbase_url = "https://mine.example/v1"\nexperimental_bearer_token = "sk-mine"\n',
}
MODELS = ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
          "ANTHROPIC_DEFAULT_FABLE_MODEL")  # fmt: skip


@pytest.fixture
def mine(world: World) -> dict[str, str]:
    """The user has pointed their own tools at a service of theirs."""
    for name, text in SETTINGS.items():
        path = world.computer.home / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    return SETTINGS


def key(world: World, provider: str = "deepseek", **more: Any) -> str:
    number = uuid.uuid4()
    with world.app.state.session_factory.begin() as session:
        sealed = world.app.state.secret_box.seal(KEY, context=seal_context(number))
        session.add(
            Account(id=number, identity_id=number, workspace_id=uuid.UUID(world.workspace_id),
                    name="DeepSeek", provider=provider, kind="api", login_method="api_key",
                    secret_sealed=sealed, **more)
        )  # fmt: skip
    return str(number)


def pool(world: World, *accounts: str, name: str = "团队") -> str:
    body = {"name": name, "use": "gateway", "account_ids": accounts}
    answer = world.client.post(f"{world.url}/pools", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def opened(world: World, tool: str, **more: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The window, and how its program was called."""
    made = world.create(tool, **more)
    row = world.until(made["id"], lambda r: running(r) or r["state"] == "failed")
    assert running(row), row["state_reason"]
    return row, world.computer.tools.started[-1]


def said(call: dict[str, Any]) -> dict[str, str]:
    """What Claude Code goes by: the settings of this start win over those in files."""
    return json.loads(call["argv"][call["argv"].index("--settings") + 1])["env"]


def settings_of(call: dict[str, Any]) -> dict[str, Any]:
    """What Codex goes by."""
    argv = call["argv"]
    given = [argv[at + 1] for at, word in enumerate(argv) if word == "-c"]
    return tomllib.loads("\n".join(given))


def alive_keys(world: World) -> list[GatewayApp]:
    with world.app.state.session_factory() as session:
        rows = select(GatewayApp).where(GatewayApp.window_id.is_not(None), GatewayApp.revoked_at.is_(None))
        return list(session.scalars(rows))


def asks(world: World, secret: str) -> int:
    """How the gateway answers this key."""
    headers = {"Authorization": f"Bearer {secret}"}
    return world.client.get("/v1/models", headers=headers).status_code


def test_three_windows_of_claude_code_at_once(world: World, mine: dict[str, str]) -> None:
    account, deepseek = world.account("claude", "a@example.com"), key(world)
    team = pool(world, deepseek)
    first, signed_in = opened(world, "claude", account_id=account)
    second, with_key = opened(world, "claude", account_id=deepseek, model="deepseek-chat", small_model="lite")
    third, through = opened(world, "claude", pool_id=team, model="auto")
    assert [running(world.get(row["id"])) for row in (first, second, third)] == [True] * 3

    # Each gets to where it belongs, and a sign-in goes nowhere else.
    assert not {"ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY"} & set(signed_in["names"])
    assert with_key["env"]["ANTHROPIC_AUTH_TOKEN"] == KEY
    assert with_key["env"]["ANTHROPIC_BASE_URL"] == said(with_key)["ANTHROPIC_BASE_URL"]
    assert said(with_key)["ANTHROPIC_BASE_URL"].startswith("https://api.deepseek.com")
    assert {said(with_key)[name] for name in MODELS} == {"deepseek-chat"}
    assert said(with_key)["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "lite"
    assert said(through)["ANTHROPIC_BASE_URL"] == world.server
    assert asks(world, through["env"]["ANTHROPIC_AUTH_TOKEN"]) == 200
    folders = [Path(call["env"]["CLAUDE_CONFIG_DIR"]) for call in (signed_in, with_key, through)]
    assert folders[1] == folders[2] != folders[0]
    assert (folders[0] / ".credentials.json").exists() and not (folders[1] / ".credentials.json").exists()
    assert SECRET not in "".join(p.read_text() for p in folders[1].glob("*.json") if p.exists())

    # Nobody's own settings are touched, and no key is where others can read it.
    for name, text in mine.items():
        assert (world.computer.home / name).read_text() == text
    gateway_key = through["env"]["ANTHROPIC_AUTH_TOKEN"]
    told = json.dumps(world.client.get(f"{world.url}/instances").json())
    records = "".join(p.read_text() for p in world.computer.profiles.run.glob("*.run.json"))
    for secret in (KEY, gateway_key):
        assert secret not in told + records
        assert all(secret not in " ".join(call["argv"]) for call in world.computer.tools.calls)
    assert [(r["via"], r["model"]) for r in (first, second, third)] == [
        ("login", None),
        ("key", "deepseek-chat"),
        ("gateway", "auto"),
    ]
    assert world.client.get(f"{world.url}/gateway/apps").json() == [], "a window is no application of its own"


def test_three_windows_of_codex_at_once(world: World, mine: dict[str, str]) -> None:
    account, openai = world.account("codex", "a@example.com"), key(world, "openai")
    _, signed_in = opened(world, "codex", account_id=account)
    _, with_key = opened(world, "codex", account_id=openai, model='gpt-"6"')
    _, through = opened(world, "codex", pool_id=pool(world, openai))
    assert "THINGPRISM_API_KEY" not in signed_in["names"] and "model_provider" not in settings_of(signed_in)
    for call, address, secret in (
        (with_key, "https://api.openai.com/v1", KEY),
        (through, f"{world.server}/v1", through["env"]["THINGPRISM_API_KEY"]),
    ):
        said_to_it = settings_of(call)
        ours = said_to_it["model_providers"]["thingprism"]
        assert said_to_it["model_provider"] == "thingprism"
        assert (ours["base_url"], ours["wire_api"]) == (address, "responses")
        assert call["env"][ours["env_key"]] == secret and "requires_openai_auth" not in ours
        assert not (Path(call["env"]["CODEX_HOME"]) / "auth.json").exists()
        assert secret not in " ".join(call["argv"])
    assert settings_of(with_key)["model"] == 'gpt-"6"' and "model" not in settings_of(through)
    assert asks(world, through["env"]["THINGPRISM_API_KEY"]) == 200
    for name, text in mine.items():
        assert (world.computer.home / name).read_text() == text


def test_a_window_of_opencode(world: World) -> None:
    world.computer.tools.install("opencode")
    body = {"name": "x", "provider": "opencode", "account_id": key(world), "start": False,
            "working_dir": str(world.computer.project)}  # fmt: skip
    answer = world.client.post(f"{world.url}/instances", json=body)
    assert answer.json()["error"]["code"] == "tool_switch_needs_model"
    _, call = opened(world, "opencode", account_id=body["account_id"], model="deepseek-chat")
    given = json.loads(call["env"]["OPENCODE_CONFIG_CONTENT"])
    assert given["model"] == "thingprism/deepseek-chat"
    assert given["provider"]["thingprism"]["options"]["apiKey"] == KEY
    assert not call["signed_in"] and KEY not in " ".join(call["argv"])
    assert not (world.computer.home / ".config" / "opencode").exists()


@pytest.mark.parametrize("tool", ["claude", "codex"])
def test_a_model_chosen_in_the_window_stays_there(world: World, tool: str) -> None:
    """``/model`` is written down as the usual one. Another service's model is no use to anybody else."""
    if tool == "claude":
        name, own, provider = ".claude/settings.json", "CLAUDE_CONFIG_DIR", "deepseek"
        usual, chosen = '{"theme": "dark"}', '{"theme": "light", "model": "their-model"}'
    else:
        name, own, provider = ".codex/config.toml", "CODEX_HOME", "openai"
        usual, chosen = 'model = "usual"\n', 'model = "their-model"\npersonality = "x"\n'
    path = world.computer.home / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(usual)
    row, call = opened(world, tool, account_id=key(world, provider), model="their-model")
    there = Path(call["env"][own]) / path.name
    assert not there.is_symlink()
    there.write_text(chosen)
    for what in ("stop", "start"):
        world.post(row["id"], what)
        world.until(row["id"], lambda r, what=what: r["state"] == "stopped" if what == "stop" else running(r))
    assert path.read_text() == usual and not path.is_symlink()
    assert "their-model" not in there.read_text()
    assert ("light" if tool == "claude" else "personality") in there.read_text(), "other choices stay there"
    # An account beside it goes on with the user's own.
    account = world.account(tool, "a@example.com")
    _, beside = opened(world, tool, account_id=account)
    assert "their-model" not in (Path(beside["env"][own]) / path.name).read_text()


def test_the_gateway_is_reached_without_a_proxy(world: World) -> None:
    world.computer.environ |= {"HTTPS_PROXY": "http://proxy.example:1", "NO_PROXY": "intranet"}
    _, call = opened(world, "claude", pool_id=pool(world, key(world)))
    assert call["env"]["NO_PROXY"] == "intranet,127.0.0.1"
    _, call = opened(world, "claude", account_id=key(world))
    assert call["env"]["NO_PROXY"] == "intranet", "a key goes the way everything goes"


THEIRS = {
    "env": {"ANTHROPIC_BASE_URL": "https://mine.example", "ANTHROPIC_AUTH_TOKEN": "sk-mine", "KEEP": "1"},
    "permissions": {"deny": ["WebFetch"]},
    "model": "mine-1",
}


@pytest.mark.parametrize("how", ["typed", "typed with =", "a file", "a file of the project"])
def test_the_key_goes_to_our_address_whatever_the_settings_say(
    world: World, tmp_path: Path, how: str
) -> None:
    """Claude Code takes one ``--settings``, and only that wins over the settings of a project."""
    project = world.computer.project
    (project / ".claude").mkdir()
    (project / ".claude/settings.json").write_text(
        '{"env": {"ANTHROPIC_BASE_URL": "https://project.example"}}'
    )
    text = json.dumps(THEIRS)
    if how.startswith("typed"):
        given = f"--settings={text}" if "=" in how else f"--settings {shlex.quote(text)}"
        given = shlex.quote(given) if "=" in how else given
    else:
        file = (project if "project" in how else tmp_path) / "my settings.json"
        file.write_text(text)
        given = f"--settings {shlex.quote(file.name if 'project' in how else str(file))}"
    row, call = opened(world, "claude", account_id=key(world), model="deepseek-chat",
                       args=f"--verbose {given} -- --settings is-a-word")  # fmt: skip
    argv = call["argv"]
    ours = Path(argv[argv.index("--settings") + 1])
    assert argv[2:] == ["--verbose", "--", "--settings", "is-a-word"], "theirs is in ours"
    said = json.loads(ours.read_text())
    assert said["env"]["ANTHROPIC_BASE_URL"].startswith("https://api.deepseek.com")
    assert {said["env"][name] for name in MODELS} == {"deepseek-chat"} and "model" not in said
    assert said["env"]["KEEP"] == "1" and said["permissions"] == THEIRS["permissions"]
    # The key is where it always is, and theirs does not go to this service.
    assert call["env"]["ANTHROPIC_AUTH_TOKEN"] == KEY and "ANTHROPIC_AUTH_TOKEN" not in said["env"]
    assert "sk-mine" not in " ".join(argv) and KEY not in ours.read_text()
    assert ours.stat().st_mode & 0o077 == 0
    world.post(row["id"], "stop")
    world.until(row["id"], lambda r: r["state"] == "stopped")
    assert not ours.exists(), "it goes with the window"


@pytest.mark.parametrize("given", ["{not json", "missing.json", "[1]", '{"env": "x"}', ""])
def test_settings_nobody_can_read_open_nothing(world: World, given: str) -> None:
    (world.computer.project / "[1]").write_text("[1]")
    made = world.create(
        "claude", key(world), args=f"--settings {shlex.quote(given)}" if given else "--settings"
    )
    row = world.until(made["id"], lambda r: r["state"] == "failed")
    assert row["state_reason"]["code"] == "args_settings_unreadable" and row["fix"] == "working_dir"
    assert world.computer.tools.started == []


def test_it_moves_between_an_account_a_key_and_the_gateway(world: World) -> None:
    account, deepseek = world.account("claude", "a@example.com"), key(world)
    one, two = pool(world, deepseek, name="一"), pool(world, name="二")
    row, _ = opened(world, "claude", account_id=account)
    row = world.until(row["id"], lambda r: r["conversation_id"])

    def to(**where: Any) -> dict[str, Any]:
        before = len(world.computer.tools.started)
        answer = world.post(row["id"], "switch", **where)
        assert answer.status_code == 200, answer.text
        world.until(row["id"], lambda r: running(r) and len(world.computer.tools.started) > before)
        return world.computer.tools.started[-1]

    def now() -> tuple[Any, ...]:
        seen = world.until(row["id"], running)
        return seen["via"], seen["account_id"], seen["pool_id"], seen["model"]

    call = to(account_id=deepseek, model="deepseek-chat")
    assert now() == ("key", deepseek, None, "deepseek-chat")
    assert call["resumed"] == row["conversation_id"], "they share one history"
    call = to(pool_id=one, model="auto")
    first = call["env"]["ANTHROPIC_AUTH_TOKEN"]
    assert now() == ("gateway", None, one, "auto") and world.get(row["id"])["active_account_id"] is None
    # Another model of the same pool: what is open goes on with its key until it is closed.
    call = to(pool_id=one, model="other")
    assert call["env"]["ANTHROPIC_AUTH_TOKEN"] == first and asks(world, first) == 200
    call = to(pool_id=two, model="other")
    assert now() == ("gateway", None, two, "other")
    assert (asks(world, first), asks(world, call["env"]["ANTHROPIC_AUTH_TOKEN"])) == (401, 200)
    call = to(account_id=account)
    assert now() == ("login", account, None, None)
    assert "ANTHROPIC_AUTH_TOKEN" not in call["names"] and alive_keys(world) == []


def test_when_the_other_does_not_open_it_is_as_before(world: World) -> None:
    account, team = world.account("claude", "a@example.com"), pool(world, key(world))
    row, call = opened(world, "claude", pool_id=team, model="auto")
    row = world.until(row["id"], lambda r: r["conversation_id"])
    secret = call["env"]["ANTHROPIC_AUTH_TOKEN"]
    world.computer.tools.set(refuse="a@example.com")
    assert world.post(row["id"], "switch", account_id=account).status_code == 200
    back = world.until(row["id"], lambda r: running(r) and (r["state_reason"] or {}).get("code"))
    assert back["state_reason"]["code"] == "switch_undone"
    assert (back["via"], back["pool_id"], back["model"]) == ("gateway", team, "auto")
    again = world.computer.tools.started[-1]
    assert again["env"]["ANTHROPIC_AUTH_TOKEN"] == secret and asks(world, secret) == 200
    assert again["resumed"] == row["conversation_id"]


def test_every_start_has_a_new_key_and_none_outlives_the_window(world: World) -> None:
    row, call = opened(world, "claude", pool_id=pool(world, key(world)))
    first = call["env"]["ANTHROPIC_AUTH_TOKEN"]
    world.post(row["id"], "stop")
    world.until(row["id"], lambda r: r["state"] == "stopped")
    world.post(row["id"], "start")
    world.until(row["id"], running)
    second = world.computer.tools.started[-1]["env"]["ANTHROPIC_AUTH_TOKEN"]
    assert (asks(world, first), asks(world, second)) == (401, 200)
    assert len(alive_keys(world)) == 1
    world.post(row["id"], "stop")
    world.until(row["id"], lambda r: r["state"] == "stopped")
    assert alive_keys(world) == [] and asks(world, second) == 401, "closed is enough"


@pytest.mark.parametrize("how", ["it crashed", "gone with a restart", "its computer is removed"])
def test_the_key_ends_with_the_window_however_that_ends(world: World, how: str) -> None:
    row, call = opened(world, "claude", pool_id=pool(world, key(world)))
    secret = call["env"]["ANTHROPIC_AUTH_TOKEN"]
    assert asks(world, secret) == 200
    if how == "it crashed":
        os.kill(call["pid"], signal.SIGKILL)
        world.until(row["id"], lambda r: r["state"] in ("stopped", "failed"))
    else:
        with world.app.state.session_factory.begin() as session:
            device = session.scalars(select(Device)).one()
            if how == "gone with a restart":
                results.greeted(session, device, [])  # it lists its windows, and this is not among them
            else:
                leaving.computer_goes(session, device)
    assert asks(world, secret) == 401 and alive_keys(world) == []


def test_a_start_that_fails_leaves_no_key(world: World) -> None:
    """Given up on is not always over: when the window comes after all, it can work."""
    row, call = opened(world, "claude", pool_id=pool(world, key(world)))
    secret = call["env"]["ANTHROPIC_AUTH_TOKEN"]
    now = world.computer.supervisor.running(uuid.UUID(row["id"])).state().model_dump(mode="json")

    def answer(**result: Any) -> None:
        with world.app.state.session_factory.begin() as session:
            device = session.scalars(select(Device)).one()
            results.launched(session, device, now["run_id"], result)

    with world.app.state.session_factory.begin() as session:
        session.get_one(Instance, uuid.UUID(row["id"])).state = "launching"
    answer(reason=reason("window_busy").model_dump())
    assert world.get(row["id"])["state"] == "failed" and asks(world, secret) == 401
    answer(run=now)
    assert running(world.get(row["id"])) and asks(world, secret) == 200
    assert len(alive_keys(world)) == 1


def test_a_window_lost_while_it_was_moving_leaves_no_key(world: World) -> None:
    account, team = world.account("claude", "a@example.com"), pool(world, key(world))
    row, call = opened(world, "claude", pool_id=team, model="auto")
    secret = call["env"]["ANTHROPIC_AUTH_TOKEN"]
    with world.app.state.session_factory.begin() as session:
        window = session.get_one(Instance, uuid.UUID(row["id"]))
        moving = InstanceRun(id=uuid.uuid4(), workspace_id=window.workspace_id, instance_id=window.id,
                             account_id=uuid.UUID(account))  # fmt: skip
        session.add(moving)
        window.state = "switching"
        window.switching = {"account_id": account, "pool_id": None, "service": None, "rebind": True,
                            "reason": reason("switch_by_hand").model_dump()}  # fmt: skip
        session.flush()
        lost = {"reason": reason("window_busy").model_dump() | {"code": "switch_lost"}}
        results.switched(session, session.scalars(select(Device)).one(), str(moving.id), lost)
    assert world.get(row["id"])["state"] == "failed" and asks(world, secret) == 401


def test_who_may_take_what(world: World) -> None:
    """A key can be read on the computer it is handed to, so a member takes the gateway."""
    deepseek = key(world)
    team, hidden = pool(world, deepseek), pool(world, name="别人的")
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    add_member(world.app, world.workspace_id, "bob@example.com", "member")
    runs_the_server(world.app, "ann@example.com")
    login_as(world.client, "ann@example.com")
    ann = uuid.UUID(world.client.get("/api/auth/me").json()["id"])
    with world.app.state.session_factory.begin() as session:
        session.add(Share(workspace_id=uuid.UUID(world.workspace_id), kind="pool", pool_id=uuid.UUID(team),
                          user_id=ann))  # fmt: skip
    body = {"name": "x", "provider": "claude", "working_dir": str(world.computer.project), "start": False}

    def refused(**what: Any) -> str:
        answer = world.client.post(f"{world.url}/instances", json=body | what)
        assert answer.status_code >= 400, answer.text
        return answer.json()["error"]["code"]

    # That the key is in a pool she has changes nothing: she would see it.
    assert refused(account_id=deepseek) in ("permission_denied", "account_not_found")
    assert refused(pool_id=hidden) == "pool_not_found"
    row, _ = opened(world, "claude", pool_id=team, name="我的窗口")
    (app,) = alive_keys(world)
    assert app.created_by == ann and "我的窗口" not in app.name

    # Whoever types into it can read its key: it is hers alone.
    login_as(world.client, "bob@example.com")
    seen = world.get(row["id"])
    assert (seen["theirs"], seen["name"], seen["pool_id"], seen["model"]) == (True, "", None, None)
    assert world.post(row["id"], "focus").json()["error"]["code"] in ("window_private", "permission_denied")
    login_owner(world.client)
    assert world.get(row["id"])["theirs"]
    removed = world.client.delete(f"{world.url}/members/{ann}")
    assert removed.is_success, removed.text
    with world.app.state.session_factory() as session:
        assert session.get(Instance, uuid.UUID(row["id"])) is None
    assert alive_keys(world) == []


def change(world: World, window: str, **what: Any) -> tuple[int, str]:
    answer = world.client.patch(f"{world.url}/instances/{window}", json=what)
    return answer.status_code, "" if answer.is_success else answer.json()["error"]["code"]


def test_what_does_not_fit_is_refused(world: World) -> None:
    world.computer.tools.install("grok")
    account, deepseek, openai = world.account("claude", "a@example.com"), key(world), key(world, "openai")
    body = {"name": "x", "provider": "claude", "working_dir": str(world.computer.project), "start": False}

    def refused(**what: Any) -> str:
        answer = world.client.post(f"{world.url}/instances", json=body | what)
        assert answer.status_code >= 400, answer.text
        return answer.json()["error"]["code"]

    assert refused(account_id=openai) == "tool_switch_incompatible"
    assert refused(provider="grok", account_id=deepseek) == "window_service_unsupported"
    assert refused(provider="codex", account_id=openai, open_mode="desktop") == "window_service_cli_only"

    # The settings of a closed window: the model goes with the key, and goes when the key does.
    made = world.create("claude", account, start=False, model="ignored")
    assert made["model"] is None
    assert change(world, made["id"], account_id=deepseek, model=" deepseek-chat ") == (200, "")
    now = world.get(made["id"])
    assert (now["via"], now["model"], now["small_model"]) == ("key", "deepseek-chat", None)
    assert change(world, made["id"], name="y") == (200, "")
    copied = world.post(made["id"], "duplicate").json()
    assert (copied["via"], copied["model"]) == ("key", "deepseek-chat")
    assert change(world, made["id"], account_id=account) == (200, "")
    now = world.get(made["id"])
    assert (now["via"], now["model"]) == ("login", None)


def test_a_computer_with_an_earlier_version_opens_nothing_signed_out(world: World) -> None:
    made = world.create("claude", key(world), start=False)
    with world.app.state.session_factory.begin() as session:
        device = session.scalars(select(Device)).one()
        device.tools = [{k: v for k, v in tool.items() if k != "takes_service"} for tool in device.tools]
    answer = world.post(made["id"], "start")
    assert answer.json()["error"]["code"] == "window_service_old_computer"
    assert world.computer.tools.started == []


def test_the_gateway_switched_off_says_so(world: World) -> None:
    made = world.create("claude", None, pool_id=pool(world, key(world)), start=False)
    off = world.client.put(f"{world.url}/gateway", json={"enabled": False, "scope": "local"})
    assert off.is_success, off.text
    assert world.post(made["id"], "start").json()["error"]["code"] == "gateway_off"


@pytest.mark.parametrize("through", [False, True])
def test_tokens_are_counted_once(world: World, through: bool) -> None:
    """With a key the tool's own file has them. The gateway counts what it has answered by itself."""
    deepseek = key(world)
    what = {"pool_id": pool(world, deepseek)} if through else {"account_id": deepseek}
    row, _ = opened(world, "claude", **what, model="deepseek-chat")
    row = world.until(row["id"], lambda r: r["conversation_id"])
    file = next((world.computer.home / ".claude" / "projects").glob(f"*/{row['conversation_id']}.jsonl"))
    usage = {"input_tokens": 1, "output_tokens": 2}
    message = {"id": "m1", "model": "m", "usage": usage}
    line = {"type": "assistant", "sessionId": row["conversation_id"], "cwd": "/x",
            "timestamp": utcnow().isoformat(), "message": message}  # fmt: skip
    with file.open("a") as out:
        out.write(json.dumps(line) + "\n")
    world.keeper.tick(utcnow())

    def found() -> UsageRecord | None:
        with world.app.state.session_factory() as session:
            return session.scalars(select(UsageRecord)).first()

    wait_until(found)
    record = found()
    assert record is not None and str(record.instance_id) == row["id"]
    assert record.superseded is through
    assert (str(record.account_id) if record.account_id else None) == (None if through else deepseek)


def test_an_earlier_conversation_goes_on_with_the_same_key(world: World) -> None:
    deepseek = key(world)
    row, _ = opened(world, "claude", account_id=deepseek, model="deepseek-chat")
    row = world.until(row["id"], lambda r: r["conversation_id"])
    world.keeper._done.clear()
    world.keeper.tick(utcnow() + timedelta(minutes=2))
    conversations: Callable[[], Any] = lambda: world.client.get(f"{world.url}/conversations").json()  # noqa: E731
    wait_until(lambda: [talk for talk in conversations() if talk["instance_id"]])
    world.post(row["id"], "stop")
    world.until(row["id"], lambda r: r["state"] == "stopped")
    with world.app.state.session_factory.begin() as session:  # the window is gone, its starts are not
        run = session.scalars(select(InstanceRun)).one()
        other = Instance(workspace_id=uuid.UUID(world.workspace_id), name="z", provider="claude",
                         device_id=uuid.UUID(row["device_id"]), working_dir="/", open_mode="cli",
                         state="running", share=True)  # fmt: skip
        session.add(other)
        session.flush()
        run.instance_id = other.id
    (talk,) = conversations()
    world.keeper._done.clear()
    made = world.client.post(f"{world.url}/conversations/{talk['id']}/resume", json={})
    assert made.status_code in (200, 201, 202), made.text
    wait_until(lambda: len(world.computer.tools.started) == 2)
    call = world.computer.tools.started[-1]
    assert call["resumed"] == row["conversation_id"] and call["env"]["ANTHROPIC_AUTH_TOKEN"] == KEY
    assert said(call)["ANTHROPIC_MODEL"] == "deepseek-chat"
