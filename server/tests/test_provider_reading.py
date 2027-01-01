"""What official tools report: who is signed in, what is left, which conversations there were."""

import json
import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.claude.isolation import identify
from thingprism.integrations.providers.claude.profile import without_other_service
from thingprism.integrations.providers.claude.quota import ClaudeQuota, asked_a_model
from thingprism.integrations.providers.codex import quota as codex_quota
from thingprism.integrations.providers.common import who
from thingprism.integrations.providers.registry import registry
from thingprism.runner.host import Host
from thingprism.runner.protocol import AccountSpec, Command, Kind, ToolSpec

from .computer import Computer, wait_until

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    yield made
    made.close()


def read_quota(
    computer: Computer, account: AccountSpec, now: datetime = NOW, *, asked: bool = False, **more: Any
):
    provider = registry.get(account.provider)
    assert provider is not None and provider.quota is not None
    return provider.quota.read(replace(computer.call(account, **more), asked=asked), now)


# ------------------------------------------------------------------ quota


def test_codex_quota(computer: Computer) -> None:
    account = computer.account("codex")
    computer.sign_in(account, "a@example.com")
    reading = read_quota(computer, account)
    assert [(w.kind, w.remaining, w.amount) for w in reading.windows] == [
        ("five_hour", 78, None), ("week", 60, None), ("credits", None, "12.50"),
    ]  # fmt: skip
    assert reading.windows[0].resets_at == datetime.fromtimestamp(1900000000, UTC)
    assert (reading.plan, reading.error, reading.observed_at) == ("Plus", None, NOW)


def test_codex_quota_of_models_with_their_own_limit() -> None:
    main = {"limitId": "codex", "primary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": None}}
    spark = {"limitName": "Spark", "primary": {"usedPercent": 5, "windowDurationMins": 10080, "resetsAt": 1}}
    reading = codex_quota.parse(
        {"rateLimits": main, "rateLimitsByLimitId": {"codex": main, "spark": spark}}, NOW
    )
    assert [(w.kind, w.scope, w.remaining) for w in reading.windows] == [
        ("five_hour", "", 0),
        ("week", "Spark", 95),
    ]


JAN = [int(datetime(2027, 1, day, tzinfo=UTC).timestamp()) for day in (20, 8, 12)]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        (None, None),
        ({}, None),
        ({"availableCount": "2"}, None),
        ({"availableCount": 0, "credits": []}, (0, [])),
        ({"availableCount": 2, "credits": None}, (2, [])),
        (
            {
                "availableCount": 3,
                "credits": [
                    {"id": "a", "status": "available", "expiresAt": JAN[0]},
                    {"id": "b", "status": "available", "expiresAt": JAN[1]},
                    {"id": "c", "status": "available", "expiresAt": None},
                    {"id": "d", "status": "redeemed", "expiresAt": JAN[2]},
                ],
            },
            (3, [8, 20]),
        ),
    ],
)
def test_codex_says_how_often_the_quota_can_be_filled_up(
    computer: Computer, said: Any, expected: tuple[int, list[int]] | None
) -> None:
    account = computer.account("codex")
    computer.sign_in(account, "a@example.com")
    computer.tools.set(resets=said)
    reading = read_quota(computer, account)
    found = reading.resets and (reading.resets.count, [at.day for at in reading.resets.until])
    assert found == expected
    assert len(reading.windows) == 3, "it is no part of what is left"


def test_only_one_request_uses_a_reset_and_it_is_not_this_one(computer: Computer) -> None:
    """It cannot be undone, and its name is nearly that of the one that only reads."""
    account = computer.account("codex")
    computer.sign_in(account, "a@example.com")
    computer.tools.set(resets={"availableCount": 1, "credits": None})
    for asked in (False, True):
        read_quota(computer, account, asked=asked)
    computer.supervisor.start(computer.spec(account))
    allowed = {"initialize", "account/read", "account/rateLimits/read", "accountSession/list",
               "account/login/start", "thread/list"}  # fmt: skip
    assert set(computer.tools.asked) <= allowed and computer.tools.resets_used == []


def test_everything_that_leads_to_using_a_reset() -> None:
    """One file asks for it, one place on the computer calls that, one function of the server sends it, and
    one route calls the function. Whoever adds a second way has to come past this."""
    source = Path(codex_quota.__file__).parents[3]

    def files_with(words: str) -> set[str]:
        return {
            str(f.relative_to(source)) for f in source.rglob("*.py") if re.search(words, f.read_text())
        } - {"integrations/providers/base.py"}

    assert files_with(r"ResetCredit/consume") == {"integrations/providers/codex/resets.py"}
    assert files_with(r"\buse_reset\(") == {"integrations/providers/codex/resets.py", "runner/resets.py"}
    assert files_with(r"\bresets\.use\(") == {"runner/host.py"}
    assert files_with(r'\{"reset": ') == {"modules/accounts/using_resets.py"}
    assert files_with(r"\busing_resets\.start\b") == {"modules/accounts/api.py"}


@pytest.mark.parametrize(
    ("workspace", "no_names", "name"),
    [
        ({"id": "w1", "name": "公司", "kind": "workspace"}, False, "公司"),
        ({"id": "w1", "name": "公司", "kind": "workspace"}, True, None),
        ({"id": "w2", "name": "Me", "kind": "personal"}, False, None),
        (None, False, None),
    ],
)
def test_codex_tells_the_workspace(
    computer: Computer, workspace: dict[str, str] | None, no_names: bool, name: str | None
) -> None:
    computer.tools.set(workspace=workspace, no_names=no_names)
    account = computer.account("codex")
    identity = computer.sign_in(account, "A@example.com").identity
    assert identity is not None and identity.key is not None
    person, here = who.parts(identity.key)
    assert identity.workspace == name and bool(here) is bool(workspace)
    assert (read_quota(computer, account).workspace or "") == here
    computer.tools.set(workspace=None)
    plain = computer.sign_in(computer.account("codex"), "a@example.com").identity
    assert plain is not None and plain.key == person, "the address alone, as it was before"


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_not_knowing_is_never_zero(computer: Computer, tool: str) -> None:
    account = computer.account(tool)
    reading = read_quota(computer, account, asked=True)
    assert reading.windows == [] and reading.error is not None
    assert reading.error.code == "sign_in_needed"
    computer.sign_in(account, "a@example.com")
    computer.tools.set(limits={"rateLimits": {"primary": None}}, usage=False)
    reading = read_quota(computer, account, NOW + timedelta(minutes=10), asked=True)
    assert reading.windows == [] and reading.error is not None
    assert reading.error.code == "quota_not_reported"


def test_a_tool_that_does_not_answer(computer: Computer) -> None:
    account = computer.account("codex")
    computer.sign_in(account, "a@example.com")
    computer.tools.set(silent=True)
    started = time.monotonic()
    reading = read_quota(computer, account, timeout=1.0)
    assert reading.error is not None and reading.error.code == "tool_timeout"
    assert time.monotonic() - started < 8


def test_claude_quota_from_its_own_usage_command_only_when_somebody_asks(computer: Computer) -> None:
    account = computer.account("claude")
    computer.sign_in(account, "a@example.com")
    calls, now = len(computer.tools.calls), datetime.now(UTC)
    by_itself = read_quota(computer, account, now)
    assert by_itself.windows == [] and by_itself.error is not None
    assert by_itself.error.code == "quota_when_used" and len(computer.tools.calls) == calls
    reading = read_quota(computer, account, now, asked=True)
    assert [(w.kind, w.remaining) for w in reading.windows] == [("five_hour", 87), ("week", 40)]
    assert reading.source == "claude_usage" and reading.error is None and not reading.asked_a_model
    assert len(computer.tools.calls) == calls + 1
    # Once in five minutes, however often somebody asks, and never by itself, however old it gets.
    for later, asked in ((4, True), (300, False)):
        again = read_quota(computer, account, now + timedelta(minutes=later), asked=asked)
        assert again.windows == reading.windows and again.observed_at == reading.observed_at
    assert len(computer.tools.calls) == calls + 1


@pytest.mark.parametrize(
    ("answer", "cost"),
    [
        ({"num_turns": 0, "total_cost_usd": 0, "usage": {"input_tokens": 0}, "modelUsage": {}}, False),
        ({"result": "usage"}, False),
        ({"num_turns": 1}, True),
        ({"total_cost_usd": 0.0012}, True),
        ({"usage": {"input_tokens": 0, "cache_read_input_tokens": 12}}, True),
        ({"modelUsage": {"claude-x": {"inputTokens": 3}}}, True),
        ([{"type": "system"}, {"type": "result", "num_turns": 1}], True),
        ("not json", False),
    ],
)
def test_whether_reading_it_has_cost_something(answer: Any, cost: bool) -> None:
    assert asked_a_model(answer if isinstance(answer, str) else json.dumps(answer)) is cost


def test_a_version_that_asks_a_model_is_not_asked_again(computer: Computer) -> None:
    """After a restart as well, until there is another version. What it told is kept."""
    account = computer.account("claude")
    computer.sign_in(account, "a@example.com")

    def ask() -> dict[str, Any]:
        host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)
        spec = ToolSpec(account=account).model_dump(mode="json") | {"asked": True}
        answers: list[dict[str, Any]] = []
        host.handle(
            Command(id=uuid.uuid4(), kind=Kind.QUOTA, payload=spec),
            lambda result, **_more: answers.append(result),
        )
        return answers[-1]

    computer.tools.set(usage_turns=1)
    first = ask()
    assert first["asked_a_model"] and len(first["windows"]) == 2
    calls = len([c for c in computer.tools.calls if c.get("mode") == "usage"])
    provider = registry.get("claude")
    assert provider is not None and isinstance(provider.quota, ClaudeQuota)
    provider.quota._asked.clear()
    second = ask()
    assert second["error"]["code"] == "quota_way_off" and second["windows"] == first["windows"]
    computer.tools.set(usage_turns=0, version="9.9.9 (Claude Code)")
    age_the_note(computer, account)
    assert ask()["error"] is None
    assert len([c for c in computer.tools.calls if c.get("mode") == "usage"]) == calls + 1


def age_the_note(computer: Computer, account: AccountSpec) -> None:
    home = computer.homes(account).account
    assert home is not None
    doc = json.loads((home / ".claude.json").read_text())
    doc["cachedUsageUtilization"]["fetchedAtMs"] -= 3_600_000
    (home / ".claude.json").write_text(json.dumps(doc))


def test_claude_quota_from_a_running_window_costs_nothing(computer: Computer) -> None:
    account = computer.account("claude")
    computer.sign_in(account, "a@example.com")
    home = computer.homes(account).account
    assert home is not None
    limits = {"five_hour": {"used_percentage": 71.4, "resets_at": 1900000000}}
    (home / "tp-status.json").write_text(json.dumps({"session_id": "x", "rate_limits": limits}))
    calls = len(computer.tools.calls)
    reading = read_quota(computer, account, datetime.now(UTC))
    assert [(w.kind, w.remaining) for w in reading.windows] == [("five_hour", 29)]
    assert reading.source == "claude_status_line" and len(computer.tools.calls) == calls


def test_old_figures_stay_with_their_time_when_reading_fails(computer: Computer) -> None:
    account = computer.account("claude")
    computer.sign_in(account, "a@example.com")
    first = read_quota(computer, account, datetime.now(UTC), asked=True)
    computer.tools.set(usage=False)
    later = read_quota(computer, account, datetime.now(UTC) + timedelta(hours=1), asked=True)
    assert later.windows == first.windows and later.observed_at == first.observed_at
    assert later.error is not None


# ------------------------------------------------------------------ identity


def test_who_is_signed_in(computer: Computer) -> None:
    for tool in ("codex", "claude"):
        provider = registry.get(tool)
        assert provider is not None and provider.isolation is not None
        account = computer.account(tool)
        assert provider.isolation.identity(computer.call(account)) is None
        computer.sign_in(account, "Me@Example.com")
        found = provider.isolation.identity(computer.call(account))
        assert found is not None and found.email == "Me@Example.com" and found.plan in ("Plus", "Max")
        assert found.hint is not None and "…" in found.hint


def test_one_person_in_two_organisations_is_two_claude_accounts() -> None:
    def key(organization: str) -> str | None:
        account = {"accountUuid": "u", "organizationUuid": organization, "emailAddress": "a@example.com"}
        found = identify({"loggedIn": True}, {"oauthAccount": account})
        return found.key if found else None

    assert key("personal") != key("team") and key("team") == key("team")
    assert identify({"loggedIn": False}, {"oauthAccount": {"accountUuid": "u"}}) is None
    assert identify(None, {}) is None


# ------------------------------------------------------------------ Claude's two special files


def test_claude_accounts_get_the_mcp_servers_but_not_the_identity(computer: Computer) -> None:
    original = {
        "mcpServers": {"files": {"command": "x"}},
        "oauthAccount": {"accountUuid": "mine"},
        "theme": "dark",
    }
    (computer.home / ".claude.json").write_text(json.dumps(original))
    account = computer.account("claude")
    computer.sign_in(account, "a@example.com")
    home = computer.homes(account).account
    assert home is not None
    profile = json.loads((home / ".claude.json").read_text())
    assert profile["mcpServers"] == {"files": {"command": "x"}} and profile["theme"] == "dark"
    assert profile["oauthAccount"]["accountUuid"] == "account-of-a@example.com"
    # One added in the account stays; one removed from the original goes.
    profile["mcpServers"]["own"] = {"command": "y"}
    (home / ".claude.json").write_text(json.dumps(profile))
    (computer.home / ".claude.json").write_text(json.dumps({"mcpServers": {"new": {"command": "z"}}}))
    computer.call(account)
    servers = json.loads((home / ".claude.json").read_text())["mcpServers"]
    assert sorted(servers) == ["new", "own"]


def test_settings_for_another_service_do_not_reach_the_accounts(computer: Computer) -> None:
    folder = computer.home / ".claude"
    folder.mkdir()
    settings = {"permissions": {"allow": ["Read"]}, "env": {"A": "1"}}
    (folder / "settings.json").write_text(json.dumps(settings))
    account = computer.account("claude")
    computer.call(account)
    home = computer.homes(account).account
    assert home is not None
    own = home / "settings.json"
    assert own.is_symlink()
    other = settings | {"env": {"A": "1", "ANTHROPIC_BASE_URL": "https://relay", "ANTHROPIC_AUTH_TOKEN": "t"}}
    (folder / "settings.json").write_text(json.dumps(other))
    computer.call(account)
    assert not own.is_symlink() and json.loads(own.read_text()) == settings
    # Claude Code saves something: kept, while the original's own changes still arrive.
    own.write_text(json.dumps(settings | {"permissions": {"allow": ["Read", "Bash"]}}))
    (folder / "settings.json").write_text(json.dumps(other | {"outputStyle": "short"}))
    computer.call(account)
    merged = json.loads(own.read_text())
    assert merged["permissions"] == {"allow": ["Read", "Bash"]} and merged["outputStyle"] == "short"
    assert json.loads((folder / "settings.json").read_text())["env"]["ANTHROPIC_AUTH_TOKEN"] == "t"


def test_what_counts_as_another_service() -> None:
    kept = without_other_service(
        {"apiKeyHelper": "x", "env": {"CLAUDE_CODE_USE_BEDROCK": "1", "FOO": "1"}, "hooks": {}}
    )
    assert kept == {"env": {"FOO": "1"}, "hooks": {}}


# ------------------------------------------------------------------ conversations


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_earlier_conversations_are_the_same_for_every_account(computer: Computer, tool: str) -> None:
    accounts = [computer.account(tool), computer.account(tool)]
    for number, account in enumerate(accounts):
        computer.sign_in(account, f"{number}@example.com")
    computer.supervisor.start(computer.spec(accounts[0]))
    provider = registry.get(tool)
    assert provider is not None and provider.conversations is not None
    found = provider.conversations.recent(computer.call(accounts[1]), 10)
    assert [(c.id, c.title, c.project) for c in found] == [
        (computer.tools.started[0]["conversation"], "fix the totals", str(computer.project))
    ]


def test_a_running_window_is_followed(computer: Computer) -> None:
    account = computer.account("codex")
    computer.sign_in(account, "a@example.com")
    computer.supervisor.start(computer.spec(account))
    computer.tools.set(busy=True)
    wait_until(lambda: any(s.activity == "busy" for s in computer.supervisor.look()))
    computer.tools.set(busy=False)
    wait_until(lambda: any(s.activity == "idle" for s in computer.supervisor.look()))
