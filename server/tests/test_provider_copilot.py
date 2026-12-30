"""GitHub Copilot in the terminal: the one sign-in of a computer, never behind a proxy it may not keep to,
and earlier sessions from the files its SDK documents."""

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.base import ToolFailed
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit.servers import Server
from thingprism.runner.protocol import AccountSpec, ProxySpec

from .computer import Computer

PROVIDER = registry.get("copilot")


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    made.tools.install("copilot")
    yield made
    made.close()


def account(computer: Computer) -> AccountSpec:
    return computer.account("copilot", existing=True)


def test_it_starts_with_the_sign_in_of_the_computer_and_no_other(computer: Computer) -> None:
    other = {
        "COPILOT_GITHUB_TOKEN": "x",
        "GH_TOKEN": "x",
        "GITHUB_TOKEN": "x",
        "COPILOT_PROVIDER_BASE_URL": "https://elsewhere.test",
        "COPILOT_PROVIDER_API_KEY": "x",
        "COPILOT_ALLOW_ALL": "true",
    }
    computer.environ |= {**other, "GH_HOST": "company.ghe.com"}
    computer.supervisor.start(computer.spec(account(computer), resume="s-1"))
    call = computer.tools.wait_for_call("copilot", mode="interactive")
    assert call["argv"] == ["--resume=s-1"]
    assert not other.keys() & set(call["names"])
    assert "GH_HOST" in call["names"], "where its account is, stays"
    assert not (computer.home / ".copilot").exists(), "nothing is made or changed in its own directory"
    assert computer.profiles.all("account") == {}, "and no account has a directory of its own"


def test_an_account_with_a_proxy_is_not_started(computer: Computer) -> None:
    spec = computer.spec(account(computer), proxy=ProxySpec(kind="http", host="127.0.0.1", port=9))
    with pytest.raises(ToolFailed) as refused:
        computer.supervisor.start(spec)
    assert refused.value.reason.code == "tool_ignores_proxy" and computer.tools.calls == []


def test_what_is_not_documented_is_not_offered(computer: Computer) -> None:
    assert PROVIDER is not None and PROVIDER.isolation is not None
    shown = PROVIDER.describe()
    assert shown.login_methods == ["existing"] and shown.vendor_id == "github"
    assert not {"proxy", "move", "waiting", "finished"} & set(shown.supports)
    assert {"quota", "usage"} <= set(shown.supports)
    assert (
        not PROVIDER.tells_identity and PROVIDER.isolation.identity(computer.call(account(computer))) is None
    )


def session(computer: Computer, name: str, *events: tuple[str, Any], at: int, home: str = ".copilot") -> None:
    folder = computer.home / home / "session-state" / name
    folder.mkdir(parents=True)
    lines = [json.dumps({"id": "e", "timestamp": "x", "type": kind, "data": data}) for kind, data in events]
    (folder / "events.jsonl").write_text("\n".join([*lines, '{"half']))
    os.utime(folder / "events.jsonl", (at, at))


def test_earlier_sessions(computer: Computer) -> None:
    context, asked = "session.context_changed", "user.message"
    session(computer, "old", (context, {"cwd": "/work/a"}), (asked, {"content": "修复\n 登录"}), at=1_000)
    session(
        computer, "new", (context, {"cwd": "/work/a"}), (context, {"cwd": "/work/b"}),
        (asked, {"content": "x" * 300}), (context, {"cwd": "/later"}), (asked, {"content": "never read"}),
        at=2_000,
    )  # fmt: skip
    session(computer, "without-folder", (asked, {"content": "hello"}), at=1_500)
    session(computer, "nothing-asked", (context, {"cwd": "/work"}), at=3_000)
    session(computer, "another-form", (asked, "text"), ("x", None), (asked, {"content": 5}), at=3_000)

    assert PROVIDER is not None and PROVIDER.conversations is not None
    found = PROVIDER.conversations.recent(computer.call(account(computer)), 10)
    assert [(c.id, c.title[:20], c.project) for c in found] == [
        ("new", "x" * 20, "/work/b"), ("without-folder", "hello", ""), ("old", "修复 登录", "/work/a"),
    ]  # fmt: skip
    assert len(found[0].title) == 120
    assert len(PROVIDER.conversations.recent(computer.call(account(computer)), 1)) == 1


def test_a_moved_home_is_followed(computer: Computer) -> None:
    computer.environ["COPILOT_HOME"] = str(computer.home / "elsewhere")
    session(computer, "s", ("user.message", {"content": "hi"}), at=1_000, home="elsewhere")
    assert PROVIDER is not None and PROVIDER.conversations is not None
    assert [c.id for c in PROVIDER.conversations.recent(computer.call(account(computer)), 5)] == ["s"]


def test_an_mcp_server_names_its_kind_and_its_tools() -> None:
    assert PROVIDER is not None and PROVIDER.toolkit is not None and PROVIDER.toolkit.mcp is not None
    entry = PROVIDER.toolkit.mcp.entry
    server = Server(transport="stdio", command="npx", args=("a",), env={}, cwd="", extra={})
    assert entry.write(server) == {"tools": ["*"], "type": "stdio", "command": "npx", "args": ["a"]}
    chosen = {"type": "local", "command": "npx", "args": [], "tools": ["read"], "timeout": 5}
    assert entry.write(server, chosen) == {
        "tools": ["read"], "type": "stdio", "command": "npx", "args": ["a"], "timeout": 5,
    }  # fmt: skip
