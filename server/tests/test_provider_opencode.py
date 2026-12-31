"""OpenCode against a stand-in: every account has its own database and its own server, people sign in inside
the window, and its settings file keeps the form it has."""

import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.base import Homes, Machine, OpenMode
from thingprism.integrations.providers.opencode import PROVIDER
from thingprism.integrations.providers.opencode.toolkit import TOOLKIT

from .computer import Computer, wait_until
from .hub import Hub

TOOL = "opencode"


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    made.tools.install("opencode")
    yield made
    made.close()


# ------------------------------------------------------------------ accounts


def test_every_account_has_its_own_sign_ins(computer: Computer) -> None:
    first, second = computer.account(TOOL), computer.account(TOOL)
    computer.tools.set(connect=True)
    spec = computer.spec(first)
    computer.supervisor.start(spec)
    own = computer.homes(first).account
    assert own is not None
    wait_until(lambda: (own / "opencode" / "opencode.db").exists())
    computer.supervisor.start(computer.spec(second))
    computer.supervisor.stop(spec.instance_id)
    computer.supervisor.start(computer.spec(first))
    calls = computer.tools.started
    assert [c["argv"] for c in calls] == [["--standalone"]] * 3
    assert [c["signed_in"] for c in calls] == [False, False, True]
    assert calls[0]["database"] == calls[2]["database"] != calls[1]["database"]
    assert calls[0]["cwd"] == str(computer.project)
    assert not (computer.home / ".local" / "share" / "opencode").exists(), "the user's own is not touched"


def test_the_users_own_one_starts_as_always(computer: Computer) -> None:
    computer.supervisor.start(computer.spec(computer.account(TOOL, existing=True)))
    (call,) = computer.tools.started
    assert call["argv"] == [] and "XDG_DATA_HOME" not in call["env"]
    assert call["database"] == str(computer.home / ".local" / "share" / "opencode" / "opencode.db")


def test_nothing_of_the_shell_leads_to_another_sign_in(computer: Computer) -> None:
    computer.environ |= {
        "OPENCODE_DB": "/canary.db",
        "OPENCODE_API_KEY": "canary",
        "XDG_DATA_HOME": "/canary",
    }
    account = computer.account(TOOL)
    call = computer.call(account)
    assert call.env["XDG_DATA_HOME"] == str(computer.homes(account).account)
    assert not any("canary" in value for value in call.env.values())
    isolation = PROVIDER.isolation
    assert isolation is not None
    machine = Machine(system="linux", home=computer.home, environ=computer.environ)
    original = isolation.original(machine)
    assert original == Path("/canary/opencode")
    kept = isolation.environment(Homes(account=None, original=original), machine)
    assert kept == {"XDG_DATA_HOME": "/canary", "OPENCODE_DB": "/canary.db"}


def test_an_account_is_there_before_anybody_has_signed_in(hub: Hub) -> None:
    """Only the user sees who is signed in there, so the account says that it does not know."""
    here = hub.computer()
    body = {"provider": TOOL, "method": "app", "device_id": str(here.id), "name": "My models"}
    done = hub.call("POST", "/sign-ins", status=201, json=body)
    assert done["state"] == "done"
    row = hub.row(uuid.UUID(done["account_id"]))
    assert (row.name, row.status, row.email) == ("My models", "unknown", None)


def test_it_promises_no_more_than_it_can() -> None:
    shown = PROVIDER.describe()
    assert set(shown.supports) == {"proxy", "switch", "skills", "mcp", "rules", "usage"}
    assert (
        shown.open_modes == ["cli"] and shown.unproven[OpenMode.DESKTOP].code == "opencode_desktop_unproven"
    )


# ------------------------------------------------------------------ the settings file


def servers(text: str) -> Any:
    assert TOOLKIT.mcp is not None
    return TOOLKIT.mcp.format.servers(TOOLKIT.mcp.format.load(text))


def change(text: str, name: str, entry: dict[str, Any] | None) -> dict[str, Any]:
    """Through the text, and checked against what was meant, as the toolkit does it."""
    assert TOOLKIT.mcp is not None
    form = TOOLKIT.mcp.format
    new = form.drop(text, name) if entry is None else form.put(text, name, entry)
    whole = form.load(text) if text.strip() else {}
    assert form.load(new) == form.expected(whole, name, entry)
    return json.loads(new)


LOCAL = {"type": "local", "command": ["npx", "a"]}
OFF = {**LOCAL, "disabled": True}


def test_a_new_file_gets_the_present_form() -> None:
    assert change("", "one", OFF) == {"mcp": {"servers": {"one": OFF}}}
    assert change('{"model": "m"}', "one", LOCAL) == {"model": "m", "mcp": {"servers": {"one": LOCAL}}}


def test_a_file_in_the_present_form() -> None:
    text = json.dumps({"mcp": {"timeout": 5, "servers": {"one": OFF, "two": LOCAL}}})
    assert servers(text) == {"one": OFF, "two": LOCAL}
    assert change(text, "one", LOCAL)["mcp"] == {"timeout": 5, "servers": {"one": LOCAL, "two": LOCAL}}
    assert change(text, "two", None)["mcp"] == {"timeout": 5, "servers": {"one": OFF}}
    assert change(text, "three", LOCAL)["mcp"]["servers"].keys() == {"one", "two", "three"}


def test_a_file_of_a_former_version_stays_one() -> None:
    """That version would not start with a server called "servers" in its file."""
    text = json.dumps({"mcp": {"one": {**LOCAL, "enabled": False}, "two": {**LOCAL, "enabled": True}}})
    assert servers(text) == {"one": OFF, "two": LOCAL}
    assert change(text, "one", LOCAL)["mcp"]["one"] == LOCAL
    assert change(text, "two", OFF)["mcp"]["two"] == {**LOCAL, "enabled": False}
    assert change(text, "three", OFF)["mcp"]["three"] == {**LOCAL, "enabled": False}
    assert change(text, "one", None)["mcp"].keys() == {"two"}
    assert change(text, "nobody", None) == json.loads(text)


def test_a_file_with_both_keeps_each_where_it_is() -> None:
    text = json.dumps({"mcp": {"old": {**LOCAL, "enabled": False}, "servers": {"new": LOCAL}}})
    assert servers(text) == {"old": OFF, "new": LOCAL}
    assert change(text, "old", LOCAL)["mcp"] == {"old": LOCAL, "servers": {"new": LOCAL}}
    assert change(text, "third", LOCAL)["mcp"]["servers"].keys() == {"new", "third"}


def test_what_is_no_server_is_left_alone() -> None:
    for odd in ({"mcp": []}, {"mcp": {"servers": []}}, {"mcp": {"timeout": 5, "x": {"enabled": False}}}, {}):
        assert servers(json.dumps(odd)) == {}
    assert servers(json.dumps({"mcp": {"servers": {**LOCAL}}})) == {"servers": LOCAL}
