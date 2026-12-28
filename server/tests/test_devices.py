"""Computers: whose they are, what may be done on them, and a connection that breaks."""

import json
import threading
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.reasons import in_language, reason
from thingprism.core.schemas import Reason
from thingprism.core.security import token_digest
from thingprism.modules.devices import embedded, service
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.identity.models import User
from thingprism.modules.workspace.models import Membership
from thingprism.modules.workspace.schemas import Role
from thingprism.runner.protocol import PROTOCOL, Ask, CommandResult, Hello, Kind

from .conftest import add_member, login_as, login_owner


def add_device(
    app: FastAPI, workspace_id: str, owner: str | None, name: str = "我的 Mac", token: str = "", **more: Any
) -> str:
    """A computer somebody has paired, connected just now."""
    with app.state.session_factory.begin() as session:
        user = session.scalar(select(User.id).where(User.email == owner)) if owner else None
        row = Device(
            workspace_id=uuid.UUID(workspace_id), name=name, kind="runner", owner_id=user,
            token_digest=token_digest(token or f"token-{name}"), last_seen_at=utcnow(), os="macOS 27",
            tools=[{"provider": "codex", "mode": "cli", "path": "/Users/me/codex", "version": "1.0"}],
            sign_ins=[{"provider": "codex", "email": "me@example.com"}], **more,
        )  # fmt: skip
        session.add(row)
        session.flush()
        return str(row.id)


@pytest.fixture
def two(app: FastAPI, client: TestClient, workspace_id: str) -> Iterator[dict[str, str]]:
    """Two members, each with a computer of their own."""
    add_member(app, workspace_id, "ann@example.com", "member")
    add_member(app, workspace_id, "bob@example.com", "member")
    yield {
        "ann": add_device(app, workspace_id, "ann@example.com", "Ann 的 Mac"),
        "bob": add_device(app, workspace_id, "bob@example.com", "Bob 的 Mac", token="token-bob"),
    }


def devices(client: TestClient, workspace_id: str) -> dict[str, dict[str, Any]]:
    return {d["name"]: d for d in client.get(f"/api/workspaces/{workspace_id}/devices").json()}


def code(response) -> str:
    return response.json()["error"]["code"]


# ------------------------------------------------------------------ whose computer


def test_someone_elses_computer_is_a_name_and_nothing_more(
    client: TestClient, workspace_id: str, two: dict[str, str]
) -> None:
    login_as(client, "ann@example.com")
    shown = devices(client, workspace_id)
    assert shown["Ann 的 Mac"]["mine"] and shown["Ann 的 Mac"]["tools"][0]["path"] == "/Users/me/codex"
    other = shown["Bob 的 Mac"]
    assert not other["mine"] and other["online"]
    assert (other["os"], other["tools"], other["terminals"], other["accounts"]) == ("", [], [], 0)
    assert "/Users/me" not in json.dumps(other) and "me@example.com" not in json.dumps(other)


@pytest.mark.parametrize("who", ["ann@example.com", "owner"])
def test_nobody_else_may_use_or_open_it(
    client: TestClient, workspace_id: str, two: dict[str, str], who: str
) -> None:
    """Not another member, and not the workspace's owner either."""
    login_owner(client) if who == "owner" else login_as(client, who)
    base = f"/api/workspaces/{workspace_id}"
    bobs = two["bob"]
    assert code(client.post(f"{base}/devices/{bobs}/scan")) == "device_private"
    assert (
        code(client.put(f"{base}/devices/{bobs}/tools/codex", json={"path": "/bin/sh"})) == "device_private"
    )
    assert code(client.patch(f"{base}/devices/{bobs}", json={"access": "workspace"})) == "device_private"
    allow = {"view": True, "run": True, "manage": True}
    assert code(client.patch(f"{base}/devices/{bobs}", json={"allow": allow})) == "device_private"
    body = {
        "name": "x",
        "provider": "codex",
        "device_id": bobs,
        "account_id": str(uuid.uuid4()),
        "working_dir": "/",
    }
    assert client.post(f"{base}/instances", json=body).status_code in (403, 404)


def test_its_owner_may_open_it_to_the_workspace(
    client: TestClient, workspace_id: str, two: dict[str, str]
) -> None:
    base = f"/api/workspaces/{workspace_id}/devices"
    login_as(client, "bob@example.com")
    assert client.patch(f"{base}/{two['bob']}", json={"access": "workspace"}).json()["access"] == "workspace"
    login_as(client, "ann@example.com")
    assert devices(client, workspace_id)["Bob 的 Mac"]["mine"]
    assert client.post(f"{base}/{two['bob']}/scan").status_code == 202
    # Open to be used, but still not Ann's to open or close.
    assert code(client.patch(f"{base}/{two['bob']}", json={"access": "owner"})) == "device_private"


def test_what_it_does_not_allow_is_refused(
    client: TestClient, workspace_id: str, two: dict[str, str]
) -> None:
    base = f"/api/workspaces/{workspace_id}/devices"
    login_as(client, "bob@example.com")
    allow = {"view": True, "run": False, "manage": False}
    assert client.patch(f"{base}/{two['bob']}", json={"allow": allow}).json()["allow"] == allow
    assert code(client.post(f"{base}/{two['bob']}/scan")) == "device_not_allowed"


def test_an_administrator_may_disconnect_it(
    client: TestClient, workspace_id: str, two: dict[str, str]
) -> None:
    base = f"/api/workspaces/{workspace_id}/devices"
    login_as(client, "ann@example.com")
    assert client.delete(f"{base}/{two['bob']}").status_code == 403
    login_owner(client)
    assert client.delete(f"{base}/{two['bob']}").status_code == 204
    hello = client.post("/api/runner/hello", headers={"Authorization": "Bearer token-bob"}, json={})
    assert code(hello) == "invalid_runner_token"


# ------------------------------------------------------------------ the connection


class Runner:
    """A runner as the server sees it: requests with a token."""

    def __init__(self, app: FastAPI, name: str) -> None:
        self.client = TestClient(app, headers={"Authorization": f"Bearer token-{name}"})
        self.session_id = str(uuid.uuid4())

    def hello(self, **more: Any):
        data = Hello(version="1", name="x", os="Linux", session_id=uuid.UUID(self.session_id))
        return self.client.post("/api/runner/hello", json=data.model_dump(mode="json") | more)

    def ask(self, *working: str, wait: float = 0) -> list[dict[str, Any]]:
        data = Ask(wait_seconds=wait, working=[uuid.UUID(w) for w in working])
        response = self.client.post("/api/runner/ask", json=data.model_dump(mode="json"))
        assert response.status_code == 200, response.text
        return response.json()["commands"]

    def answer(self, command: str, **more: Any) -> None:
        data = CommandResult(id=uuid.UUID(command), **more)
        assert self.client.post("/api/runner/answer", json=data.model_dump(mode="json")).status_code == 204


@pytest.fixture
def mac(app: FastAPI, client: TestClient, workspace_id: str) -> Runner:
    add_device(app, workspace_id, None, "mac", access="workspace")
    return Runner(app, "mac")


def ask_for(app: FastAPI, kind: str = Kind.QUOTA, payload: dict[str, Any] | None = None) -> str:
    with app.state.session_factory.begin() as session:
        device = session.scalars(select(Device).where(Device.name == "mac")).one()
        return str(service.send(session, device.id, kind, payload or {}, "ref"))


@pytest.fixture
def heard(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the module that asked is told."""
    told: list[dict[str, Any]] = []
    monkeypatch.setitem(
        service._results, Kind.QUOTA, [lambda _s, _d, ref, result: told.append(result | {"ref": ref})]
    )
    return told


def test_a_command_is_given_done_and_answered_once(
    app: FastAPI, mac: Runner, heard: list[dict[str, Any]]
) -> None:
    assert mac.hello().status_code == 200
    number = ask_for(app, payload={"password": "hunter2-secret"})
    with app.state.session_factory() as session:
        sealed = session.get(DeviceCommand, uuid.UUID(number)).payload_sealed
    assert "hunter2" not in sealed
    (command,) = mac.ask()
    assert command["id"] == number and command["payload"]["password"] == "hunter2-secret"
    assert mac.ask(number) == [], "it is working on it"
    mac.answer(number, result={"n": 1}, final=False)
    mac.answer(number, result={"n": 2})
    mac.answer(number, result={"n": 3})  # sent twice because the first answer seemed lost
    assert [h["n"] for h in heard] == [1, 2] and heard[0]["ref"] == "ref"
    assert mac.ask() == []
    with app.state.session_factory() as session:
        assert session.get(DeviceCommand, uuid.UUID(number)).payload_sealed == ""


def test_a_command_lost_on_the_way_is_given_again(app: FastAPI, mac: Runner) -> None:
    number = ask_for(app)
    assert [c["id"] for c in mac.ask()] == [number]
    assert [c["id"] for c in mac.ask()] == [number], "the runner does not know of it"


def test_waiting_ends_as_soon_as_there_is_work(app: FastAPI, mac: Runner) -> None:
    threading.Timer(0.3, lambda: ask_for(app)).start()
    started = utcnow()
    assert len(mac.ask(wait=10)) == 1
    assert utcnow() - started < timedelta(seconds=5)


def test_a_computer_is_woken_when_there_is_something_to_find(
    app: FastAPI, mac: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A savepoint that ends is no commit: whoever comes then finds nothing and sleeps on."""
    woken: list[uuid.UUID] = []
    monkeypatch.setattr(service.bell, "ring", woken.append)
    with app.state.session_factory() as session:
        number = session.scalars(select(Device.id).where(Device.name == "mac")).one()
        with session.begin_nested():
            service.send(session, number, Kind.DETECT, {}, None)
        with session.begin_nested():
            pass
        assert woken == []
        session.commit()
        assert woken == [number]
        session.commit()
        service.send(session, number, Kind.DETECT, {}, None)
        session.rollback()
        session.commit()
    assert woken == [number], "what was taken back wakes nobody"


def test_what_a_restarted_computer_had_begun_is_over(
    app: FastAPI, mac: Runner, heard: list[dict[str, Any]]
) -> None:
    mac.hello()
    ask_for(app)
    forget = ask_for(app, Kind.FORGET_ACCOUNT)
    mac.ask()
    mac.session_id = str(uuid.uuid4())
    mac.hello()
    assert [h["reason"]["code"] for h in heard] == ["device_restarted"]
    assert [c["id"] for c in mac.ask()] == [forget], "removing a sign-in is not given up"


def test_a_computer_that_never_answers(app: FastAPI, mac: Runner, heard: list[dict[str, Any]]) -> None:
    ask_for(app)
    with app.state.session_factory.begin() as session:
        assert service.sweep(session, utcnow()) == 0
        assert service.sweep(session, utcnow() + timedelta(minutes=10)) == 1
    (told,) = heard
    assert told["reason"]["code"] == "device_silent" and "mac" in told["reason"]["text"]
    assert told["ok"] is False and told["state"] == "failed" and told["windows"] == []
    assert mac.ask() == []


def test_another_version_is_told_to_update(mac: Runner) -> None:
    assert code(mac.hello(protocol=PROTOCOL + 1)) == "server_older"


def test_a_computer_cannot_answer_for_another(
    app: FastAPI, workspace_id: str, mac: Runner, heard: list[dict[str, Any]]
) -> None:
    add_device(app, workspace_id, None, "other")
    number = ask_for(app)
    Runner(app, "other").answer(number, result={"n": 1})
    assert heard == []


def test_a_new_member_has_no_computers(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_device(app, workspace_id, "owner@example.com")
    add_member(app, workspace_id, "eve@example.com", Role.VIEWER)
    with app.state.session_factory() as session:
        assert session.scalar(select(Membership.role).where(Membership.role == Role.VIEWER))
    login_as(client, "eve@example.com")
    (shown,) = devices(client, workspace_id).values()
    assert not shown["mine"]
    assert client.post(f"/api/workspaces/{workspace_id}/devices/{shown['id']}/scan").status_code == 403


# ------------------------------------------------------------------ somebody leaves


def test_a_computer_goes_with_its_owner_once_it_is_clean(
    app: FastAPI, client: TestClient, workspace_id: str, heard: list[dict[str, Any]]
) -> None:
    """A seat of the team is signed in there: that has to come off, and nothing else may go on."""
    add_member(app, workspace_id, "ann@example.com", "member")
    add_device(app, workspace_id, "ann@example.com", "mac")
    add_device(app, workspace_id, "ann@example.com", "old laptop")
    mac = Runner(app, "mac")
    seat = ask_for(app, Kind.FORGET_ACCOUNT, {"provider": "codex", "account_id": str(uuid.uuid4())})
    ask_for(app)
    ann = member_id(app, "ann@example.com")
    left = client.delete(f"/api/workspaces/{workspace_id}/members/{ann}").json()["left_to_do"]
    assert [todo["what"]["code"] for todo in left] == ["device_leaving"]
    assert set(devices(client, workspace_id)) & {"mac", "old laptop"} == set()
    # It still comes in, gets this one thing to do, and is out with the answer.
    assert mac.hello().status_code == 200
    assert [c["id"] for c in mac.ask()] == [seat]
    assert heard == []
    mac.answer(seat, ok=True)
    assert code(mac.hello()) == "invalid_runner_token"
    assert code(Runner(app, "old laptop").hello()) == "invalid_runner_token"
    with app.state.session_factory() as session:
        assert session.scalars(select(Device).where(Device.kind != "embedded")).all() == []


def member_id(app: FastAPI, email: str) -> uuid.UUID:
    with app.state.session_factory() as session:
        return session.scalars(select(User.id).where(User.email == email)).one()


# ------------------------------------------------------------------ the server's own computer


@pytest.mark.parametrize(
    ("node", "name"), [("10fa7a30896a", ""), ("", ""), ("mac-mini.local", "mac-mini"), ("decade", "decade")]
)
def test_a_server_is_not_called_by_the_number_of_its_container(
    app: FastAPI, workspace_id: str, monkeypatch: pytest.MonkeyPatch, node: str, name: str
) -> None:
    monkeypatch.setattr(embedded.platform, "node", lambda: node)
    with app.state.session_factory.begin() as session:
        embedded.ensure(session)
        row = service.local(session, uuid.UUID(workspace_id))
        assert row is not None
        row.name = "10fa7a30896a"
        session.flush()
        embedded.ensure(session)
        assert row.name == name
        said = reason("device_offline", name=row.label)
        assert (name or "这台服务器") in said.text and "@" not in said.text
        assert (name or "This server") in in_language(Reason(**said.model_dump()), "en") or name == ""
        row.name = "书房的服务器"
        embedded.ensure(session)
        assert row.name == row.label == "书房的服务器"
