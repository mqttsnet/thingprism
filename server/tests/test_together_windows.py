"""A window is opened at the moment its account, its computer or its owner goes. See ``together.py``.

The computer does what it is told in that order. Told to delete a sign-in and then to open a window with it,
it opens one in which nobody is signed in. And whoever needs several rows takes them in one order, or
PostgreSQL ends one of the two (``core/db.py``)."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.modules.accounts import service as accounts
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Instance, InstanceRun

from .conftest import add_member
from .hub import TOOL, Computer, Hub
from .together import at_once, meeting, no_deadlock, person, statuses

__all__ = ["no_deadlock"]
pytestmark = pytest.mark.usefixtures("no_deadlock")

ANN = "ann@example.com"
WHERE = ["devices", "accounts", "instances", "instance_runs", "device_commands"]
"""Before the first change of each of them both wait for the other."""
Ask = tuple[str, str, Any]


def ask(client: TestClient, hub: Hub, what: Ask) -> Callable[[], Any]:
    method, path, body = what
    return lambda: client.request(method, f"/api/workspaces/{hub.workspace_id}{path}", json=body)


def window(hub: Hub, computer: Computer, account: uuid.UUID, *, client: TestClient | None = None) -> str:
    return hub.call("POST", "/instances", status=201, client=client, json=settings(computer, account))["id"]


def settings(computer: Computer, account: uuid.UUID, *, start: bool = False) -> dict[str, Any]:
    return {
        "name": "w", "provider": TOOL, "device_id": str(computer.id), "account_id": str(account),
        "open_mode": "cli", "working_dir": "/projects", "start": start,
    }  # fmt: skip


def opened(hub: Hub, id: str, account: uuid.UUID, state: str = "running", **more: Any) -> uuid.UUID:
    """As if its computer had opened it. Returns the number of the start."""
    with hub.session() as session:
        row = session.get_one(Instance, uuid.UUID(id))
        run = InstanceRun(workspace_id=hub.ws, instance_id=row.id, account_id=account)
        session.add(run)
        session.flush()
        row.state, row.active_account_id, row.run_id = state, account, run.id
        for name, value in more.items():
            setattr(row, name, value)
        return run.id


def told(computer: Computer) -> list[str]:
    """What it was told about the window and about the sign-in, in that order."""
    ours = ("launch", "switch", "sign_in", "forget_account")
    return [str(c.kind) for c in computer.commands() if str(c.kind) in ours]


def test_one_window_is_started_once(hub: Hub) -> None:
    computer = hub.computer()
    start = ("POST", f"/instances/{window(hub, computer, hub.account('Mine', computer=computer))}/start", {})
    with meeting(hub.app, at="instances"):
        answers = at_once(*[ask(person(hub.app), hub, start) for _ in range(2)])
    assert statuses(answers) == [200, 409]
    assert told(computer) == ["launch"]


@pytest.mark.parametrize("at", WHERE)
@pytest.mark.parametrize("how", ["start", "new", "switch"])
def test_no_window_opens_with_an_account_that_is_gone(hub: Hub, how: str, at: str) -> None:
    computer = hub.computer()
    account = hub.account("Mine", computer=computer)
    if how == "new":
        opens: Ask = ("POST", "/instances", settings(computer, account, start=True))
    elif how == "start":
        opens = ("POST", f"/instances/{window(hub, computer, account)}/start", {})
    else:
        before = hub.account("Before", computer=computer)
        id = window(hub, computer, before)
        opened(hub, id, before)
        opens = ("POST", f"/instances/{id}/switch", {"account_id": str(account), "keep_conversation": True})
    goes: Ask = ("DELETE", f"/accounts/{account}", None)
    with meeting(hub.app, at=at, seconds=0.7):
        answers = at_once(*[ask(person(hub.app), hub, what) for what in (opens, goes)])
    assert answers[1].status_code == 204, answers[1].text
    assert answers[0].status_code in (200, 201, 404, 409), answers[0].text
    start = "switch" if how == "switch" else "launch"
    done = answers[0].status_code < 300
    assert told(computer) == ([start, "forget_account"] if done else ["forget_account"])


@pytest.mark.parametrize("at", WHERE)
def test_the_account_a_window_leaves_is_removed_meanwhile(hub: Hub, at: str) -> None:
    computer = hub.computer()
    old, new = (hub.account(name, computer=computer) for name in ("Old", "New"))
    id = window(hub, computer, old)
    opened(hub, id, old)
    switch: Ask = ("POST", f"/instances/{id}/switch", {"account_id": str(new), "keep_conversation": True})
    with meeting(hub.app, at=at, seconds=0.7):
        answers = at_once(
            *[ask(person(hub.app), hub, what) for what in (switch, ("DELETE", f"/accounts/{old}", None))]
        )
    assert all(answer.status_code < 500 for answer in answers), [a.text for a in answers]


@pytest.mark.parametrize("at", WHERE)
@pytest.mark.parametrize("state", ["launching", "switching"])
def test_the_answer_of_the_computer_meets_the_removal(hub: Hub, state: str, at: str) -> None:
    """The program found nobody signed in, which is written down at the account, too."""
    computer = hub.computer()
    account, other = (hub.account(name, computer=computer) for name in ("Mine", "Other"))
    id = window(hub, computer, account)
    start: Ask = ("POST", f"/instances/{id}/start", {})
    if state == "switching":
        opened(hub, id, account)
        start = ("POST", f"/instances/{id}/switch", {"account_id": str(other), "keep_conversation": True})
    hub.call(start[0], start[1], json=start[2])
    command = computer.command("switch" if state == "switching" else "launch")
    why = {"code": "sign_in_missing", "text": "x", "params": {}}

    def says() -> None:
        computer.answer(command, ok=False, reason=why)

    for gone in (account, other):
        with meeting(hub.app, at=at, seconds=0.7):
            answers = at_once(says, ask(person(hub.app), hub, ("DELETE", f"/accounts/{gone}", None)))
        assert answers[0] is None and answers[1].status_code == 204, answers


@pytest.mark.parametrize("at", [*WHERE, "sign_ins"])
def test_nobody_signs_in_to_an_account_that_is_gone(hub: Hub, at: str) -> None:
    """The sign-in would stay on the disk of the computer, and nobody would know of it."""
    computer = hub.computer()
    account = hub.account("Mine", computer=computer)
    body = {"provider": TOOL, "method": "link", "device_id": str(computer.id), "account_id": str(account)}
    with meeting(hub.app, at=at, seconds=0.7):
        answers = at_once(
            ask(person(hub.app), hub, ("POST", "/sign-ins", body)),
            ask(person(hub.app), hub, ("DELETE", f"/accounts/{account}", None)),
        )
    assert answers[1].status_code == 204 and answers[0].status_code in (201, 404, 409), answers
    begun = answers[0].status_code == 201
    assert told(computer) == (["sign_in", "forget_account"] if begun else ["forget_account"])


def test_an_account_that_was_just_removed_does_not_come_back_as_a_new_one(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Somebody signs in again, and it is removed after it was found and before its logins are read."""
    computer = hub.computer()
    account = hub.account("Mine", computer=computer)
    remove, vendor_of, answers = person(hub.app), accounts.vendor_of, []

    def first_it_goes(provider: str) -> str:
        if not answers:
            answers.append(None)
            answers[0] = at_once(ask(remove, hub, ("DELETE", f"/accounts/{account}", None)))[0]
        return vendor_of(provider)

    monkeypatch.setattr(accounts, "vendor_of", first_it_goes)
    body = {"provider": TOOL, "method": "link", "device_id": str(computer.id), "account_id": str(account)}
    answer = hub.refused("POST", "/sign-ins", json=body)
    assert answers[0].status_code == 204
    assert (answer["status"], answer["code"]) == (404, "account_not_found"), answer
    assert told(computer) == ["forget_account"] and hub.call("GET", "/accounts") == []


@pytest.mark.parametrize("at", WHERE)
def test_a_window_gets_an_account_that_goes(hub: Hub, at: str) -> None:
    computer = hub.computer()
    account, other = (hub.account(name, computer=computer) for name in ("Mine", "Other"))
    path = f"/instances/{window(hub, computer, account)}"
    with meeting(hub.app, at=at, seconds=0.7):
        answers = at_once(
            ask(person(hub.app), hub, ("PATCH", path, {"account_id": str(other)})),
            ask(person(hub.app), hub, ("DELETE", f"/accounts/{other}", None)),
        )
    assert answers[1].status_code == 204 and answers[0].status_code in (200, 404, 409), answers


@pytest.mark.parametrize("at", [*WHERE, "memberships"])
@pytest.mark.parametrize("how", ["member removed", "computer lost"])
def test_who_leaves_opens_nothing_more(hub: Hub, how: str, at: str) -> None:
    """With an account of theirs, on a computer that several people use."""
    add_member(hub.app, hub.workspace_id, ANN, "member")
    with hub.session() as session:
        ann = session.scalars(select(User.id).where(User.email == ANN)).one()
    owner = None if how == "member removed" else ann
    computer = hub.computer("Desk", embedded=False, owner_id=owner)
    account = hub.account("Hers", computer=computer, owner_id=ann)
    hers = person(hub.app, ANN)
    start: Ask = ("POST", f"/instances/{window(hub, computer, account, client=hers)}/start", {})
    if how == "member removed":
        goes = ask(person(hub.app), hub, ("DELETE", f"/members/{ann}", None))
    else:
        goes = ask(person(hub.app, ANN), hub, ("DELETE", f"/devices/{computer.id}?sign_out=true", None))
    with meeting(hub.app, at=at, seconds=0.7):
        answers = at_once(ask(hers, hub, start), goes)
    assert answers[1].status_code < 300, answers[1].text
    assert answers[0].status_code in (200, 403, 404, 409), answers[0].text
    left = ["launch", "forget_account"] if how == "member removed" and answers[0].status_code == 200 else None
    assert told(computer) == (left or ["forget_account"])
