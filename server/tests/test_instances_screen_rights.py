"""Attempts to look into a window without the right to, and to break the way to it. Written by somebody who
did not write the terminal."""

# ruff: noqa: F401, F811

import contextlib
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Instance
from thingprism.modules.workspace.models import Membership, Workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.runner.screens import known

from .computer import wait_until
from .conftest import add_member, login_as, login_owner, runs_the_server
from .test_instances import World, running, world
from .test_instances_screen import Another, Page, Served, another, served


def closes(page: Page, seconds: float) -> float | None:
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if page.closed:
            return round(time.monotonic() - began, 1)
        time.sleep(0.05)
    return None


def person(world: World, email: str) -> str:
    with world.app.state.session_factory() as session:
        return str(session.scalar(select(User.id).where(User.email == email)))


def team_window(world: World, study: Another) -> dict[str, Any]:
    """On a computer the team works with, and not opened by whoever owns it: others may look into it."""
    account = study.account(world.app, world.workspace_id, "a@example.com")
    made = world.create("claude", account, device_id=str(study.id), working_dir=str(study.computer.project))
    world.until(made["id"], running)
    with world.app.state.session_factory.begin() as session:
        session.get_one(Instance, uuid.UUID(made["id"])).created_by = None
    return made


def opened(world: World, served: Served, **more: Any) -> tuple[dict[str, Any], str]:
    account = world.account("claude", "a@example.com")
    made = world.create("claude", account, terminal="thingprism", **more)
    world.until(made["id"], running)
    return made, account


def as_ann(world: World, served: Served, window: str) -> Page:
    login_as(world.client, "ann@example.com")
    page = served.open(world.workspace_id, window)
    wait_until(lambda: "fake claude" in page.text or page.refused, 20)
    login_owner(world.client)
    assert page.refused is None, page.refused
    return page


@pytest.mark.parametrize("how", ["viewer", "removed"])
def test_who_loses_the_right_sees_and_types_no_more(
    world: World, served: Served, another: Any, how: str
) -> None:
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    made = team_window(world, another())
    page = as_ann(world, served, made["id"])
    base = f"/api/workspaces/{world.workspace_id}/members/{person(world, 'ann@example.com')}"
    done = world.client.patch(base, json={"role": "viewer"}) if how == "viewer" else world.client.delete(base)
    assert done.status_code == 200, done.text
    typed = page.post("input", text="rm -rf canary")
    after = closes(page, 25)
    again = Page(page.client, page.url)
    wait_until(lambda: again.refused is not None or again.text, 10)
    owner = served.open(world.workspace_id, made["id"])
    wait_until(lambda: "fake claude" in owner.text, 20)
    assert after is not None and after < 3 and typed.status_code in (403, 404)
    assert again.refused is not None and "canary" not in owner.text


def test_the_permission_of_the_computer_is_switched_off(world: World, served: Served, another: Any) -> None:
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    study = another()
    with world.app.state.session_factory.begin() as session:
        row = session.get_one(Device, study.id)
        row.owner_id = session.scalars(select(User.id).where(User.email != "ann@example.com")).one()
        row.access = "workspace"
    made = team_window(world, study)
    page = as_ann(world, served, made["id"])
    path = f"/api/workspaces/{world.workspace_id}/devices/{study.id}"
    answer = world.client.patch(path, json={"allow": {"view": True, "run": False, "manage": False}})
    assert answer.status_code == 200, answer.text
    typed = page.post("input", text="canary")
    after = closes(page, 15)
    assert typed.status_code in (403, 404, 409) and after is not None and after < 3


def test_another_workspace(world: World, served: Served) -> None:
    made, _ = opened(world, served)
    with world.app.state.session_factory.begin() as session:
        other = Workspace(name="Other")
        session.add(other)
        session.flush()
        me = session.scalars(select(User.id)).first()
        session.add(Membership(workspace_id=other.id, user_id=me, role=Role.OWNER))
        other_id = str(other.id)
    page = served.open(other_id, made["id"])
    wait_until(lambda: page.refused is not None, 10)
    typed, size = page.post("input", text="x"), page.post("size", cols=80, rows=24)
    assert typed.status_code == size.status_code == 404


class Between:
    """Somebody on the way between a computer and the server, who may say everything twice."""

    def __init__(self, port: int) -> None:
        self.heard = b""
        self.twice = False
        self.repeated = 0
        self._to = port
        self._door = socket.create_server(("127.0.0.1", 0))
        self.port = self._door.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                near, _ = self._door.accept()
            except OSError:
                return
            far = socket.create_connection(("127.0.0.1", self._to))
            for a, b, down in ((near, far, False), (far, near, True)):
                threading.Thread(target=self._pass, args=(a, b, down), daemon=True).start()

    def _pass(self, a: socket.socket, b: socket.socket, down: bool) -> None:
        web = False
        try:
            while data := a.recv(65536):
                self.heard += data
                b.sendall(data)
                if down and b"101 Switching" in data:
                    web = True
                elif down and web and self.twice:
                    self.repeated += 1
                    b.sendall(data)
        except OSError:
            pass
        finally:
            for one in (a, b):
                with contextlib.suppress(OSError):
                    one.shutdown(socket.SHUT_RDWR)


def test_somebody_on_the_way(world: World, served: Served, tmp_path: Path) -> None:
    way = Between(served.port)
    folder = tmp_path / "study"
    folder.mkdir()
    study = Another(world.app, world.workspace_id, f"http://127.0.0.1:{way.port}", folder, None, sealed=True)
    try:
        account = study.account(world.app, world.workspace_id, "a@example.com")
        made = world.create(
            "claude", account, device_id=str(study.id), working_dir=str(study.computer.project)
        )
        world.until(made["id"], running)
        page = served.open(world.workspace_id, made["id"])
        wait_until(lambda: "fake claude" in page.text, 20)
        assert page.post("input", text="canary-one ").status_code == 204
        wait_until(lambda: "canary-one" in page.text, 10)
        way.twice = True
        page.post("input", text="canary-two ")
        assert closes(page, 10) is not None
        way.twice = False
        again = served.open(world.workspace_id, made["id"])
        wait_until(lambda: "canary-one" in again.text, 20)
        time.sleep(1)
        assert way.repeated and again.text.count("canary-two") <= 1
        assert (
            b"canary" not in way.heard and b"fake claude" not in way.heard and b"token-study" not in way.heard
        )
    finally:
        study.close()
