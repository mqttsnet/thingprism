"""Installing and upgrading an official tool on a computer: begun by a request, followed on the page."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.known_tools import LONGEST
from thingprism.modules.devices.models import Device, DeviceCommand, DevicePackage
from thingprism.modules.identity.models import User
from thingprism.runner.protocol import Command, CommandResult, Hello

from .conftest import OWNER, add_member, login_as
from .hub import TOOL, Computer, Hub
from .together import at_once, meeting, no_deadlock, person

__all__ = ["no_deadlock"]
pytestmark = pytest.mark.usefixtures("no_deadlock")

FOUND = {"provider": TOOL, "mode": "cli", "version": "1.2.3", "path": "/opt/bin/tool"}


@pytest.fixture
def laptop(hub: Hub) -> Computer:
    with hub.session() as session:
        owner = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
    return hub.computer("Laptop", embedded=False, owner_id=owner)


def begin(hub: Hub, computer: Computer, action: str = "install", *, status: int = 202) -> dict[str, Any]:
    return hub.call("POST", f"/devices/{computer.id}/tools/{TOOL}/{action}", status=status)


def shown(hub: Hub, client: TestClient | None = None) -> list[dict[str, Any]]:
    [device] = hub.call("GET", "/devices", client=client)
    return device["packages"]


def installs(computer: Computer) -> list[Command]:
    return [c for c in computer.commands() if str(c.kind).startswith("tool_")]


def worked(computer: Computer, command: Command, output: str = "") -> None:
    """As ``runner/host.py`` says it."""
    result = {"ok": True, "output": output, "tools": [FOUND], "tool": FOUND}
    with computer.hub.session() as session:
        devices.answer(session, computer.id, CommandResult(id=command.id, result=result))


def recorded(hub: Hub) -> list[tuple[str, str, Any]]:
    with hub.session() as session:
        rows = session.scalars(select(AuditEvent).where(AuditEvent.action.like("device.tool_%")))
        return [(row.action, row.actor_name, row.details["version"]) for row in rows]


@pytest.mark.parametrize(
    ("action", "written"), [("install", "device.tool_installed"), ("upgrade", "device.tool_upgraded")]
)
def test_it_is_begun_and_the_page_says_how_it_goes(
    hub: Hub, laptop: Computer, action: str, written: str
) -> None:
    begun = begin(hub, laptop, action)
    assert (begun["provider"], begun["action"], begun["state"]) == (TOOL, action, "running")
    assert [p["state"] for p in shown(hub)] == ["running"]
    [command] = installs(laptop)
    assert (str(command.kind), command.payload["provider"]) == (f"tool_{action}", TOOL)

    worked(laptop, command, "added 1 package")

    [device] = hub.call("GET", "/devices")
    [ended] = device["packages"]
    assert (ended["state"], ended["version"], ended["reason"]) == ("done", "1.2.3", None)
    assert ended["ended_at"] and ended["output"] == "added 1 package"
    assert [t["version"] for t in device["tools"]] == ["1.2.3"]
    assert recorded(hub) == [(written, "Owner", "1.2.3")]


def test_a_second_click_starts_nothing(hub: Hub, laptop: Computer) -> None:
    first = begin(hub, laptop)
    assert begin(hub, laptop)["started_at"] == first["started_at"]
    assert begin(hub, laptop, "upgrade")["action"] == "install"
    [command] = installs(laptop)
    worked(laptop, command)
    assert begin(hub, laptop, "upgrade")["state"] == "running", "when it is over it can be done again"
    assert len(installs(laptop)) == 1


@pytest.mark.parametrize("before", ["never", "once"])
def test_two_clicks_at_the_same_moment(hub: Hub, laptop: Computer, before: str) -> None:
    if before == "once":
        begin(hub, laptop)
        worked(laptop, installs(laptop)[0])
    path = f"/api/workspaces/{hub.workspace_id}/devices/{laptop.id}/tools/{TOOL}/install"
    with meeting(hub.app, at="device_packages"):
        answers = at_once(*[lambda c=c: c.post(path) for c in (person(hub.app), person(hub.app))])
    assert [a.json().get("state") for a in answers] == ["running", "running"], [a.text for a in answers]
    assert len(installs(laptop)) == 1


def test_it_did_not_work(hub: Hub, laptop: Computer) -> None:
    begin(hub, laptop)
    why = {"code": "tool_install_failed", "text": "x", "params": {"tool": "Codex", "exit_code": 243}}
    laptop.answer(installs(laptop)[0], ok=False, output="npm error code EACCES", error_reason=why)
    [ended] = shown(hub)
    assert (ended["state"], ended["reason"]["code"]) == ("failed", "tool_install_failed")
    assert ended["output"] == "npm error code EACCES" and recorded(hub) == []
    assert begin(hub, laptop)["reason"] is None and shown(hub)[0]["output"] == ""


def test_the_computer_does_not_make_sense(hub: Hub, laptop: Computer) -> None:
    begin(hub, laptop)
    laptop.answer(installs(laptop)[0], ok=False, error_reason={"code": 5})
    assert shown(hub)[0]["reason"]["code"] == "computer_error"


@pytest.mark.parametrize("how", ["restarted", "silent"])
def test_a_computer_that_goes_away_ends_it(hub: Hub, laptop: Computer, how: str) -> None:
    laptop.set(session_id=uuid.uuid4())
    begin(hub, laptop)
    [command] = installs(laptop)
    with hub.session() as session:
        if how == "restarted":
            hello = Hello(version="1", name="x", os="Linux", session_id=uuid.uuid4())
            devices.greet(session, laptop.id, hello)
        else:
            devices.sweep(session, utcnow() + LONGEST + timedelta(seconds=30))
    [ended] = shown(hub)
    assert (ended["state"], ended["reason"]["code"]) == ("failed", f"device_{how}")
    worked(laptop, command)  # late: it was given up on
    assert shown(hub)[0]["state"] == "failed"


def test_it_is_told_for_a_day(hub: Hub, laptop: Computer) -> None:
    begin(hub, laptop)
    worked(laptop, installs(laptop)[0])
    with hub.session() as session:
        session.scalars(select(DevicePackage)).one().ended_at = utcnow() - timedelta(hours=25)
    assert shown(hub) == []


def test_only_whose_computer_it_is(hub: Hub, laptop: Computer) -> None:
    """Others may work on it, and neither install anything there nor read what an installer wrote."""
    laptop.set(access="workspace")
    begin(hub, laptop)
    add_member(hub.app, hub.workspace_id, "ann@example.com", "admin")
    ann = TestClient(hub.app)
    login_as(ann, "ann@example.com")
    assert shown(hub, ann) == []
    refused = hub.refused("POST", f"/devices/{laptop.id}/tools/{TOOL}/install", client=ann)
    assert refused["code"] == "device_owner_only"


def test_a_computer_that_is_off_is_asked_nothing(hub: Hub, laptop: Computer) -> None:
    laptop.set(last_seen_at=utcnow() - timedelta(hours=1))
    assert hub.refused("POST", f"/devices/{laptop.id}/tools/{TOOL}/install")["code"] == "device_offline"
    assert shown(hub) == [] and installs(laptop) == []


def test_a_computer_goes_with_what_is_known_of_it(hub: Hub, laptop: Computer) -> None:
    begin(hub, laptop)
    hub.call("DELETE", f"/devices/{laptop.id}", status=204)
    with hub.session() as session:
        for model in (Device, DeviceCommand, DevicePackage):
            assert session.scalars(select(model)).all() == []


@pytest.mark.parametrize("at", ["device_commands", "device_packages", "devices"])
def test_it_is_given_up_while_the_computer_is_disconnected(hub: Hub, laptop: Computer, at: str) -> None:
    begin(hub, laptop)
    installs(laptop)

    def gives_up() -> None:
        with hub.session() as session:
            devices.sweep(session, utcnow() + LONGEST + timedelta(seconds=30))

    gone = f"/api/workspaces/{hub.workspace_id}/devices/{laptop.id}"
    owner = person(hub.app)
    with meeting(hub.app, at=at, seconds=0.7):
        answers = at_once(gives_up, lambda: owner.delete(gone))
    assert answers[0] is None and answers[1].status_code == 204, answers
