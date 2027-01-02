"""Taking API keys over from CC Switch. Its database here is made up: the table is that of its version 4
(schema 32), and no key, name or address in it is anybody's."""

# ruff: noqa: F401, F811 - fixtures of other files

import base64
import hashlib
import json
import logging
import shutil
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit import cc_switch
from thingprism.integrations.toolkit.cc_switch import Service, managed_servers
from thingprism.integrations.toolkit.cc_switch_others import OTHERS
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.gateway import apps
from thingprism.modules.identity.models import User
from thingprism.modules.logs.models import LogEventRow
from thingprism.runner import kept_services
from thingprism.runner.sealing import Offers

from .conftest import OWNER, add_member, login_as
from .test_instances import World, world
from .test_instances_screen import Another, Served, another, served
from .together import at_once, meeting, no_deadlock, person

__all__ = ["no_deadlock"]

RELAY = "https://relay.example"
KEY = "sk-canary-relay-0123456789abcdef"
OTHER_KEY = "sk-canary-other-fedcba9876543210"
TOKEN = "canary-token-of-a-sign-in"

TABLE = """CREATE TABLE providers (
    id TEXT NOT NULL, app_type TEXT NOT NULL, name TEXT NOT NULL, settings_config TEXT NOT NULL,
    website_url TEXT, category TEXT, created_at INTEGER, sort_index INTEGER, notes TEXT, icon TEXT,
    icon_color TEXT, meta TEXT NOT NULL DEFAULT '{}', is_current BOOLEAN NOT NULL DEFAULT 0,
    in_failover_queue BOOLEAN NOT NULL DEFAULT 0, PRIMARY KEY (id, app_type))"""

Row = tuple[str, dict[str, Any], dict[str, Any]]
"""``(app, settings, category and meta)``."""


def saved(home: Path, *rows: Row | tuple[str, str, dict[str, Any], dict[str, Any]]) -> Path:
    """The database as CC Switch leaves it when it is closed."""
    folder = home / ".cc-switch"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "cc-switch.db"
    path.unlink(missing_ok=True)
    database = sqlite3.connect(path)
    database.execute("PRAGMA journal_mode = WAL")
    database.execute("PRAGMA user_version = 32")
    database.execute(TABLE)
    database.execute("CREATE TABLE mcp_servers (id TEXT PRIMARY KEY, name TEXT, server_config TEXT)")
    database.execute("INSERT INTO mcp_servers VALUES ('docs', 'Docs', '{}')")
    for number, row in enumerate(rows):
        name, app, settings, more = row if len(row) == 4 else (f"{row[0]} {number}", *row)
        meta = {k: v for k, v in more.items() if k != "category"}
        database.execute(
            "INSERT INTO providers (id, app_type, name, settings_config, category, sort_index, notes, meta) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f"id-{number}",
                app,
                name,
                json.dumps(settings),
                more.get("category"),
                number,
                "a note",
                json.dumps(meta),
            ),
        )
    database.commit()
    database.close()
    return path


def claude(url: str | None = RELAY, key: str | None = KEY, **env: str) -> dict[str, Any]:
    found = {"ANTHROPIC_BASE_URL": url, "ANTHROPIC_AUTH_TOKEN": key, **env}
    return {"env": {name: value for name, value in found.items() if value is not None}}


GOOGLE = "https://generativelanguage.googleapis.com"


def entry(name: str = "options", address: str = "baseURL", key: str = KEY, **more: Any) -> dict[str, Any]:
    """The shape most tools share."""
    return {name: {address: RELAY, "apiKey": key}, **more}


def codex(url: str | None = f"{RELAY}/v1", key: str | None = KEY, wire: str = "responses", **auth: Any):
    config = f'model_provider = "x"\n[model_providers.x]\nname = "x"\nwire_api = "{wire}"\n'
    config += f'base_url = "{url}"\n' if url else ""
    return {"auth": {"OPENAI_API_KEY": key, **auth}, "config": config if url else ""}


def other(key: Any = KEY, **more: Any) -> dict[str, Any]:
    """As OpenClaw and Pi have it."""
    return {"baseUrl": RELAY, "apiKey": key, "models": [{"id": "a"}], **more}


def hermes(mode: str | None = None, **more: Any) -> dict[str, Any]:
    return {"name": "x", "base_url": RELAY, "api_key": KEY, **({"api_mode": mode} if mode else {}), **more}


def grok(backend: str = "responses", key: str = KEY) -> dict[str, Any]:
    model = f'base_url = "{RELAY}/v1"\nname = "x"\napi_key = "{key}"\napi_backend = "{backend}"\n'
    return {"config": f'[models]\ndefault = "a"\n[model.a]\nmodel = "a"\n{model}[model.b]\napi_key = "no"\n'}


def read(home: Path, *rows: Any) -> list[Service]:
    saved(home, *rows)
    found = services(home, tools())
    assert found is not None
    return found


def services(home: Path, known: dict[str, cc_switch.Services]) -> list[Service] | None:
    return cc_switch.services(home, known, OTHERS)


def tools() -> dict[str, cc_switch.Services]:
    return {p.id: p.toolkit.services for p in registry.all() if p.toolkit and p.toolkit.services}


# ------------------------------------------------------------------ what it has for each tool


@pytest.mark.parametrize(
    ("kind", "stored", "meta", "address", "speaks"),
    [
        ("claude", claude(), {}, RELAY, "messages"),
        ("claude", claude(), {"apiFormat": "openai_chat"}, RELAY, "chat"),
        ("claude", claude(), {"apiFormat": "openai_responses"}, RELAY, "responses"),
        ("claude", claude(), {"apiFormat": "gemini_native"}, RELAY, "generate"),
        ("claude", claude() | {"api_format": "openai_chat"}, {}, RELAY, "chat"),
        ("claude", claude(None, None, ANTHROPIC_API_KEY=KEY), {}, "https://api.anthropic.com", "messages"),
        ("claude-desktop", claude(), {}, RELAY, "messages"),
        ("codex", codex(), {}, f"{RELAY}/v1", "responses"),
        ("codex", codex(wire="chat"), {}, f"{RELAY}/v1", "chat"),
        ("codex", codex(), {"apiFormat": "openai_chat"}, f"{RELAY}/v1", "chat"),
        ("codex", codex(None), {"category": "official"}, "https://api.openai.com/v1", "responses"),
        ("gemini", {"env": {"GOOGLE_GEMINI_BASE_URL": RELAY, "GEMINI_API_KEY": KEY}}, {}, RELAY, "generate"),
        ("agy", {"env": {"GOOGLE_API_KEY": KEY}}, {}, GOOGLE, "generate"),
        ("grokbuild", grok(), {}, f"{RELAY}/v1", "responses"),
        ("grokbuild", grok("chat_completions"), {}, f"{RELAY}/v1", "chat"),
        ("opencode", entry(npm="@ai-sdk/anthropic"), {}, RELAY, "messages"),
        ("opencode", entry(), {}, RELAY, "chat"),
        ("kimi", {"provider": {"type": "openai", "base_url": RELAY, "api_key": KEY}}, {}, RELAY, "chat"),
        ("dsh", entry(api="anthropic-messages"), {}, RELAY, "messages"),
        ("copilot", {"provider": {"baseUrl": RELAY, "bearerToken": KEY}}, {}, RELAY, "chat"),
        (
            "copilot",
            {"provider": {"type": "anthropic", "baseUrl": RELAY, "apiKey": KEY}},
            {},
            RELAY,
            "messages",
        ),
        ("workbuddy", {"url": f"{RELAY}/v1", "apiKey": KEY}, {}, f"{RELAY}/v1", "chat"),
        ("codebuddy", {"models": [{"url": RELAY, "apiKey": KEY}]}, {}, RELAY, "chat"),
        ("openclaw", other(), {}, RELAY, "chat"),
        ("openclaw", other(api="openai-responses"), {}, RELAY, "responses"),
        ("openclaw", other(api="anthropic-messages"), {}, RELAY, "messages"),
        ("hermes", hermes(), {}, RELAY, "chat"),
        ("hermes", hermes("anthropic_messages"), {}, RELAY, "messages"),
        ("hermes", hermes("codex_responses", baseUrl="https://old.example"), {}, RELAY, "responses"),
        ("hermes", {"baseUrl": RELAY, "apiKey": KEY, "api": "openai-completions"}, {}, RELAY, "chat"),
        ("pi", other(api="openai-completions"), {}, RELAY, "chat"),
        ("pi", other(api="google-generative-ai"), {}, RELAY, "generate"),
        ("pi", {"apiKey": KEY, "models": [{"id": "a"}, {"baseUrl": RELAY, "api": "anthropic-messages"}]},
         {}, RELAY, "messages"),
    ],
)  # fmt: skip
def test_a_service_is_read(
    tmp_path: Path, kind: str, stored: dict[str, Any], meta: dict[str, Any], address: str, speaks: str
) -> None:
    [found] = read(tmp_path, ("Relay", kind, stored, meta))
    assert found.kept is not None, found.why
    assert (found.kept.address, found.kept.speaks, found.kept.key) == (address, speaks, KEY)
    assert (found.id, found.name) == (f"{kind}/id-0", "Relay")
    assert found.tool in tools() or (found.tool is None and kind in ("openclaw", "hermes", "pi"))
    assert KEY not in repr(found), "it may be printed in a traceback"


def jwt(**claims: Any) -> str:
    def part(value: Any) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return f"{part({'alg': 'RS256', 'typ': 'JWT'})}.{part(claims)}.c2lnbmF0dXJl"


SIGN_INS: dict[str, Row] = {
    "official, without a key": ("claude", {"env": {}}, {"category": "official"}),
    "a ChatGPT account": ("codex", codex(None, None, tokens={"access_token": TOKEN}), {}),
    "tokens beside a key": ("codex", codex(tokens={"access_token": TOKEN}), {}),
    "tokens and an address": ("codex", codex(auth_mode="chatgpt"), {}),
    "a personal token": ("codex", codex(None, None, personal_access_token=TOKEN), {}),
    "a token in the settings": ("claude", claude(None, None, CLAUDE_CODE_OAUTH_TOKEN=TOKEN), {}),
    "a token for a key": ("claude", claude(None, "sk-ant-oat01-canary"), {}),
    "a token for a key of another tool": ("opencode", entry(key="sk-ant-oat01-x"), {}),
    "a JWT of a sign-in": ("codex", codex(None, jwt(iss="https://auth.example.com", scp=["offline"])), {}),
    "an account of CC Switch": ("codex", codex(), {"authBinding": {"source": "managed_account"}}),
    "one that goes through its account": ("claude", claude(), {"providerType": "codex_oauth"}),
    "GitHub Copilot": ("claude", claude("https://api.githubcopilot.com", "x" * 20), {}),
    "GitHub Copilot by its kind": ("claude", claude(), {"providerType": "github_copilot"}),
    "the service behind ChatGPT": ("codex", codex("https://chatgpt.com/backend-api/codex"), {}),
    "a Kimi account": (
        "kimi", {"provider": {"type": "kimi", "base_url": RELAY, "api_key": "", "oauth": {"key": "x"}}}, {},
    ),
}  # fmt: skip


@pytest.mark.parametrize("which", SIGN_INS)
def test_a_sign_in_is_left_where_it_is(tmp_path: Path, which: str) -> None:
    [found] = read(tmp_path, SIGN_INS[which])
    assert (found.kept, found.why) == (None, cc_switch.SIGN_IN)


@pytest.mark.parametrize(
    ("row", "why"),
    [
        (("claude", claude(key=""), {}), cc_switch.NO_KEY),
        (("claude", claude(key="${MY_KEY}"), {}), cc_switch.NO_KEY),
        (("opencode", entry(key="{env:MY_KEY}"), {}), cc_switch.NO_KEY),
        (("claude", claude(key="PROXY_MANAGED"), {}), cc_switch.NO_KEY),
        (("claude", claude(key="在这里填 Key"), {}), cc_switch.NO_KEY),
        (("claude", claude(key="x" * 1001), {}), cc_switch.NO_KEY),
        (("opencode", {"options": {"apiKey": KEY}}, {}), cc_switch.NO_KEY),
        (("claude", claude(key=f"{apps.PREFIX}abcdef"), {}), cc_switch.OURS),
        (("mcode", other(), {}), cc_switch.OTHER_TOOL),
        (("openclaw", other("${RELAY_KEY}"), {}), cc_switch.NO_KEY),
        (("openclaw", other({"source": "env", "id": "RELAY_KEY"}), {}), cc_switch.NO_KEY),
        (("openclaw", other(api="ollama"), {}), cc_switch.OTHER_FORMAT),
        (("hermes", {"base_url": RELAY, "key_env": "RELAY_KEY"}, {}), cc_switch.NO_KEY),
        (("hermes", hermes("bedrock_converse"), {}), cc_switch.OTHER_FORMAT),
        (("pi", other("$RELAY_KEY"), {}), cc_switch.NO_KEY),
        (("pi", other("sk-${PART}-0123"), {}), cc_switch.NO_KEY),
        (("pi", other("!security find-generic-password -w"), {}), cc_switch.NO_KEY),
        (("pi", other(api="mistral-conversations"), {}), cc_switch.OTHER_FORMAT),
        (("opencode", entry(npm="@ai-sdk/amazon-bedrock"), {}), cc_switch.OTHER_FORMAT),
    ],
)  # fmt: skip
def test_what_is_no_key(tmp_path: Path, row: Row, why: str) -> None:
    [found] = read(tmp_path, row)
    assert (found.kept, found.why) == (None, why)


def test_signs_that_pi_reads_are_written_out(tmp_path: Path) -> None:
    [found] = read(tmp_path, ("pi", other("sk-a$$b$!c$5"), {}))
    assert found.kept is not None and found.kept.key == "sk-a$b!c$5"


def test_a_key_that_is_a_jwt(tmp_path: Path) -> None:
    """Some services have such keys. They do not name an address they came from."""
    key = jwt(iss="service", sub="1")
    [found] = read(tmp_path, ("claude", claude(key=key), {}))
    assert found.kept is not None and found.kept.key == key


def test_rows_nobody_can_read_do_no_harm(tmp_path: Path) -> None:
    path = saved(tmp_path, ("claude", claude(), {}), ("codex", codex(), {}), ("claude", {}, {}))
    with sqlite3.connect(path) as database:
        database.execute("UPDATE providers SET settings_config = 'no json' WHERE id = 'id-0'")
        database.execute("UPDATE providers SET settings_config = '[1]', meta = 'x' WHERE id = 'id-2'")
    found = services(tmp_path, tools())
    assert found is not None and [bool(each.kept) for each in found] == [False, False, True]
    broken = codex()
    broken["config"] = "= no toml"
    [found_one] = read(tmp_path, ("codex", broken, {}))
    assert found_one.kept is not None and found_one.kept.address == "https://api.openai.com/v1"


@pytest.mark.parametrize("what", ["nothing", "not a database", "without the table", "a folder"])
def test_without_a_cc_switch_we_can_read(tmp_path: Path, what: str) -> None:
    path = tmp_path / ".cc-switch" / "cc-switch.db"
    if what != "nothing":
        path.parent.mkdir()
    if what == "not a database":
        path.write_bytes(b"x" * 5000)
    elif what == "without the table":
        sqlite3.connect(path).execute("CREATE TABLE other (id TEXT)").connection.close()
    elif what == "a folder":
        path.mkdir()
    assert services(tmp_path, tools()) is None and managed_servers(tmp_path) == frozenset()


# ------------------------------------------------------------------ it is only looked at


def fingerprint(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}


def test_nothing_is_changed_and_nothing_left_beside_it(tmp_path: Path) -> None:
    folder = saved(tmp_path, ("claude", claude(), {})).parent
    before = fingerprint(folder)
    assert list(before) == ["cc-switch.db"], "it was closed properly"
    assert services(tmp_path, tools()) and managed_servers(tmp_path) == {"docs"}
    assert fingerprint(folder) == before


def test_while_cc_switch_runs_the_newest_is_read(tmp_path: Path) -> None:
    path = saved(tmp_path, ("claude", claude(), {}))
    running = sqlite3.connect(path)
    try:
        settings = json.dumps(claude(key=OTHER_KEY))
        running.execute("UPDATE providers SET settings_config = ?", (settings,))
        running.commit()
        assert path.with_name("cc-switch.db-wal").stat().st_size > 0
        before = fingerprint(path.parent)
        [found] = services(tmp_path, tools()) or []
        assert found.kept is not None and found.kept.key == OTHER_KEY
        after = fingerprint(path.parent)
        for name in ("cc-switch.db", "cc-switch.db-wal"):
            assert after[name] == before[name]
    finally:
        running.close()


# ------------------------------------------------------------------ what leaves the computer


def test_the_list_has_no_key_and_the_keys_are_sealed(tmp_path: Path) -> None:
    saved(
        tmp_path, ("claude", claude(), {}), ("codex", codex(key=OTHER_KEY), {}), SIGN_INS["a ChatGPT account"]
    )
    salt = b"s" * 32
    listed = kept_services.told(tmp_path, registry.all(), {"salt": base64.b64encode(salt).decode()})
    assert "canary" not in json.dumps(listed)
    first = listed["services"][0]
    assert (first["hint"], first["print"]) == ("…cdef", kept_services.key_print(salt, KEY))
    assert first["print"] != kept_services.key_print(b"t" * 32, KEY), "of no use to anybody who has another"

    number, offers = uuid.uuid4(), Offers()
    wanted = {"rows": ["claude/id-0", "codex/id-2"], "number": str(number),
              "public_key": base64.b64encode(offers.offer(number)).decode()}  # fmt: skip
    answer = kept_services.told(tmp_path, registry.all(), wanted)
    assert "canary" not in json.dumps(answer)
    opened = json.loads(offers.open(number, base64.b64decode(answer["sealed"]), kept_services.about(number)))
    assert opened["keys"] == {"claude/id-0": KEY}, "only what was asked for, and never a sign-in"


# ------------------------------------------------------------------ through the server


Desk = tuple[World, str]


@pytest.fixture
def desk(world: World) -> Desk:
    return world, world.devices()[0]["id"]


def url(world: World, device: str) -> str:
    return f"{world.url}/accounts/cc-switch/{device}"


def look(desk: Desk) -> dict[str, Any]:
    world, device = desk
    answer = world.client.get(url(world, device))
    assert answer.status_code == 200, answer.text
    assert "canary" not in answer.text
    return answer.json()


def take(desk: Desk, *rows: str, client: TestClient | None = None) -> dict[str, Any]:
    world, device = desk
    answer = (client or world.client).post(url(world, device), json={"rows": list(rows)})
    assert answer.status_code == 200, answer.text
    assert "canary" not in answer.text
    return answer.json()


def key_of(world: World, account: str) -> str:
    with world.app.state.session_factory() as session:
        return accounts.secret(session, world.app.state.secret_box, uuid.UUID(account))


def shown(found: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(s["name"], s["provider"], s["base_url"], s["speaks"], s["tools"]) for s in found["services"]]


def test_one_service_for_several_tools_is_one_account(desk: Desk) -> None:
    world, _ = desk
    saved(
        world.computer.home,
        ("Relay", "claude", claude(), {}),
        ("Relay for Codex", "codex", codex(), {}),
        ("Relay for Gemini", "gemini", {"env": {"GOOGLE_GEMINI_BASE_URL": RELAY, "GEMINI_API_KEY": KEY}}, {}),
        ("Second key", "claude", claude(key=OTHER_KEY), {"proxyUrl": "http://user:canary@proxy.example:1"}),
    )
    found = look(desk)
    assert found["found"] and found["left_out"] == []
    assert sorted(shown(found)) == [
        ("Relay", "custom", f"{RELAY}/v1", ["messages", "responses"], ["claude", "codex"]),
        ("Relay for Gemini", "custom", RELAY, ["generate"], ["gemini"]),
        ("Second key", "custom", RELAY, ["messages"], ["claude"]),
    ]
    assert [s["name"] for s in found["services"] if s["own_proxy"]] == ["Second key"]
    assert {s["key_hint"] for s in found["services"]} == {"…cdef", "…3210"}
    relay = next(s for s in found["services"] if s["name"] == "Relay")
    taken = take(desk, *relay["rows"])
    assert taken["skipped"] == []
    [account] = taken["created"]
    assert (account["name"], account["provider"], account["base_url"]) == ("Relay", "custom", f"{RELAY}/v1")
    assert account["options"]["speaks"] == "auto" and account["note"] == "", "notes may say anything"
    assert key_of(world, account["id"]) == KEY
    assert [s["name"] for s in look(desk)["services"] if s["known"]] == ["Relay"]


@pytest.mark.parametrize(
    ("kind", "stored", "provider", "base_url"),
    [
        ("claude", claude(None), "anthropic", None),
        ("claude", claude("https://api.deepseek.com/anthropic"), "deepseek", None),
        ("codex", codex("https://api.deepseek.com"), "deepseek", None),
        ("codex", codex(None), "openai", None),
        ("claude", claude("https://openrouter.ai/api"), "openrouter", None),
        ("gemini", {"env": {"GEMINI_API_KEY": KEY}}, "google", None),
        # The same vendor, and another door that only the plan for programming opens.
        ("codex", codex("https://open.bigmodel.cn/api/coding/paas/v4", wire="chat"), "custom",
         "https://open.bigmodel.cn/api/coding/paas/v4"),
        # The vendor's address, with an interface it does not have there.
        ("claude", claude("https://api.mistral.ai/v1"), "custom", "https://api.mistral.ai/v1"),
    ],
)  # fmt: skip
def test_the_vendor_is_known_by_its_address(
    desk: Desk, kind: str, stored: dict[str, Any], provider: str, base_url: str | None
) -> None:
    saved(desk[0].computer.home, ("x", kind, stored, {}))
    [service] = look(desk)["services"]
    assert (service["provider"], service["base_url"]) == (provider, base_url)
    [account] = take(desk, *service["rows"])["created"]
    assert (account["provider"], account["base_url"], account["name"]) == (provider, base_url, "x")


def test_what_is_left_out_says_why(desk: Desk) -> None:
    saved(
        desk[0].computer.home,
        ("Official", "claude", {"env": {}}, {"category": "official"}),
        ("Account", "codex", codex(tokens={"access_token": TOKEN}), {}),
        ("Empty", "claude", claude(key=""), {}),
        ("Plain HTTP", "claude", claude("http://relay.example"), {}),
        ("Nonsense", "claude", claude("relay"), {}),
        ("Good", "claude", claude(), {}),
    )
    found = look(desk)
    assert [s["name"] for s in found["services"]] == ["Good"]
    assert [(s["name"], s["reason"]["code"]) for s in found["left_out"]] == [
        ("Official", "cc_switch_sign_in"),
        ("Empty", "cc_switch_no_key"),
        ("Plain HTTP", "base_url_invalid"),
        ("Nonsense", "base_url_invalid"),
        ("Account", "cc_switch_sign_in"),
    ]
    # Asked for all the same, by a page that was made up: it does not come.
    taken = take(desk, "codex/id-1", "claude/id-3")
    assert taken["created"] == []
    assert {s["reason"]["code"] for s in taken["skipped"]} == {"base_url_invalid", "cc_switch_changed"}


def test_what_has_gone_meanwhile(desk: Desk) -> None:
    home = desk[0].computer.home
    saved(home, ("Relay", "claude", claude(), {}))
    [service] = look(desk)["services"]
    saved(home)
    taken = take(desk, *service["rows"])
    assert taken["created"] == [] and [s["reason"]["code"] for s in taken["skipped"]] == ["cc_switch_changed"]


def test_one_that_is_there_already(desk: Desk) -> None:
    """Also when the key stands with a paused account; not when it is another service's."""
    world, _ = desk
    saved(
        world.computer.home,
        ("Relay", "claude", claude(), {}),
        ("Same key", "claude", claude("https://b.example"), {}),
    )
    [account] = take(desk, "claude/id-0")["created"]
    world.client.patch(f"{world.url}/accounts/{account['id']}", json={"paused": True})
    assert [(s["name"], s["known"]) for s in look(desk)["services"]] == [("Relay", True), ("Same key", False)]
    again = take(desk, "claude/id-0")
    assert again["created"] == [] and again["skipped"][0]["reason"]["code"] == "import_twice"
    assert len(take(desk, "claude/id-1")["created"]) == 1


@pytest.mark.usefixtures("no_deadlock")
def test_taken_twice_at_the_same_moment(desk: Desk) -> None:
    world, device = desk
    saved(world.computer.home, ("Relay", "claude", claude(), {}))
    people = person(world.app), person(world.app)
    with meeting(world.app, at="accounts"):
        answers = at_once(
            *[lambda p=p: p.post(url(world, device), json={"rows": ["claude/id-0"]}) for p in people]
        )
    assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
    assert sorted(len(a.json()["created"]) for a in answers) == [0, 1]


def test_no_key_is_written_down_anywhere(desk: Desk, caplog: pytest.LogCaptureFixture) -> None:
    world, _ = desk
    caplog.set_level(logging.DEBUG)
    saved(world.computer.home, ("Relay", "claude", claude(), {}), SIGN_INS["tokens beside a key"])
    look(desk)
    take(desk, "claude/id-0")
    world.app.state.log_keeper.flush()
    with world.app.state.session_factory() as session:
        for model in (Account, AuditEvent, DeviceCommand, LogEventRow):
            for row in session.scalars(select(model)):
                assert "canary" not in str({c.key: getattr(row, c.key) for c in model.__mapper__.columns}), (
                    model
                )
        [event] = session.scalars(select(AuditEvent).where(AuditEvent.action == "account.imported"))
        assert event.details == {"count": 1, "from": "CC Switch"}
    assert "canary" not in caplog.text


def test_a_mistake_of_the_computer_tells_no_key(
    desk: Desk, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    world, device = desk
    saved(world.computer.home, ("Relay", "claude", claude(), {}))

    def fails(*_: Any) -> bytes:
        raise RuntimeError("it broke")

    monkeypatch.setattr(kept_services, "seal", fails)
    answer = world.client.post(url(world, device), json={"rows": ["claude/id-0"]})
    assert answer.json()["error"]["code"] == "computer_error"
    assert "canary" not in answer.text + caplog.text


def test_without_cc_switch_nothing_is_offered(desk: Desk) -> None:
    assert look(desk) == {"found": False, "services": [], "left_out": []}


def test_a_computer_with_an_earlier_version(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """It does not know the question and answers what it always did."""
    saved(desk[0].computer.home, ("Relay", "claude", claude(), {}))
    monkeypatch.setattr(devices, "ask", lambda *_a, **_k: {"tools": [], "sources": []})
    assert look(desk)["found"] is False


# ------------------------------------------------------------------ whose computer


def test_an_address_that_only_that_computer_reaches(
    world: World, served: Served, another: Callable[..., Another]
) -> None:
    study = another(OWNER["email"])
    with world.app.state.session_factory.begin() as session:
        session.get_one(Device, study.id).allow_manage = True
    saved(
        study.computer.home,
        ("Local", "claude", claude("http://127.0.0.1:4000"), {}),
        ("Relay", "claude", claude(), {}),
    )
    found = look((world, str(study.id)))
    assert [s["name"] for s in found["services"]] == ["Relay"]
    [left] = found["left_out"]
    assert (left["reason"]["code"], left["reason"]["params"]) == (
        "cc_switch_only_there",
        {"name": "书房的电脑"},
    )
    [account] = take((world, str(study.id)), "claude/id-1")["created"]
    assert key_of(world, account["id"]) == KEY


@pytest.mark.parametrize(
    ("whose", "why"),
    [("the server's own", "device_is_servers_own"), ("one that is shared", "device_owner_only")],
)
def test_what_somebody_else_has_saved_is_theirs(
    world: World, served: Served, another: Callable[..., Another], whose: str, why: str
) -> None:
    study = another(OWNER["email"])
    for home in (world.computer.home, study.computer.home):
        saved(home, ("Relay", "claude", claude(), {}))
    with world.app.state.session_factory.begin() as session:
        shared = session.get_one(Device, study.id)
        shared.access, shared.allow_manage = "workspace", True
    [servers] = [d["id"] for d in world.devices() if d["is_this"]]
    add_member(world.app, world.workspace_id, "ann@example.com", "admin")
    ann = TestClient(world.app)
    login_as(ann, "ann@example.com")
    there = url(world, servers if whose == "the server's own" else str(study.id))
    for answer in (ann.get(there), ann.post(there, json={"rows": ["claude/id-0"]})):
        assert (answer.status_code, answer.json()["error"]["code"]) == (403, why)


def test_a_member_without_the_right_to_add_accounts(desk: Desk) -> None:
    world, device = desk
    add_member(world.app, world.workspace_id, "bob@example.com", "member")
    bob = TestClient(world.app)
    login_as(bob, "bob@example.com")
    assert bob.get(url(world, device)).json()["error"]["code"] == "permission_denied"
