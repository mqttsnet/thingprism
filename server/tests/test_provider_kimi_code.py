"""Kimi Code against a stand-in that behaves as its documentation says: signing in with a code, an account's
own directory, conversations, and the quota from its local server."""

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.base import Homes, Machine
from thingprism.integrations.providers.kimi_code import PROVIDER, quota
from thingprism.integrations.providers.kimi_code.sign_in import CODE
from thingprism.integrations.providers.kimi_code.toolkit import TOOLKIT
from thingprism.integrations.toolkit.servers import Server
from thingprism.runner.protocol import AccountSpec

from .computer import Computer, wait_until
from .fake_tools import SECRET, alive
from .test_provider_sign_in import Attempt

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
TOOL = "kimi_code"


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    made.tools.install("kimi")
    yield made
    made.close()


def read_quota(computer: Computer, account: AccountSpec, *, asked: bool = True, **more: Any):
    assert PROVIDER.quota is not None
    return PROVIDER.quota.read(replace(computer.call(account, **more), asked=asked), NOW)


# ------------------------------------------------------------------ signing in


@pytest.mark.parametrize("code_in_link", [False, True])
def test_with_a_code(computer: Computer, code_in_link: bool) -> None:
    computer.tools.set(code_in_link=code_in_link)
    account = computer.account(TOOL)
    attempt = Attempt(computer, account, "device_code")
    wait_until(lambda: attempt.now.user_code and attempt.now.url)
    assert (attempt.now.user_code, attempt.now.state) == ("K7QD-M2XP", "waiting_code")
    assert attempt.link().startswith("https://www.kimi.com/code/authorize_device")
    computer.tools.set(consent=True)
    done = attempt.end()
    assert done.state == "done" and done.identity is not None and done.identity.email is None
    kept = [p.model_dump_json() for p in attempt.seen] + attempt.run.output
    assert SECRET not in "\n".join(kept) and computer.opened == []
    home = computer.homes(account).account
    assert home is not None and (home / "credentials").is_dir()
    own = computer.home / ".kimi-code"  # shared skills are linked to it; signing in left nothing there
    assert {p.name for p in own.iterdir()} <= {"skills", "plugins"}


def test_saying_no_on_the_page(computer: Computer) -> None:
    computer.tools.set(declined=True)
    done = Attempt(computer, computer.account(TOOL), "device_code").end()
    assert done.state == "failed" and done.reason is not None and done.reason.code == "sign_in_declined"


def test_what_is_a_code() -> None:
    found = [
        CODE.search(t) for t in ("Code: AB12-CD34", "x?user_code=AB12-CD34&a=1", "v1-AB12-CD34", "AB12-CD345")
    ]
    assert [m.group(1) if m else None for m in found] == ["AB12-CD34", "AB12-CD34", None, None]


# ------------------------------------------------------------------ an account's own directory


def test_every_account_has_a_directory_of_its_own(computer: Computer) -> None:
    accounts = [computer.account(TOOL), computer.account(TOOL)]
    computer.sign_in(accounts[0], "")
    isolation = PROVIDER.isolation
    assert isolation is not None
    assert isolation.identity(computer.call(accounts[0])) is not None
    assert isolation.identity(computer.call(accounts[1])) is None
    computer.environ |= {"KIMI_API_KEY": "canary", "KIMI_MODEL_NAME": "canary", "KIMI_DISABLE_TELEMETRY": "1"}
    call = computer.call(accounts[1])
    own = str(computer.homes(accounts[1]).account)
    assert call.env["KIMI_CODE_HOME"] == call.env["KIMI_SHARE_DIR"] == own
    assert "canary" not in call.env.values() and call.env["KIMI_DISABLE_TELEMETRY"] == "1"


def test_the_users_own_choice_of_a_directory_is_kept(tmp_path: Path) -> None:
    isolation = PROVIDER.isolation
    assert isolation is not None
    machine = Machine(system="linux", home=tmp_path, environ={"KIMI_CODE_HOME": "/data/kimi"})
    original = isolation.original(machine)
    assert original == Path("/data/kimi")
    assert isolation.environment(Homes(account=None, original=original), machine) == {
        "KIMI_CODE_HOME": "/data/kimi"
    }


# ------------------------------------------------------------------ conversations


def test_a_conversation_is_found_and_taken_up_again(computer: Computer) -> None:
    account, other = computer.account(TOOL), computer.account(TOOL)
    computer.sign_in(account, "")
    spec = computer.spec(account)
    computer.supervisor.start(spec)
    number = computer.tools.started[0]["conversation"]
    assert PROVIDER.conversations is not None
    (found,) = PROVIDER.conversations.recent(computer.call(account), 10)
    assert (found.id, found.title, found.project) == (number, "fix the totals", str(computer.project))
    assert PROVIDER.conversations.recent(computer.call(other), 10) == [], "every account has its own"
    assert [s.conversation_id for s in computer.supervisor.look()] == [number]
    computer.supervisor.stop(spec.instance_id)
    computer.supervisor.start(computer.spec(account, resume=number))
    assert computer.tools.started[1]["argv"] == ["--session", number]
    assert computer.tools.started[1]["cwd"] == str(computer.project)


# ------------------------------------------------------------------ quota


def test_quota(computer: Computer) -> None:
    account = computer.account(TOOL)
    computer.sign_in(account, "")
    reading = read_quota(computer, account)
    assert [(w.kind, w.remaining) for w in reading.windows] == [
        ("five_hour", 78),
        ("week", 60),
        ("month", 10),
    ]
    assert reading.windows[2].resets_at == datetime(2030, 2, 2, tzinfo=UTC)
    assert reading.error is None and "key-of-this-run" not in reading.model_dump_json()
    assert not alive(computer.tools.wait_for_call("kimi", mode="web")["pid"]), "the server is ended"


def test_nothing_is_started_for_the_quota_until_a_person_asks(computer: Computer) -> None:
    account = computer.account(TOOL)
    computer.sign_in(account, "")
    calls = len(computer.tools.calls)
    reading = read_quota(computer, account, asked=False)
    assert reading.windows == [] and reading.error is not None
    assert reading.error.code == "quota_when_asked" and len(computer.tools.calls) == calls


def test_it_is_asked_once_in_five_minutes_however_often_somebody_presses(computer: Computer) -> None:
    account, other = computer.account(TOOL), computer.account(TOOL)
    for one in (account, other):
        computer.sign_in(one, "")

    def press(minutes: float, who: AccountSpec = account) -> str | None:
        call = replace(computer.call(who), asked=True)
        reading = quota_of.read(call, NOW + timedelta(minutes=minutes))
        assert (reading.error is None) == bool(reading.windows)
        return reading.error.text if reading.error is not None else None

    quota_of = quota.KimiQuota()
    assert press(0) is None
    calls = len(computer.tools.calls)
    assert press(0.5) == press(4.9) == "Kimi Code 的额度最多 5 分钟读一次，过一会儿再点「刷新」"
    assert len(computer.tools.calls) == calls, "nothing was started for it"
    assert press(1, other) is None, "every account for itself"
    assert press(5) is None


@pytest.mark.parametrize(
    ("how", "code"),
    [
        ({"limits": {"usages": {}}}, "quota_not_reported"),
        ({"no_usage": True}, "quota_not_reported"),
        ({"old": True}, "tool_too_old"),
        ({"origin": "http://192.0.2.1:80"}, "tool_timeout"),
        ({"silent": True}, "tool_timeout"),
    ],
)
def test_not_knowing_is_never_zero(computer: Computer, how: dict[str, Any], code: str) -> None:
    account = computer.account(TOOL)
    computer.sign_in(account, "")
    computer.tools.set(**how)
    reading = read_quota(computer, account, timeout=1.5)
    assert reading.windows == [] and reading.error is not None and reading.error.code == code


def test_quota_of_somebody_who_is_signed_out(computer: Computer) -> None:
    reading = read_quota(computer, computer.account(TOOL))
    assert reading.windows == [] and reading.error is not None and reading.error.code == "sign_in_needed"


def test_what_the_figures_mean() -> None:
    def left(**usages: Any) -> list[tuple[str, int | None]]:
        answer = {"data": {"kind": "ok", "quota": {"usages": usages}}}
        return [(w.kind, w.remaining) for w in quota.parse(answer, NOW).windows]

    assert left(limit5h={"usedRatio": 0.999}) == [("five_hour", 1)], "a little is not nothing"
    assert left(limit5h={"usedRatio": 1}, limit7d={"usedRatio": 1.2}) == [("five_hour", 0), ("week", 0)]
    assert left(limit5h={"usedRatio": None}, limit7d={"usedRatio": True}) == [
        ("five_hour", None),
        ("week", None),
    ]
    assert left(monthTotal={"usedRatio": 0.9}, monthCode={}) == [("month", 10)]
    assert left(monthTotal={}) == [("month", None)] and left(monthTotal=7) == []
    extra = {"data": {"kind": "ok", "quota": {"extraUsage": {"balanceCents": 1250, "currency": "CNY"}}}}
    assert [w.amount for w in quota.parse(extra, NOW).windows] == ["12.50 CNY"]
    for odd in ({}, {"data": None}, {"data": {"quota": []}}, {"code": 1}):
        reading = quota.parse(odd, NOW)
        assert reading.windows == [] and reading.error is not None


# ------------------------------------------------------------------ skills and MCP


def test_an_old_kind_of_mcp_server_says_so() -> None:
    assert TOOLKIT.mcp is not None
    entry = {"url": "https://x.example/sse", "transport": "sse", "deferred": True}
    server = TOOLKIT.mcp.entry.read(entry)
    assert server is not None and server.transport == "sse" and server.extra == {"deferred": True}
    assert TOOLKIT.mcp.entry.write(server, entry) == entry
    now = Server(transport="http", url="https://x.example/mcp")
    assert json.dumps(TOOLKIT.mcp.entry.write(now)) == '{"url": "https://x.example/mcp"}'
