"""Seeing and using a window from elsewhere: on this computer, on another one, and who may."""

# ruff: noqa: F401, F811 - ``world`` is a fixture

import base64
import contextlib
import json
import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core import channel
from thingprism.core.security import token_digest
from thingprism.modules.accounts.models import Account
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.identity.models import User
from thingprism.modules.logs.models import LogEventRow
from thingprism.runner.agent import Agent, Watch
from thingprism.runner.host import Host
from thingprism.runner.link import DEVICE, HttpLink
from thingprism.runner.screens import known as screens
from thingprism.runner.screens.sealing import PROOF, Messages, NotForUs, prove, proven

from .computer import Computer, wait_until
from .conftest import add_member, login_as, login_owner
from .proxy_fakes import free_port
from .test_instances import World, running, world


class Page:
    """An open page that shows a window: reads the stream on a thread, as a browser does."""

    def __init__(self, client: httpx2.Client, url: str) -> None:
        self.client, self.url = client, url
        self.shown = bytearray()
        self.sizes: list[tuple[int, int]] = []
        self.ended = self.closed = False
        self.refused: dict[str, Any] | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        with contextlib.suppress(httpx2.HTTPError), self.client.stream("GET", f"{self.url}/screen") as stream:
            if stream.status_code != 200:
                self.refused = json.loads(stream.read())["error"]
                return
            for line in stream.iter_lines():
                if self._stop.is_set():
                    break
                if line.startswith("data: "):
                    self._take(json.loads(line[6:]))
        self.closed = True

    def _take(self, event: dict[str, Any]) -> None:
        if event["kind"] == "clear":
            self.shown.clear()
        elif event["kind"] == "size":
            self.sizes.append((event["cols"], event["rows"]))
        elif event["kind"] == "ended":
            self.ended = True
        elif event.get("data"):
            self.shown += base64.b64decode(event["data"])

    @property
    def text(self) -> str:
        return self.shown.decode("utf-8", "replace")

    def post(self, path: str, **body: Any):
        return self.client.post(f"{self.url}/screen/{path}", json=body)

    def leave(self) -> None:
        self._stop.set()


class Served:
    """The app on a real port: streams and web sockets need one."""

    def __init__(self, app: FastAPI, client: TestClient) -> None:
        self.port = free_port()
        config = uvicorn.Config(app, host="127.0.0.1", port=self.port, lifespan="off", log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        wait_until(lambda: self._server.started)
        self.address = f"http://127.0.0.1:{self.port}"
        self._client = client
        self.pages: list[Page] = []

    def browser(self) -> httpx2.Client:
        """With the session of whoever is signed in now."""
        cookies = {cookie.name: cookie.value or "" for cookie in self._client.cookies.jar}
        headers = {k: v for k, v in self._client.headers.items() if k.lower() == "x-csrf-token"}
        return httpx2.Client(base_url=self.address, cookies=cookies, headers=headers, timeout=20)

    def open(self, workspace_id: str, window: str) -> Page:
        page = Page(self.browser(), f"/api/workspaces/{workspace_id}/instances/{window}")
        self.pages.append(page)
        return page

    def close(self) -> None:
        for page in self.pages:
            page.leave()
        self._server.should_exit = self._server.force_exit = True
        self._thread.join(10)


@pytest.fixture
def served(app: FastAPI, client: TestClient) -> Iterator[Served]:
    made = Served(app, client)
    yield made
    made.close()


def typed_events(app: FastAPI) -> list[AuditEvent]:
    with app.state.session_factory() as session:
        return list(session.scalars(select(AuditEvent).where(AuditEvent.action == "instance.typed")))


def use(world: World, served: Served, account: str, more: dict[str, Any]) -> None:
    """The whole way: open, see, type, change the size, look a second time, close."""
    made = world.create("claude", account, **more)
    row = world.until(made["id"], running)
    assert row["screen"] is True
    page = served.open(world.workspace_id, made["id"])
    wait_until(lambda: "fake claude" in page.text or page.refused, 20)
    assert page.refused is None and page.sizes == [(120, 36)]
    assert page.post("input", text="请看一下 $(id) `x`").status_code == 204
    assert page.post("input", key="enter").status_code == 204
    wait_until(lambda: "请看一下 $(id) `x`" in page.text)
    assert page.post("size", cols=90, rows=30).status_code == 204
    wait_until(lambda: (90, 30) in page.sizes)
    # Somebody who looks later sees the same, and a key without looking arrives as well.
    later = served.open(world.workspace_id, made["id"])
    wait_until(lambda: "请看一下" in later.text and (90, 30) in later.sizes, 20)
    page.leave()
    assert later.post("input", raw="z").status_code == 204
    events = typed_events(world.app)
    assert len(events) == 1 and "请看" not in json.dumps(events[0].details, ensure_ascii=False)
    world.post(made["id"], "stop")
    world.until(made["id"], lambda r: r["state"] == "stopped")
    wait_until(lambda: later.ended or later.closed, 20)
    gone = served.open(world.workspace_id, made["id"])
    wait_until(lambda: gone.refused is not None)
    assert gone.refused is not None and gone.refused["code"] == "window_not_running"


def test_a_window_on_this_computer(world: World, served: Served) -> None:
    use(world, served, world.account("claude", "a@example.com"), {"terminal": "thingprism"})


def test_a_window_in_the_users_own_terminal_has_no_screen(world: World, served: Served) -> None:
    made = world.create("codex", world.account("codex", "a@example.com"))
    assert world.until(made["id"], running)["screen"] is False
    page = served.open(world.workspace_id, made["id"])
    wait_until(lambda: page.refused is not None)
    assert page.refused is not None and page.refused["code"] == "no_screen"
    assert page.post("input", text="x").json()["error"]["code"] == "no_screen"


def test_who_signs_out_sees_no_more(world: World, served: Served) -> None:
    account = world.account("claude", "a@example.com")
    made = world.create("claude", account, terminal="thingprism")
    world.until(made["id"], running)
    page = served.open(world.workspace_id, made["id"])
    wait_until(lambda: "fake claude" in page.text, 20)
    assert not page.closed
    assert page.client.post("/api/auth/logout").status_code in (200, 204)
    wait_until(lambda: page.closed, 10)
    assert not page.ended, "the window goes on, only this page has nothing to look at any more"


class Another:
    """A second computer that works for this server over the network, with its own directories."""

    def __init__(
        self,
        app: FastAPI,
        workspace_id: str,
        address: str,
        folder: Path,
        owner: str | None,
        *,
        sealed: bool = False,
    ) -> None:
        self.computer = Computer(folder)
        with app.state.session_factory.begin() as session:
            owner_id = session.scalar(select(User.id).where(User.email == owner)) if owner else None
            row = Device(
                workspace_id=uuid.UUID(workspace_id), name="书房的电脑", kind="runner", owner_id=owner_id,
                access="owner" if owner else "workspace", token_digest=token_digest("token-study"),
            )  # fmt: skip
            session.add(row)
            session.flush()
            self.id = row.id
            if sealed:  # as a computer that was connected without HTTPS
                key = base64.b64encode(channel.key_from("token-study", "runner")).decode()
                assert devices._box is not None
                row.peer_secret_sealed = devices._box.seal(key, context=devices.channel_context(row.id))
        host = Host(
            self.computer.profiles, machine=self.computer.machine, supervisor=self.computer.supervisor
        )
        agent = Agent(
            HttpLink(address, "token-study", device_id=self.id if sealed else None),
            host,
            name="study",
            version="1",
        )
        self._watch = Watch(host)
        self._watch.listen(agent.outbox.runs)
        self._watch.start()
        self._stop = threading.Event()
        threading.Thread(target=agent.run, args=(self._stop,), daemon=True).start()
        wait_until(lambda: self._is_there(app))  # until it has said hello, it cannot be asked anything

    def _is_there(self, app: FastAPI) -> bool:
        with app.state.session_factory() as session:
            return devices.online(session, self.id)

    def account(self, app: FastAPI, workspace_id: str, email: str, tool: str = "claude") -> str:
        number = uuid.uuid4()
        with app.state.session_factory.begin() as session:
            session.add(
                Account(id=number, identity_id=number, workspace_id=uuid.UUID(workspace_id),
                        provider=tool, kind="tool", name="书房", share_history=True, email=email,
                        device_id=self.id, login_method="link")
            )  # fmt: skip
        self.computer.sign_in(self.computer.account(tool).model_copy(update={"id": number}), email)
        return str(number)

    def close(self) -> None:
        self._stop.set()
        self._watch.stop()
        for record in self.computer.supervisor.records.all():
            screens.stop(self.computer.profiles.run, record.run_id)
        self.computer.close()


@pytest.fixture
def another(
    app: FastAPI, workspace_id: str, served: Served, tmp_path: Path
) -> Iterator[Callable[..., Another]]:
    made: list[Another] = []

    def make(owner: str | None = None, *, sealed: bool = False) -> Another:
        folder = tmp_path / "study"
        folder.mkdir()
        made.append(Another(app, workspace_id, served.address, folder, owner, sealed=sealed))
        return made[-1]

    yield make
    for each in made:
        each.close()


@pytest.mark.parametrize("sealed", [False, True])
def test_a_window_on_another_computer(
    world: World, served: Served, another: Callable[..., Another], sealed: bool
) -> None:
    study = another(sealed=sealed)
    account = study.account(world.app, world.workspace_id, "a@example.com")
    folder = str(study.computer.project)
    use(world, served, account, {"device_id": str(study.id), "working_dir": folder})


def test_nobody_looks_into_somebody_elses_computer(
    world: World,
    served: Served,
    another: Callable[..., Another],
) -> None:
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    study = another("ann@example.com")
    account = study.account(world.app, world.workspace_id, "a@example.com")
    login_as(world.client, "ann@example.com")
    made = world.create("claude", account, device_id=str(study.id), working_dir=str(study.computer.project))
    world.until(made["id"], running)
    login_owner(world.client)  # the owner of the workspace, and not of the computer
    page = served.open(world.workspace_id, made["id"])
    wait_until(lambda: page.refused is not None)
    assert page.refused is not None and page.refused["code"] == "instance_gone"
    assert page.post("input", text="x").json()["error"]["code"] == "instance_gone"
    # A computer's connection is taken only for the view it was asked for, and only with its own token.
    sealed = {DEVICE: str(study.id), PROOF: prove(channel.key_from("wrong", "runner"), uuid.uuid4())}
    for who in ({"Authorization": "Bearer token-study"}, {"Authorization": "Bearer wrong"}, sealed):
        answer = httpx2.get(
            f"{served.address}/api/runner/screens/{uuid.uuid4()}",
            headers={**who, "Connection": "Upgrade", "Upgrade": "websocket",
                     "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="},
        )  # fmt: skip
        assert answer.status_code == 403


def test_without_https_every_message_is_good_for_its_place_only() -> None:
    key, number = channel.key_from("a", "runner"), uuid.uuid4()
    assert proven(key, number, prove(key, number))
    for other_key, other_number in ((channel.key_from("b", "runner"), number), (key, uuid.uuid4())):
        assert not proven(other_key, other_number, prove(key, number))
    assert not proven(key, number, "") and not proven(key, number, "ä")

    def pair() -> tuple[Messages, Messages]:
        return Messages(key, number, "computer"), Messages(key, number, "server")

    computer, server = pair()
    first, second = computer.seal("一".encode()), computer.seal(b"two")
    assert "一".encode() not in first and [server.open(first), server.open(second)] == ["一".encode(), b"two"]
    assert computer.open(server.seal(b"back")) == b"back"
    changed = first[:-1] + bytes([first[-1] ^ 1])  # a fixed letter would be the right one every 256th time
    for heard in ([first, first], [second], [changed], [b""]):  # again, left out, changed, empty
        _, fresh = pair()
        with pytest.raises(NotForUs):
            for message in heard:
                fresh.open(message)
    with pytest.raises(NotForUs):  # sent back to where it came from
        pair()[0].open(first)


def test_why_a_window_did_not_open_is_told_and_not_kept(world: World) -> None:
    account = world.account("claude", "a@example.com")
    world.computer.tools.set(refuse="a@example.com")
    made = world.create("claude", account, terminal="thingprism")
    world.until(made["id"], lambda r: r["state"] == "failed")
    url = f"{world.url}/instances/{made['id']}"
    said = world.client.get(f"{url}/last-words").json()["text"]
    assert said == "Error: something went wrong", "without the line our script adds for whoever sits there"
    with world.app.state.session_factory() as session:
        for table in (DeviceCommand, LogEventRow):
            rows = session.execute(select(table)).mappings().all()
            assert "something went wrong" not in str([dict(row) for row in rows])
    world.computer.tools.set(refuse="")
    world.post(made["id"], "start")
    world.until(made["id"], running)
    assert world.client.get(f"{url}/last-words").json() == {"text": None}
