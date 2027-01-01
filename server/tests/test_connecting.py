"""Connecting a computer to a server: the link and its code (modules/devices/pairing.py), what is said
without HTTPS (core/channel.py), a clock that is wrong and another version, and the computer's own side
(runner/connections.py, workers.py), at the end with two real processes."""

import json
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism import __version__
from thingprism.core import channel
from thingprism.core.db import utcnow
from thingprism.integrations.web.addresses import AddressRule
from thingprism.modules.devices import clocks, pairing
from thingprism.modules.devices.models import Device, DevicePairing
from thingprism.modules.devices.sealed_requests import SealedRequests, Turns
from thingprism.runner import joining, link
from thingprism.runner.connections import Connection, Connections, open_link
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.joining import JoinRefused, read_link
from thingprism.runner.link import HttpLink, LinkError
from thingprism.runner.outbox import Outbox
from thingprism.runner.protocol import PROTOCOL, Ask, CommandResult, Happened, Hello
from thingprism.runner.remote import _state_after
from thingprism.runner.workers import Workers

from .computer import wait_until
from .conftest import OWNER, add_member, login_as
from .hub import Hub
from .test_runner_remote import server  # noqa: F401 - a fixture

# ruff: noqa: F811 - the fixture is used by its name

CODE = "K7QF2M9PX4TD9HWC"
HELLO: dict[str, Any] = {"version": "1", "name": "x", "os": "Linux", "session_id": uuid.UUID(int=1)}


@pytest.fixture(autouse=True)
def fresh_limit(app: FastAPI) -> None:
    app.state.join_limit.reset()


# ---------------------------------------------------------------- the link


@pytest.mark.parametrize(
    "text",
    [
        f"https://tp.example.com/connect#{joining.written(CODE)}",
        f"  https://tp.example.com/connect#{CODE.lower()}\n",
        f"thingprism://join?server=https%3A%2F%2Ftp.example.com&code={CODE}",
    ],
)
def test_both_forms_of_the_link_are_read(text: str) -> None:
    found = read_link(text)
    assert found == joining.JoinLink("https://tp.example.com", CODE)
    assert read_link(found.page) == read_link(found.app) == found


@pytest.mark.parametrize(
    "text",
    [
        "",
        CODE,
        "https://tp.example.com/connect",
        f"https://tp.example.com/connect#{CODE}A",
        f"ftp://tp.example.com/connect#{CODE}",
        f"https://somebody:secret@tp.example.com/connect#{CODE}",
        f"thingprism://join?server=file%3A%2F%2F%2Fetc&code={CODE}",
        f"thingprism://join?code={CODE}",
    ],
)
def test_anything_else_is_not_a_link(text: str) -> None:
    assert refused(lambda: read_link(text)) == "join_link_unreadable"


@pytest.mark.parametrize(
    ("where", "address", "code"),
    [
        ("http://nas.local:8736", "192.168.1.5", None),
        ("http://tp.example.com", "203.0.113.7", "join_needs_https"),
        ("https://tp.example.com", "203.0.113.7", None),
        ("http://gone.example.com", None, "join_server_unreachable"),
    ],
)
def test_without_https_only_in_ones_own_network(where: str, address: str | None, code: str | None) -> None:
    def resolver(*_: Any, **__: Any) -> list[Any]:
        return [(None, None, None, "", (address, 80))] if address else []

    rule = AddressRule(resolver=resolver)  # type: ignore[arg-type]
    if code is None:
        joining.check_way(where, rule)
    else:
        assert refused(lambda: joining.check_way(where, rule)) == code


# ---------------------------------------------------------------- the code


def begin(hub: Hub, server: str, **more: Any) -> dict[str, Any]:
    """A link as the page gets it; ``real`` leads to the server that listens."""
    made = hub.call("POST", "/devices/pairing", status=201, **more)
    return {**made, "real": joining.JoinLink(server, read_link(made["link"]).code)}


def join(made: dict[str, Any], name: str = "laptop") -> joining.Joined:
    return link.join(made["real"], version="1", name=name, os="Linux")


def refused(work: Callable[[], Any]) -> str:
    with pytest.raises(JoinRefused) as caught:
        work()
    return caught.value.reason.code


def test_a_link_connects_one_computer_to_the_person_who_made_it(hub: Hub, server: str) -> None:
    made = begin(hub, server)
    assert made["command"] is made["by_hand"] is None, "nothing was published that could be fetched"
    assert made["code"].replace("-", "") == made["real"].code and "#" in made["link"]
    where = f"/devices/pairing/{made['id']}"
    assert hub.call("GET", where) == {"state": "waiting", "device_id": None}

    about = link.look(made["real"], "1")
    assert (about.person, about.version) == (OWNER["display_name"], __version__)
    joined = join(made)
    assert hub.call("GET", where) == {"state": "used", "device_id": str(joined.device_id)}
    [shown] = hub.call("GET", "/devices")
    assert (shown["name"], shown["mine"], shown["access"], shown["online"]) == (
        "laptop",
        True,
        "owner",
        False,
    )

    assert refused(lambda: join(made)) == refused(lambda: link.look(made["real"], "1")) == "join_code_gone"
    [line] = [e for e in hub.call("GET", "/audit")["items"] if e["action"] == "device.paired"]
    assert line["target_label"] == "laptop"
    with hub.session() as session:
        kept = session.scalars(select(DevicePairing)).one()
        assert kept.key_sealed == "" and made["real"].code not in kept.code_digest


def test_a_published_version_has_a_command_for_a_computer_without_a_screen(
    hub: Hub, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.state.settings, "released", True)
    made = hub.call("POST", "/devices/pairing", status=201)
    script = f"https://github.com/mqttsnet/thingprism/releases/download/v{__version__}/connect.sh"
    assert made["command"] == f"curl -fsSL {script} | sh -s -- '{made['link']}'"
    by_hand = made["by_hand"]
    assert by_hand["command"] == f"THINGPRISM_FROM=. sh connect.sh '{made['link']}'"
    first, *programs = by_hand["files"]
    assert first == {"architecture": None, "name": "connect.sh", "address": script}
    assert [p["architecture"] for p in programs] == ["x64", "arm64"]
    assert all(p["address"] == script.replace("connect.sh", p["name"]) for p in programs)


def test_a_code_ends(hub: Hub, server: str, app: FastAPI) -> None:
    first, second = begin(hub, server), begin(hub, server)
    assert refused(lambda: join(first)) == "join_code_gone", "one dialog at a time"
    with hub.session() as session:
        session.scalars(select(DevicePairing)).one().expires_at = utcnow() - timedelta(seconds=1)
    assert refused(lambda: join(second)) == "join_code_gone"
    assert hub.call("GET", f"/devices/pairing/{second['id']}")["state"] == "over"
    third = begin(hub, server)
    hub.call("DELETE", f"/devices/pairing/{third['id']}", status=204)
    assert refused(lambda: join(third)) == "join_code_gone"

    app.state.join_limit.reset()
    wrong = {"real": joining.JoinLink(server, joining.new_code())}
    assert {refused(lambda: join(wrong)) for _ in range(10)} == {"join_code_gone"}
    fourth = begin(hub, server)
    assert refused(lambda: join(fourth)) == "too_many_requests"
    app.state.join_limit.reset()
    assert join(fourth).token


def test_who_may_connect_one(hub: Hub, server: str) -> None:
    for role in ("member", "viewer"):
        add_member(hub.app, hub.workspace_id, f"{role}@example.com", role)
    theirs = TestClient(hub.app)
    login_as(theirs, "viewer@example.com")
    assert hub.refused("POST", "/devices/pairing", client=theirs)["code"] == "permission_denied"
    login_as(theirs, "member@example.com")
    made = begin(hub, server, client=theirs)
    assert hub.call("GET", f"/devices/pairing/{made['id']}")["state"] == "over", (
        "only who made it hears of it"
    )

    member = next(m for m in hub.call("GET", "/members") if m["email"] == "member@example.com")
    hub.call("DELETE", f"/members/{member['user_id']}")
    assert refused(lambda: join(made)) == "join_code_gone", "they are no member any more"


def test_a_computer_nobody_heard_of_again_goes(hub: Hub, server: str) -> None:
    """The answer with the token was lost: the row can never be used."""
    join(begin(hub, server))
    with hub.session() as session:
        pairing.sweep(session, utcnow())
        assert session.scalars(select(Device)).one()
        pairing.sweep(session, utcnow() + timedelta(hours=2))
        session.flush()
        assert session.scalars(select(Device)).all() == []


# ---------------------------------------------------------------- without HTTPS


class Listener(httpx2.BaseTransport):
    """Somebody on the way who hears everything, and may answer instead."""

    def __init__(self) -> None:
        self.heard = b""
        self.last: httpx2.Response | None = None
        self.instead: httpx2.Response | None = None
        self._real = httpx2.HTTPTransport()

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if self.instead is not None:
            return self.instead
        self.heard += str(request.url).encode() + str(request.headers).encode() + request.read()
        answer = self._real.handle_request(request)
        content = answer.read()
        self.heard += str(answer.headers).encode() + content
        self.last = httpx2.Response(answer.status_code, content=content)
        return self.last


def test_who_listens_learns_nothing(hub: Hub, server: str) -> None:
    made, ear = begin(hub, server), Listener()
    joined = link.join(made["real"], version="1", name="laptop", os="Linux", transport=ear)
    mine = HttpLink(server, joined.token, device_id=joined.device_id, transport=ear)
    assert mine.hello(Hello(**HELLO)).device_id == joined.device_id
    [command] = mine.ask(Ask(wait_seconds=0)).commands
    assert command.kind == "detect"
    found = {"tools": [], "terminals": [{"id": "x", "name": "My Terminal"}]}
    mine.answer(CommandResult(id=command.id, result=found))
    assert hub.call("GET", "/devices")[0]["terminals"] == [{"id": "x", "name": "My Terminal"}]
    for secret in (made["real"].code, joined.token, "detect", "My Terminal", str(hub.workspace_id)):
        assert secret.encode() not in ear.heard, secret


def test_nobody_else_can_give_orders(hub: Hub, server: str) -> None:
    """Another machine has the address now, and what it says is not from the server."""
    joined, ear = join(begin(hub, server)), Listener()
    mine = HttpLink(server, joined.token, device_id=joined.device_id, transport=ear)
    mine.hello(Hello(**HELLO))
    order = json.dumps({"commands": [{"id": str(uuid.uuid4()), "kind": "launch", "payload": {}}]}).encode()
    for false in (
        httpx2.Response(200, content=order),
        httpx2.Response(200, content=channel.seal(b"0" * 32, order, about="answer")),
        ear.last,  # an old one again
        httpx2.Response(401, json={"error": {"code": "invalid_runner_token", "message": "x"}}),
    ):
        ear.instead = false
        with pytest.raises(LinkError) as caught:
            mine.ask(Ask(wait_seconds=0))
        assert caught.value.code == "join_stranger" and caught.value.lasting
    ear.instead = None
    assert mine.ask(Ask(wait_seconds=0)).commands

    with pytest.raises(LinkError):
        HttpLink(server, "another token", device_id=joined.device_id).hello(Hello(**HELLO))


class Again(httpx2.BaseTransport):
    """Somebody in the same network who keeps what he hears and sends it once more."""

    def __init__(self) -> None:
        self.kept: list[tuple[str, dict[str, str], bytes]] = []
        self._real = httpx2.HTTPTransport()

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        body = request.read()
        self.kept.append((str(request.url), dict(request.headers), body))
        return self._real.handle_request(request)

    def send(self, path: str) -> int:
        url, headers, body = next(k for k in self.kept if k[0].endswith(path))
        return httpx2.post(url, headers=headers, content=body).status_code


def test_what_was_heard_cannot_be_sent_again(hub: Hub, server: str, app: FastAPI) -> None:
    joined, ear = join(begin(hub, server)), Again()
    mine = HttpLink(server, joined.token, device_id=joined.device_id, transport=ear)
    mine.hello(Hello(**HELLO))
    [command] = mine.ask(Ask(wait_seconds=0)).commands
    restarted = uuid.UUID(int=2)
    mine.hello(Hello(version="1", name="x", os="Linux", session_id=restarted))

    def session_id() -> uuid.UUID | None:
        with hub.session() as session:
            return session.get_one(Device, joined.device_id).session_id

    assert ear.send("/hello") == ear.send("/ask") == 409 and session_id() == restarted
    mine.answer(CommandResult(id=command.id, result={"tools": []}))

    # The server is restarted: it knows no turn any more, and the computer begins one by itself.
    middleware = app.middleware_stack
    while not isinstance(middleware, SealedRequests):
        middleware = middleware.app if hasattr(middleware, "app") else middleware._app  # type: ignore[union-attr]
    middleware._turns = Turns()
    assert ear.send("/hello") == 409
    mine.ask(Ask(wait_seconds=0))
    assert session_id() == restarted


def test_an_answer_without_end_is_cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(link, "LARGEST", 1000)
    endless = httpx2.MockTransport(lambda _: httpx2.Response(200, content=b"x" * 5000))
    made = joining.JoinLink("https://tp.example.com", CODE)
    with pytest.raises((JoinRefused, LinkError)):
        link.look(made, "1", transport=endless)


def test_a_certificate_nobody_trusts_has_a_reason_of_its_own() -> None:
    def fail(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed")

    made = joining.JoinLink("https://tp.example.com", CODE)
    assert refused(lambda: link.look(made, "1", transport=httpx2.MockTransport(fail))) == "join_certificate"


def test_a_link_from_a_page_opened_as_localhost_says_so(hub: Hub) -> None:
    hub.client.headers["host"] = "localhost:8736"
    assert hub.call("POST", "/devices/pairing", status=201)["problem"]["code"] == "pairing_only_here"
    hub.client.headers["host"] = "192.168.1.5:8736"
    assert hub.call("POST", "/devices/pairing", status=201)["problem"] is None


def test_a_withdrawn_token_is_worth_nothing(hub: Hub, server: str) -> None:
    joined = join(begin(hub, server))
    ways = ((None, "invalid_runner_token"), (joined.device_id, "join_stranger"))
    for device_id, _code in ways:  # with HTTPS and without
        HttpLink(server, joined.token, device_id=device_id).hello(Hello(**HELLO))
    hub.call("DELETE", f"/devices/{joined.device_id}", status=204)
    for device_id, code in ways:
        with pytest.raises(LinkError) as caught:
            HttpLink(server, joined.token, device_id=device_id).hello(Hello(**HELLO))
        assert caught.value.code == code


# ---------------------------------------------------------------- another version, another time


def test_another_version_says_which_side_to_update(hub: Hub, server: str) -> None:
    made = begin(hub, server)
    data = {"pairing": joining.name_of(made["real"].code), "version": "0", "protocol": PROTOCOL - 1}
    answer = httpx2.post(f"{server}/api/runner/look", json=data).json()
    assert answer["error"]["code"] == "computer_older"

    joined = join(made)
    mine = HttpLink(server, joined.token, device_id=joined.device_id)
    for protocol, theirs, ours in (
        (PROTOCOL - 1, "computer_older", "device_older"),
        (PROTOCOL + 1, "server_older", "device_newer"),
    ):
        with pytest.raises(LinkError) as caught:
            mine.hello(Hello(**HELLO, protocol=protocol))
        assert caught.value.code == theirs and caught.value.lasting
        assert hub.call("GET", "/devices")[0]["problem"]["code"] == ours
    mine.hello(Hello(**HELLO))
    assert hub.call("GET", "/devices")[0]["problem"] is None, "it was updated"


def test_a_wrong_clock_is_said_and_corrected(hub: Hub, server: str) -> None:
    joined = join(begin(hub, server))
    mine = HttpLink(server, joined.token, device_id=joined.device_id)
    mine.hello(Hello(**HELLO, clock=utcnow() + timedelta(hours=3)))
    [shown] = hub.call("GET", "/devices")
    assert (shown["clock"]["code"], shown["clock"]["params"]) == ("device_clock_ahead", {"minutes": 180})

    now = utcnow().replace(microsecond=0)
    later = (now + timedelta(hours=3)).isoformat()
    line = {"at": later, "text": later, "detail": {"resets_at": later}}
    [moved] = clocks.news_in_our_time(Happened(log=[line]), 3 * 3600).log
    assert moved == {"at": now.isoformat(), "text": later, "detail": {"resets_at": later}}

    mine.hello(Hello(**HELLO, clock=utcnow() - timedelta(seconds=20)))
    assert hub.call("GET", "/devices")[0]["clock"] is None, "the way here takes a moment"


# ---------------------------------------------------------------- the computer's side


def test_what_a_computer_keeps_and_what_it_leaves(hub: Hub, server: str, tmp_path: Path) -> None:
    here = Connections(tmp_path)
    connection = here.join(begin(hub, server)["real"].page, "laptop")
    file = here.folder(connection.id) / "connection.json"
    assert file.stat().st_mode & 0o777 == 0o600 and file.parent.stat().st_mode & 0o777 == 0o700
    assert connection.token not in repr(connection) and here.all() == [connection]
    assert refused(lambda: here.look(begin(hub, server)["real"].page)) == "join_already"

    home = Profiles(here.folder(connection.id)).get("account", str(uuid.uuid4()), "codex")
    (home / "auth.json").write_text("{}")
    left = here.leave(connection, forget=False)
    assert (left.accounts, left.kept, left.server_told) == (1, True, True) and home.exists()
    assert here.all() == [] and hub.call("GET", "/devices") == [], "both sides know"
    assert not file.exists(), "the token is gone"


def test_a_computer_that_was_sent_away_can_come_back(hub: Hub, server: str, tmp_path: Path) -> None:
    here = Connections(tmp_path)
    first = here.join(begin(hub, server)["real"].page)
    home = Profiles(here.folder(first.id)).get("account", str(uuid.uuid4()), "codex")
    here.tell(first.id, _state_after(None))
    assert refused(lambda: here.look(begin(hub, server)["real"].page)) == "join_already"

    hub.call("DELETE", f"/devices/{first.device_id}", status=204)
    with pytest.raises(LinkError) as caught:
        open_link(first).hello(Hello(**HELLO))
    here.tell(first.id, _state_after(caught.value))
    again = here.join(begin(hub, server)["real"].page)
    assert again.id == first.id and home.exists() and here.accounts(again.id) == 1
    assert again.token != first.token and here.state(again.id).state == "connecting"
    assert open_link(again).hello(Hello(**HELLO)).device_id == again.device_id
    assert here.all() == [again]


def test_somebody_else_does_not_get_the_folder(hub: Hub, server: str, tmp_path: Path) -> None:
    """Ada's computer was sent away and is connected again with Ben's link."""
    add_member(hub.app, hub.workspace_id, "ben@example.com", "member")
    ben = TestClient(hub.app)
    login_as(ben, "ben@example.com")
    here = Connections(tmp_path)
    ada = here.join(begin(hub, server)["real"].page)
    waiting = Outbox(here.folder(ada.id) / "run" / "log-outbox.jsonl")
    waiting.log({"text": "a line of hers"})
    Profiles(here.folder(ada.id)).get("account", str(uuid.uuid4()), "codex")

    both = here.join(begin(hub, server, client=ben)["real"].page)
    assert both.id != ada.id, "two people may share a computer"
    here.leave(both, forget=True)

    hub.call("DELETE", f"/devices/{ada.device_id}", status=204)
    here.tell(ada.id, _state_after(LinkError("x", code="invalid_runner_token", lasting=True)))
    theirs = here.join(begin(hub, server, client=ben)["real"].page)
    folder = here.folder(theirs.id)
    assert theirs.id != ada.id and here.accounts(theirs.id) == 0
    assert Outbox(folder / "run" / "log-outbox.jsonl").news() is None
    assert here.accounts(ada.id) == 1 and (here.folder(ada.id) / "run" / "log-outbox.jsonl").exists()

    # The same name is not the same person, and a connection from before knows only the name.
    file = here.folder(ada.id) / "connection.json"
    old = json.loads(file.read_text())
    about = joining.About(
        workspace="w", workspace_id=ada.workspace_id, person=ada.person, person_id=uuid.uuid4(), version="1"
    )
    assert not ada.of(server, about)
    file.write_text(json.dumps({k: v for k, v in old.items() if k != "person_id"}))
    before = here.get(ada.id)
    assert before is not None and before.of(server, about)


def test_leaving_with_everything(hub: Hub, server: str, tmp_path: Path) -> None:
    here = Connections(tmp_path)
    connection = here.join(begin(hub, server)["real"].page)
    Profiles(here.folder(connection.id)).get("account", str(uuid.uuid4()), "codex")
    left = here.leave(connection, forget=True)
    assert (left.accounts, left.kept) == (0, False) and not here.folder(connection.id).exists()


def test_the_app_connects_and_leaves(hub: Hub, server: str, tmp_path: Path, app: FastAPI) -> None:
    client, url = hub.client, "/api/computer/servers"
    assert client.get(url).json()["error"]["code"] == "computer_is_server"
    started: list[str] = []

    class Idle(Workers):
        def _start(self, id: str) -> None:
            started.append(id)

    app.state.workers = Idle(Connections(tmp_path))
    try:
        body = {"link": begin(hub, server)["real"].page}
        asked = client.post(f"{url}/look", json=body).json()
        assert (asked["address"], asked["encrypted"]) == (server, False) and client.get(url).json() == []
        made = client.post(url, json=body)
        assert made.status_code == 201 and started == [made.json()["id"]]
        assert "token" not in made.text and made.json()["state"] == "connecting"
        assert client.post(url, json=body).json()["error"]["code"] == "join_code_gone"
        assert client.delete(f"{url}/{made.json()['id']}").json()["server_told"] is True
        assert client.delete(f"{url}/nothing").status_code == 404

        add_member(app, hub.workspace_id, "member@example.com", "admin")
        login_as(client, "member@example.com")
        assert client.get(url).json()["error"]["code"] == "superadmin_required"
    finally:
        app.state.workers = None


def test_a_goodbye_over_https_is_believed(tmp_path: Path) -> None:
    """It is certain who said it, so the process ends and is not started again."""
    gone = _state_after(LinkError("x", code="invalid_runner_token", lasting=True))
    assert gone.state == "ended"
    here = Connections(tmp_path)
    here.folder("ab12").mkdir(parents=True)
    made = Connection(
        id="ab12",
        server="https://x.example",
        device_id=uuid.uuid4(),
        token="t",
        workspace="w",
        workspace_id=uuid.uuid4(),
        person="p",
        joined_at=utcnow(),
    )
    (here.folder("ab12") / "connection.json").write_text(made.model_dump_json())
    here.tell("ab12", gone)
    workers = Workers(here)
    workers.look()
    assert workers._running == {}


# ---------------------------------------------------------------- two real processes


class Running:
    """A server in a process of its own, as somebody would run it."""

    def __init__(self, folder: Path) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        (folder / "home").mkdir(parents=True)
        self.environ = {
            **{k: v for k, v in os.environ.items() if not k.startswith("THINGPRISM_")},
            "HOME": str(folder / "home"),
            "THINGPRISM_DATA_DIR": str(folder / "data"),
            "THINGPRISM_SETUP_TOKEN": "setup",
            "THINGPRISM_EMBEDDED_RUNNER": "false",
            "THINGPRISM_UPDATE_CHECK": "false",
        }
        self.process: subprocess.Popen[bytes] | None = None
        self.client = httpx2.Client(base_url=f"http://127.0.0.1:{self.port}")

    def start(self) -> None:
        command = [sys.executable, "-m", "thingprism.cli", "api", "--host", "127.0.0.1"]
        self.process = subprocess.Popen(  # noqa: S603
            [*command, "--port", str(self.port)], env=self.environ, stderr=subprocess.DEVNULL
        )
        wait_until(self._answers, 60)

    def stop(self) -> None:
        if self.process is not None:
            self.process.send_signal(signal.SIGTERM)
            self.process.wait(20)

    def _answers(self) -> bool:
        try:
            return self.client.get("/api/health").status_code == 200
        except httpx2.HTTPError:
            return False

    def call(self, method: str, path: str, **more: Any) -> Any:
        csrf = {"x-csrf-token": self.client.cookies.get("tp_csrf") or ""}
        answer = self.client.request(method, path, headers=csrf, **more)
        assert answer.status_code < 400, answer.text
        return answer.json() if answer.content else None


@pytest.fixture
def running(tmp_path: Path) -> Iterator[Running]:
    made = Running(tmp_path / "server")
    made.start()
    yield made
    made.stop()


def _commands_left(running: Running) -> int:
    """Asked of the database itself: answers have to arrive as well."""
    with sqlite3.connect(Path(running.environ["THINGPRISM_DATA_DIR"]) / "thingprism.db") as db:
        return db.execute("SELECT count(*) FROM device_commands WHERE state != 'done'").fetchone()[0]


def test_two_real_processes(running: Running, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Connected, the server restarted in between, the runner killed, and withdrawn at the end."""
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr("thingprism.runner.workers.AGAIN_SECONDS", 0.5)
    running.call("POST", "/api/setup", json={**OWNER, "setup_token": "setup"})
    workspace = f"/api/workspaces/{running.call('GET', '/api/workspaces')[0]['id']}"
    here = Connections(tmp_path / "tp")
    connection = here.join(running.call("POST", f"{workspace}/devices/pairing")["link"], "laptop")

    def device() -> dict[str, Any]:
        [found] = running.call("GET", f"{workspace}/devices")
        return found

    def state() -> str:
        return here.state(connection.id).state

    workers = Workers(here)
    workers.start()
    try:
        wait_until(lambda: state() == "connected" and device()["online"], 60)
        wait_until(lambda: device()["os"] and _commands_left(running) == 0, 60)
        [process] = workers._running.values()
        assert connection.token not in " ".join(map(str, process.args))  # type: ignore[arg-type]

        running.stop()
        wait_until(lambda: state() == "unreachable", 60)
        running.start()
        wait_until(lambda: state() == "connected", 60)
        assert process.poll() is None, "the same process all the time"

        process.kill()
        process.wait()
        wait_until(lambda: any(p.poll() is None for p in workers._running.values()), 30)

        running.call("DELETE", f"{workspace}/devices/{connection.device_id}")
        wait_until(lambda: state() == "refused", 60)
        with pytest.raises(LinkError):
            open_link(connection).hello(Hello(**HELLO))
    finally:
        began = time.monotonic()
        workers.stop()
    assert time.monotonic() - began < 8, "closing the app does not wait for it"
