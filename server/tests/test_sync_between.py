"""Two and three installations that keep one list by way of a server (modules/sync, modules/vault): joining,
the recovery code, being removed, a computer that was copied, and a server that does everything wrong it can.
"""

import io
import json
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, make_url, select, text

from thingprism import backup
from thingprism.app import create_app
from thingprism.core.crypto import SecretBox
from thingprism.core.reasons import reason
from thingprism.integrations.sync import boxes, codes
from thingprism.integrations.sync.boxes import Key
from thingprism.integrations.web import Outbound
from thingprism.models import Base
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import embedded
from thingprism.modules.identity.models import AuthSession, User
from thingprism.modules.identity.service import DESKTOP
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.sync import people, places, starting, watching
from thingprism.modules.sync.keys import Here, b64, save, unb64
from thingprism.modules.sync.syncer import Syncer
from thingprism.modules.vault.models import SyncComputer, SyncVault
from thingprism.runner import joining, keeping

from .computer import wait_until
from .conftest import OWNER, add_member, login_as
from .hub import GOOD_KEY
from .served import served
from .two import Installation, one_more_app, set_up

SERVER = "https://sync.example.com"
PASSWORD = {"my_password": OWNER["password"]}
OTP = "JBSWY3DPEHPK3PXP"


class Wire:
    """Between the computers and the server. ``evil`` may answer in its place, or change what it says."""

    def __init__(self, app: FastAPI) -> None:
        self.inside = TestClient(app, base_url=SERVER)
        self.evil: Callable[[str, dict[str, Any], Callable[[dict[str, Any]], Any]], Any] | None = None
        self.said: list[tuple[str, str]] = []
        self.cut = False

    def carry(self, asked: httpx2.Request) -> httpx2.Response:
        if self.cut:
            raise httpx2.ConnectError("the cable is out")
        path, body = asked.url.path.removeprefix(keeping.PLACE), json.loads(asked.read() or b"{}")

        def honest(body: dict[str, Any]) -> Any:
            said = self.inside.request("POST", asked.url.path, json=body, headers=_auth(asked))
            self.said.append((path, said.text))
            return said

        said = self.evil(path, body, honest) if self.evil is not None else honest(body)
        if isinstance(said, dict):
            return httpx2.Response(200, json=said)
        return httpx2.Response(said.status_code, content=said.content)


def _auth(asked: httpx2.Request) -> dict[str, str]:
    found = asked.headers.get("authorization")
    return {"authorization": found} if found else {}


@dataclass
class Joined(Installation):
    """An installation with its own side of sync, exchanging when a test says so."""

    syncer: Syncer = field(default=None)  # type: ignore[assignment]

    def sync(self, method: str = "GET", path: str = "", *, status: int = 200, **more: Any) -> Any:
        return self.call(method, f"/sync{path}", status=status, **more)

    def exchange(self) -> bool:
        return self.syncer.exchange(self.ws)

    @property
    def here(self) -> Here:
        found = self.syncer.tools.load(self.ws)
        assert found is not None
        return found

    @property
    def why(self) -> str | None:
        reason = self.here.reason
        return reason.code if reason is not None else None

    def keep(self, here: Here) -> None:
        with self.session() as session:
            save(session, self.app.state.secret_box, here)


@dataclass
class Scene:
    a: Joined
    b: Joined
    server: FastAPI
    keeper: TestClient
    wire: Wire
    code: str = ""

    def link(self) -> str:
        """From the server's page."""
        link = joining.read_link(self.keeper.post("/api/vault/links").json()["link"])
        return joining.JoinLink(SERVER, link.code, sync=True).page

    def first(self) -> None:
        self.code = self.a.sync("POST", "/start", json={"link": self.link()})["recovery_code"]

    def let_in(self, new: Joined, old: Joined | None = None) -> dict[str, Any]:
        """By a link of ``old``, which is shown there meanwhile."""
        old = old or self.a
        invitation = old.sync("POST", "/invitations", status=201, json=PASSWORD)
        done = threading.Event()
        seen: list[dict[str, Any]] = []

        def show() -> None:
            while not done.wait(0.1):
                seen.append(old.sync("GET", f"/invitations/{invitation['id']}"))

        thread = threading.Thread(target=show, daemon=True)
        thread.start()
        try:
            started = new.sync("POST", "/start", json={"link": invitation["link"]})
        finally:
            done.set()
            thread.join(10)
        assert seen[-1]["state"] == "joined" and started["recovery_code"] is None
        return started["sync"]

    def both(self) -> None:
        self.first()
        assert self.let_in(self.b)["state"] == "choose"
        assert self.b.sync("POST", "/begin")["state"] == "on"
        self.settle()

    def settle(self, *who: Joined) -> None:
        group = who or (self.a, self.b)
        for _ in range(3):
            for one in group:
                assert one.exchange(), one.why
        assert all(one.here.kept.book == group[0].here.kept.book for one in group)

    def stored(self) -> SyncVault:
        with self.server.state.session_factory() as session:
            return session.scalars(select(SyncVault)).one()

    def put(self, box: bytes, number: int | None = None) -> None:
        with self.server.state.session_factory.begin() as session:
            row = session.scalars(select(SyncVault)).one()
            row.box, row.number = b64(box), number or row.number


@pytest.fixture(scope="session")
def apps(tmp_path_factory: pytest.TempPathFactory, database_url: str) -> Iterator[dict[str, FastAPI]]:
    """Somebody's computer has SQLite. The server has what these tests are run with."""
    computer = one_more_app(tmp_path_factory.mktemp("b"))
    if database_url.startswith("sqlite"):
        yield {"b": computer, "server": one_more_app(tmp_path_factory.mktemp("server"))}
        return
    url, name = make_url(database_url), f"tp_sync_{uuid.uuid4().hex[:8]}"
    engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    own = url.set(database=name).render_as_string(hide_password=False)
    server = one_more_app(tmp_path_factory.mktemp("server"), own)
    try:
        yield {"b": computer, "server": server}
    finally:
        server.state.engine.dispose()
        with engine.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        engine.dispose()


def joined(
    app: FastAPI, client: TestClient, workspace_id: str, transport: httpx2.BaseTransport | None
) -> Joined:
    before: Syncer = app.state.syncer
    before.stop()  # a test says itself when something is exchanged
    app.state.syncer = Syncer(replace(before.tools, transport=transport, check_proxies=lambda _: None))
    return Joined(app, client, workspace_id, syncer=app.state.syncer)


@pytest.fixture
def scene(app: FastAPI, client: TestClient, workspace_id: str, apps: dict[str, FastAPI]) -> Iterator[Scene]:
    with set_up(apps["b"]) as (there, workspace), set_up(apps["server"]) as (keeper, _):
        app.state.proxy_monitor.probe = apps["b"].state.proxy_monitor.probe
        for one in (app, apps["b"]):
            one.state.outbound = Outbound(transport=httpx2.MockTransport(lambda _: httpx2.Response(500)))
        apps["server"].state.join_limit.reset()
        apps["server"].state.vault_writes = apps["server"].state.vault_tries = _Unlimited()
        wire = Wire(apps["server"])
        through = httpx2.MockTransport(wire.carry)
        a = joined(app, client, workspace_id, through)
        b = joined(apps["b"], there, workspace, through)
        yield Scene(a, b, apps["server"], keeper, wire)


class _Unlimited:
    """These tests write more often than people."""

    def wait(self, _key: str) -> int:
        return 0

    def hit(self, _key: str) -> None: ...


# ---------------------------------------------------------------- the usual way


def test_the_first_computer_and_the_second(scene: Scene) -> None:
    a, b = scene.a, scene.b
    assert a.sync()["state"] == "off"
    a.add("工作", note="nur fuer uns", proxy_id=uuid.UUID(a.add_proxy()))
    a.add("beide", identity_key="i", email="me@example.com")
    b.add("beide hier", identity_key="i", email="me@example.com")
    b.add("nur B")
    link = scene.link()
    found = a.sync("POST", "/look", json={"link": link})
    assert found == {
        "address": SERVER,
        "person": "Owner",
        "encrypted": True,
        "holds": False,
        "asks_computer": False,
    }
    scene.code = a.sync("POST", "/start", json={"link": link})["recovery_code"]
    assert codes.read_code(scene.code)
    shown = a.sync()
    assert (shown["state"], shown["waiting"], shown["reason"], len(shown["computers"])) == (
        "on",
        False,
        None,
        1,
    )
    waiting = scene.let_in(b)
    assert waiting["meeting"] == {"here": 2, "there": 2, "both": 1} and b.names() == {"beide hier", "nur B"}
    assert b.sync("POST", "/begin")["state"] == "on"
    scene.settle()
    assert a.shown() == b.shown() and a.names() == {"工作", "beide", "nur B"}
    a.change("工作", name="Arbeit")
    b.delete("nur B")
    b.exchange()
    scene.settle()
    assert a.shown() == b.shown() and len(b.sync()["computers"]) == 2


def test_another_name_of_a_computer_reaches_the_others(scene: Scene) -> None:
    a, b = scene.a, scene.b
    for one in (a, b):
        with one.session() as session:
            embedded.ensure(session)
    scene.first()
    scene.let_in(b)
    b.sync("POST", "/begin")
    scene.settle()

    def names(of: Joined) -> dict[bool, str]:
        return {c["is_this"]: c["name"] for c in of.sync()["computers"]}

    before = names(b)
    [own] = [device for device in a.call("GET", "/devices") if device["kind"] == "embedded"]
    heard: list[uuid.UUID] = []
    deafen = watching.listen(heard.append)
    try:
        a.call("PATCH", f"/devices/{own['id']}", json={"keep_awake": True})
        assert not heard, "nobody else shows that"
        a.call("PATCH", f"/devices/{own['id']}", json={"name": "Werkstatt"})
        assert heard == [uuid.UUID(a.workspace_id)]
    finally:
        deafen()
    scene.settle()
    assert names(b) == {True: before[True], False: "Werkstatt"} and names(a)[True] == "Werkstatt"
    box = scene.stored().box
    scene.settle()
    assert scene.stored().box == box, "it is said once"


def test_before_two_lists_become_one_there_is_a_backup(scene: Scene) -> None:
    folder = scene.b.app.state.settings.data_dir / "backups"
    before = set(folder.glob("*.tar.gz"))
    scene.first()
    scene.b.add("von B")
    scene.let_in(scene.b)
    scene.b.sync("POST", "/begin")
    assert len(set(folder.glob("*.tar.gz")) - before) == 1


def test_with_the_recovery_code(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.first()
    assert b.sync("POST", "/start", json={"link": scene.link()})["sync"]["state"] == "code"
    for wrong in ("x", codes.new_code()):
        assert b.refused("POST", "/sync/code", json={"code": wrong})["code"] == "sync_code_wrong"
    assert b.sync("POST", "/code", json={"code": scene.code.lower().replace("-", " ")})["state"] == "choose"
    b.sync("POST", "/begin")
    scene.settle()
    assert b.shown() == a.shown() and len(a.sync()["computers"]) == 2
    a.sync("POST", "/recovery/saved")
    scene.settle()
    assert b.sync()["recovery_saved"]
    new = b.sync("POST", "/recovery", json=PASSWORD)["recovery_code"]
    scene.settle()
    label = boxes.read_label(unb64(scene.stored().box))
    assert boxes.key_for_code(label, codes.private_of(codes.read_code(new) or "")) == a.here.keys.key
    with pytest.raises(boxes.BoxRefused):
        boxes.key_for_code(label, codes.private_of(codes.read_code(scene.code) or ""))
    assert not a.sync()["recovery_saved"]


def test_what_was_changed_without_a_connection_arrives_later(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    scene.wire.cut = True
    a.change("工作", note="unterwegs")
    assert not a.exchange() and a.why == "server_silent"
    at = a.here.kept.clock
    assert not a.exchange() and a.here.kept.clock == at  # it was noted then, and is not any later now
    assert a.sync()["waiting"] and a.sync()["state"] == "on"
    scene.wire.cut = False
    scene.settle()
    assert b.named("工作").note == "unterwegs" and a.sync()["reason"] is None


def test_the_connection_is_lost_while_the_first_one_begins(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")

    def lost(path: str, body: dict[str, Any], honest: Any) -> Any:
        if path in ("/read", "/write"):
            raise httpx2.ConnectError("the cable is out")
        return honest(body)

    scene.wire.evil = lost
    started = a.sync("POST", "/start", json={"link": scene.link()})
    assert codes.read_code(started["recovery_code"])
    assert (started["sync"]["state"], started["sync"]["waiting"]) == ("on", True)
    assert started["sync"]["reason"]["code"] == "server_silent"
    scene.wire.evil = None
    assert a.exchange() and a.sync()["reason"] is None
    scene.let_in(b)
    b.sync("POST", "/begin")
    scene.settle()
    assert b.names() == {"工作"}


def test_both_write_at_the_same_moment(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    a.change("工作", color="4")
    raced = []

    def b_is_faster(path: str, body: dict[str, Any], honest: Any) -> Any:
        if path == "/write" and not raced:
            raced.append(path)
            b.change("工作", name="B war schneller")
            assert b.exchange()
        return honest(body)

    scene.wire.evil = b_is_faster
    assert a.exchange() and raced
    scene.settle()
    assert a.shown() == b.shown() == b.shown()
    assert (a.named("B war schneller").color, b.named("B war schneller").color) == ("4", "4")


def test_what_somebody_decides_while_the_box_is_on_its_way_is_sent_next(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    a.change("工作", color="4")
    first = []

    def meanwhile(path: str, body: dict[str, Any], honest: Any) -> Any:
        if path == "/write" and not first:
            first.append(path)
            a.sync("PUT", "/secrets", json={**PASSWORD, "on": True})
        return honest(body)

    scene.wire.evil = meanwhile
    a.exchange()
    assert a.here.kept.unsent and a.sync()["waiting"]
    scene.settle()
    assert b.sync()["secrets"]


def test_keys_go_along_when_they_are_switched_on(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add_key("OpenAI")
    scene.both()
    assert b.named("OpenAI").secret_sealed is None
    assert (
        a.refused("PUT", "/sync/secrets", json={"on": True, "my_password": "wrong"})["code"]
        == "wrong_password"
    )
    a.sync("PUT", "/secrets", json={**PASSWORD, "on": True})
    scene.settle()
    with b.session() as session:
        assert accounts.secret(session, b.app.state.secret_box, b.named("OpenAI").id) == GOOD_KEY


def test_the_owner_of_a_desktop_app_has_no_password_yet(scene: Scene) -> None:
    """Nobody was asked for one at the first start. It is chosen first, and then all of it works."""
    a = scene.a
    a.add("工作")
    with a.session() as session:
        session.get_one(User, a.owner_id).password_hash = ""
        for one in session.scalars(select(AuthSession)):
            one.method = DESKTOP
    scene.first()  # beginning needs none
    doors = (("POST", "/invitations", {}), ("PUT", "/secrets", {"on": True}), ("POST", "/recovery", {}))
    for method, path, more in doors:
        for typed in ("", OWNER["password"]):
            refused = a.refused(method, f"/sync{path}", json={**more, "my_password": typed})
            assert refused["code"] == "password_needed"
    chosen = {"email": "me@example.com", "new_password": OWNER["password"]}
    assert a.client.post("/api/auth/password", json=chosen).status_code == 204
    assert scene.let_in(scene.b)["state"] == "choose"
    assert a.sync("PUT", "/secrets", json={**PASSWORD, "on": True})["secrets"]
    assert codes.read_code(a.sync("POST", "/recovery", json=PASSWORD)["recovery_code"])


def test_beginning_again_instead_of_the_recovery_code(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.first()
    b.sync("POST", "/start", json={"link": scene.link()})
    assert scene.keeper.get("/api/vault").json()["computers"] == 2
    scene.let_in(b)
    assert scene.keeper.get("/api/vault").json()["computers"] == 2
    b.sync("POST", "/begin")
    scene.settle()
    assert b.names() == {"工作"}


def test_with_another_service_key_it_is_off(scene: Scene) -> None:
    a = scene.a
    scene.first()
    before = a.syncer.tools
    a.syncer.tools = replace(before, box=SecretBox(b"another service key altogether"))
    assert a.sync()["state"] == "off" and not a.exchange()
    a.syncer.tools = before
    assert a.sync()["state"] == "on"


# ---------------------------------------------------------------- what somebody has to decide


def test_questions_and_answers_on_the_page(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作", note="wichtig")
    b.add("工作")
    scene.both()
    a.delete("工作")
    a.exchange()
    b.exchange()
    [asked] = b.sync()["questions"]
    name = next(c["name"] for c in b.sync()["computers"] if not c["is_this"])
    assert (asked["name"], asked["where"], asked["computer"]) == ("工作", "there", name)
    assert (asked["signed_in"], asked["note"], asked["otp"]) == (True, True, False)
    assert abs(time.time() - _seconds(asked["since"])) < 600
    [waits] = b.call("GET", "/todo")
    assert (waits["kind"], waits["title"]["code"], waits["title"]["params"]) == (
        "sync",
        "todo_sync_there",
        {"count": 1},
    )
    assert b.sync("POST", "/answers", json={"ids": [asked["id"]], "keep": True})["questions"] == []
    scene.settle()
    assert a.names() == {"工作"}
    a.delete("工作")
    a.exchange()
    b.exchange()
    b.sync("POST", "/answers", json={"ids": [asked["id"]], "keep": False})
    assert b.names() == set()  # at once, without waiting for the server


def test_many_that_were_deleted_here(scene: Scene) -> None:
    a, b = scene.a, scene.b
    for n in range(8):
        a.add(f"k{n}")
    scene.both()
    a.delete(*(f"k{n}" for n in range(4)))
    scene.settle()
    asked = a.sync()["questions"]
    assert [w["title"]["code"] for w in a.call("GET", "/todo")] == ["todo_sync_here"]
    assert {q["where"] for q in asked} == {"here"} and [q["name"] for q in asked] == ["k0", "k1", "k2", "k3"]
    assert len(b.names()) == 8 and b.sync()["questions"] == []
    a.sync("POST", "/answers", json={"ids": [q["id"] for q in asked], "keep": True})
    scene.settle()
    assert len(a.names()) == 8


def _seconds(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


def test_two_values_and_a_choice(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作", note="alt")
    a.add_proxy("P")
    scene.both()
    for where, word in ((a, "von A"), (b, "von B")):
        where.change("工作", note=word)
        proxy = where.call("GET", "/proxies")[0]["id"]
        where.call("PATCH", f"/proxies/{proxy}", json={"password": f"proxy-password {word}"})
    a.exchange()
    scene.settle()
    conflicts = {c["field"]: c for c in a.sync()["conflicts"]}
    assert (conflicts["note"]["name"], conflicts["note"]["now"], conflicts["note"]["other"]) == (
        "工作",
        "von B",
        "von A",
    )
    assert [w["title"]["code"] for w in a.call("GET", "/todo")] == ["todo_sync_conflicts"]
    assert "proxy-password" not in json.dumps(conflicts) and conflicts["endpoint"]["other"].endswith("on A")
    a.sync("POST", "/choices", json={"id": conflicts["note"]["id"], "field": "note", "other": True})
    a.sync("POST", "/choices", json={"id": conflicts["endpoint"]["id"], "field": "endpoint", "other": False})
    assert a.named("工作").note == "von A"
    scene.settle()
    assert b.named("工作").note == "von A" and b.sync()["conflicts"] == [] == a.sync()["conflicts"]


# ---------------------------------------------------------------- one computer less


def test_a_removed_computer_gets_nothing_any_more(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    before, number = b.here, b.here.computer_id
    scene.wire.said.clear()
    a.sync("DELETE", f"/computers/{number}")
    a.exchange()
    a.change("工作", note="ohne B")
    a.exchange()
    label = boxes.read_label(unb64(scene.stored().box))
    assert label.epoch == 2 and set(label.given) == {a.here.computer_id} and before.keys.key is not None
    with pytest.raises(boxes.BoxRefused):
        boxes.open_box(label, Key(2, before.keys.key.secret))
    assert not b.exchange() and b.why == "sync_stranger" and b.sync()["state"] == "stopped"
    assert b.names() == {"工作"}  # what it has it keeps
    assert [c["is_this"] for c in a.sync()["computers"]] == [True]


@pytest.mark.parametrize("https", [True, False])
@pytest.mark.parametrize("way", ["link", "code"])
def test_a_removed_computer_may_come_back(scene: Scene, https: bool, way: str) -> None:
    """With the first link it is given, and without its old key, which opens nothing any more. Without HTTPS
    nobody can prove to it that it was removed, so it goes on asking; a new link counts all the same."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    a.sync("DELETE", f"/computers/{b.here.computer_id}")
    a.exchange()
    a.change("工作", note="ohne B")
    b.add("inzwischen auf B")
    assert a.exchange() and not b.exchange()
    if not https:
        here = b.here
        here.state, here.reason = "on", reason("join_stranger")
        b.keep(here)
    if way == "link":
        now = scene.let_in(b)
    else:
        now = b.sync("POST", "/start", json={"link": scene.link()})["sync"]
        assert now["state"] == "code"
        now = b.sync("POST", "/code", json={"code": scene.code})
    assert now["state"] == "choose" and now["meeting"] == {"here": 2, "there": 1, "both": 1}
    assert b.sync("POST", "/begin")["state"] == "on"
    scene.settle()
    assert a.names() == b.names() == {"工作", "inzwischen auf B"} and b.named("工作").note == "ohne B"
    assert len(a.sync()["computers"]) == 2


def test_one_that_was_away_while_the_key_was_changed_goes_on_with_a_new_link(scene: Scene) -> None:
    """The server has forgotten it, the others have not: the key of now is in the box for it."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    before = b.here
    with a.syncer.tools.changing(a.ws) as (_, here):  # somebody else was removed meanwhile
        here.kept.given = [*here.kept.given, uuid.uuid4()]
        here.kept.behind = True
    assert a.exchange() and boxes.read_label(unb64(scene.stored().box)).epoch == 2
    with scene.server.state.session_factory.begin() as session:
        session.execute(delete(SyncComputer).where(SyncComputer.id == before.computer_id))
    assert not b.exchange() and b.sync()["state"] == "stopped"
    b.add("inzwischen auf B")
    assert b.sync("POST", "/start", json={"link": scene.link()})["sync"]["state"] == "on"
    scene.settle()
    assert a.names() == b.names() == {"工作", "inzwischen auf B"}


def test_one_that_still_reaches_the_server_hears_that_it_is_out(scene: Scene) -> None:
    """The server did not do what it was told."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    scene.wire.evil = lambda path, body, honest: {} if path == "/remove" else honest(body)
    a.sync("DELETE", f"/computers/{b.here.computer_id}")
    a.exchange()
    assert not b.exchange() and (b.why, b.here.keys.secret) == ("sync_removed", "")


def test_removing_without_a_connection_is_made_up_for(scene: Scene) -> None:
    a, b = scene.a, scene.b
    scene.both()
    scene.wire.cut = True
    a.sync("DELETE", f"/computers/{b.here.computer_id}")
    assert not a.exchange() and a.here.kept.to_remove
    scene.wire.cut = False
    a.exchange()
    assert not a.here.kept.to_remove and boxes.read_label(unb64(scene.stored().box)).epoch == 2
    assert not b.exchange()


def test_whoever_leaves_is_missed_and_the_next_one_changes_the_key(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    assert b.sync("DELETE") == {"server_told": True}
    assert b.sync()["state"] == "off" and b.names() == {"工作"}
    assert not places._path(b.syncer.tools.folder, b.ws).exists()
    a.exchange()
    assert boxes.read_label(unb64(scene.stored().box)).epoch == 2 and len(a.sync()["computers"]) == 1
    assert a.sync("DELETE", "?erase=true") == {"server_told": True}
    assert scene.keeper.get("/api/vault").json()["size"] == 0


def test_the_box_goes_only_with_the_last_computer(scene: Scene) -> None:
    scene.both()
    assert scene.a.refused("DELETE", "/sync?erase=true")["code"] == "vault_not_last"
    assert scene.a.sync()["state"] == "on"


def test_leaving_without_a_connection(scene: Scene) -> None:
    scene.both()
    scene.wire.cut = True
    assert scene.b.sync("DELETE") == {"server_told": False} and scene.b.sync()["state"] == "off"


def test_the_third_one_follows_a_new_key(scene: Scene, tmp_path_factory: pytest.TempPathFactory) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    third = one_more_app(tmp_path_factory.mktemp("c"))
    with set_up(third) as (client, workspace):
        c = joined(third, client, workspace, httpx2.MockTransport(scene.wire.carry))
        scene.let_in(c, b)
        c.sync("POST", "/begin")
        scene.settle(a, b, c)
        a.sync("DELETE", f"/computers/{b.here.computer_id}")
        a.exchange()
        assert c.exchange() and c.here.keys.epoch == 2 and c.here.keys.key == a.here.keys.key
        c.change("工作", note="von C")
        scene.settle(c, a)
        assert a.named("工作").note == "von C" and not b.exchange()


# ---------------------------------------------------------------- never two under one number


def test_a_backup_that_was_put_back_here(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    old, number = a.here, a.here.computer_id
    a.change("工作", note="danach")
    scene.settle()
    with a.session() as session:  # the database as it was, and the folder as it is
        session.get_one(accounts.Account, a.named("工作").id).note = ""
    a.keep(old)
    scene.settle()
    now = a.here.computer_id
    assert now != number and a.named("工作").note == "danach"
    assert {c["id"] for c in b.sync()["computers"]} == {str(now), str(b.here.computer_id)}
    with scene.server.state.session_factory() as session:
        assert set(session.scalars(select(SyncComputer.id))) == {now, b.here.computer_id}


def test_a_folder_that_was_copied(scene: Scene) -> None:
    """The copy takes another number before it writes anything. The one it was copied from goes on."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    original, path = a.here, places._path(a.syncer.tools.folder, a.ws)
    content = path.read_text()
    path.rename(path.with_suffix(".away"))
    path.write_text(content)  # the same words in another file
    a.change("工作", note="von der Kopie")
    assert a.exchange() and a.here.computer_id != original.computer_id
    link = original.link(a.syncer.tools.transport)
    assert link.read(0)[0] == a.here.kept.number  # its token is as good as before
    b.exchange()
    assert {c["id"] for c in b.sync()["computers"]} >= {str(original.computer_id), str(a.here.computer_id)}
    path.with_suffix(".away").unlink()


def test_a_copied_disk_shows_in_the_box(scene: Scene) -> None:
    """The file is the same as well. Whoever comes second sees what it did not write."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    twin, path = a.here, places._path(a.syncer.tools.folder, a.ws)
    content = path.read_text()
    a.change("工作", note="die Kopie")
    scene.settle()  # the copy has written, under the number of both
    copy = a.here
    a.keep(twin)
    with open(path, "r+") as file:
        file.write(content)
        file.truncate()
    a.change("工作", color="6")
    assert a.exchange() and a.here.computer_id != twin.computer_id == copy.computer_id
    scene.settle()
    assert (b.named("工作").note, b.named("工作").color) == ("die Kopie", "6")


def test_a_copy_whose_number_is_gone_stops(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    b.sync("DELETE", f"/computers/{a.here.computer_id}")
    b.exchange()
    places._path(a.syncer.tools.folder, a.ws).unlink()
    assert not a.exchange() and a.why == "sync_copied" and a.sync()["state"] == "stopped"


def test_a_real_backup_on_another_computer(scene: Scene, tmp_path_factory: pytest.TempPathFactory) -> None:
    a, b = scene.a, scene.b
    b.add("工作")
    scene.both()
    place = tmp_path_factory.mktemp("restored")
    file = place / "b.tar.gz"
    backup.create(b.app.state.settings, file)
    folder = place / "data"
    settings = b.app.state.settings.model_copy(
        update={"data_dir": folder, "database_url": f"sqlite:///{folder / 'own.db'}"}
    )
    folder.mkdir()
    backup.restore(settings, file, replace=True)
    restored = create_app(settings)
    assert restored.state.engine.url.database == str(folder / "own.db")
    with TestClient(restored) as client:
        client.post("/api/auth/login", json={k: OWNER[k] for k in ("email", "password")})
        client.headers["x-csrf-token"] = client.cookies.get("tp_csrf") or ""
        c = joined(restored, client, b.workspace_id, httpx2.MockTransport(scene.wire.carry))
        assert c.here.computer_id == b.here.computer_id
        c.change("工作", note="von der Wiederherstellung")
        assert c.exchange() and c.here.computer_id != b.here.computer_id
        scene.settle(b, a, c)
        assert a.named("工作").note == b.named("工作").note == "von der Wiederherstellung"
        assert len(a.sync()["computers"]) == 3


# ---------------------------------------------------------------- a server that lost something


def test_the_server_was_put_back_and_does_not_know_us(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    with scene.server.state.session_factory.begin() as session:
        session.delete(session.get_one(SyncComputer, a.here.computer_id))
    a.change("工作", note="inzwischen")
    assert not a.exchange() and a.why == "sync_stranger"
    [stopped] = a.call("GET", "/todo")
    assert (stopped["title"]["code"], stopped["detail"]["code"]) == ("todo_sync_stopped", "sync_stranger")
    assert stopped["card"]["name"] and stopped["card"]["line"]["code"] == "line_sync_stopped"
    started = a.sync("POST", "/start", json={"link": scene.link()})
    assert started["recovery_code"] is None and started["sync"]["state"] == "on"  # it still has the key
    scene.settle()
    assert b.named("工作").note == "inzwischen" and len(b.sync()["computers"]) == 2


def test_the_server_lost_the_box(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    with scene.server.state.session_factory.begin() as session:
        session.delete(session.scalars(select(SyncVault)).one())
    b.change("工作", note="noch da")
    scene.settle(b, a)
    assert a.named("工作").note == "noch da"


# ---------------------------------------------------------------- a server that means harm


def test_an_old_box_again(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    old = scene.stored()
    a.change("工作", note="neu")
    b.add("noch eins")
    scene.settle()
    newest = a.here.kept.number
    scene.put(unb64(old.box), old.number)
    assert a.exchange() and a.named("工作").note == "neu" and a.names() == {"工作", "noch eins"}
    assert boxes.read_label(unb64(scene.stored().box)).number > newest  # and the server has the new one again
    scene.settle()
    lies = {"number": newest + 40, "box": old.box}
    scene.wire.evil = lambda path, body, honest: lies if path == "/read" else honest(body)
    assert not a.exchange() and a.why == "sync_server_old"
    scene.wire.evil = None
    scene.settle()
    assert a.why is None
    assert a.names() == {"工作", "noch eins"} and a.named("工作").note == "neu"


def test_a_box_from_before_a_removal_is_not_even_looked_at(scene: Scene) -> None:
    """The removed computer has that key, and may have written it together with the server."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    out = b.here
    a.sync("DELETE", f"/computers/{out.computer_id}")
    a.exchange()
    book, (vault, key) = out.kept.book, out.keys.both
    for id, _ in list(book.living("account")):
        book.records[id].put("name", "untergeschoben", "7" * 24)
    forged = boxes.pack(
        book.dump(), vault=vault, number=a.here.kept.number + 1, key=key,
        computers={c.id: c.public for c in people.computers(book).values()},
        recovery=people.recovery_of(book), earlier={},
    )  # fmt: skip
    scene.put(forged, a.here.kept.number + 1)
    assert a.exchange() and a.names() == {"工作"}
    label = boxes.read_label(unb64(scene.stored().box))
    assert label.epoch == 2 and out.computer_id not in label.given


def test_a_box_that_is_kept_back_shows(scene: Scene) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    wrote = {c["id"]: c["wrote_at"] for c in a.sync()["computers"]}
    held = scene.stored()
    b.change("工作", note="sieht A nicht")
    b.exchange()

    def silent(path: str, body: dict[str, Any], honest: Any) -> Any:
        if path != "/read":
            return honest(body)
        return {"number": held.number, "box": None if body["known"] == held.number else held.box}

    scene.wire.evil = silent
    assert a.exchange() and a.why is None  # it cannot know
    of_b = str(b.here.computer_id)
    assert {c["id"]: c["wrote_at"] for c in a.sync()["computers"]}[of_b] == wrote[of_b]  # but it can be seen


@pytest.mark.parametrize("place", ["magic", "label", "content"])
def test_a_damaged_box_is_replaced(scene: Scene, place: str) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    b.change("工作", note="nur im Kasten")
    b.exchange()
    broken = bytearray(unb64(scene.stored().box))
    broken[{"magic": 3, "label": 200, "content": -5}[place]] ^= 1
    scene.put(bytes(broken))
    a.exchange()
    scene.settle(b, a)  # what B had written there it writes again
    assert a.shown() == b.shown() and a.named("工作").note == "nur im Kasten"


def test_a_key_of_the_servers_own(scene: Scene) -> None:
    a = scene.a
    a.add("工作", note="geheim-wort")
    scene.both()
    here = a.here
    vault, _ = here.keys.both
    theirs = Key.new(2)
    for proofs in ({}, {1: Key.new().successor}):
        forged = boxes.pack(
            here.kept.book.dump(), vault=vault, number=here.kept.number + 1, key=theirs,
            computers={here.computer_id: unb64(here.keys.public)},
            recovery=people.recovery_of(here.kept.book), earlier=proofs,
        )  # fmt: skip
        scene.put(forged, here.kept.number + 1)
        a.change("工作", note=f"geheim-wort {len(proofs)}")
        assert not a.exchange() and a.why == "sync_key_unproven"
        assert a.here.keys.epoch == 1 and unb64(scene.stored().box) == forged  # nothing went to it


def test_a_box_of_somebody_else(scene: Scene) -> None:
    a = scene.a
    a.add("工作")
    scene.both()
    pair = boxes.new_pair()
    other = boxes.pack(
        b"{}", vault=uuid.uuid4(), number=99, key=Key.new(), computers={}, recovery=pair[1], earlier={}
    )
    scene.put(other, 99)
    assert not a.exchange() and (a.why, a.sync()["state"]) == ("sync_other_vault", "stopped")
    assert unb64(scene.stored().box) == other and a.names() == {"工作"}


def test_there_is_no_box_says_the_server(scene: Scene) -> None:
    """A computer that comes from the server's page then begins a list of its own. Nobody else can read it,
    and the two notice as soon as they meet."""
    a, b = scene.a, scene.b
    a.add("工作")
    scene.first()
    kept = scene.stored()
    with scene.server.state.session_factory.begin() as session:
        session.delete(session.scalars(select(SyncVault)).one())
    assert b.sync("POST", "/start", json={"link": scene.link()})["recovery_code"]
    assert not a.exchange() and a.why == "sync_other_vault"
    assert a.names() == {"工作"} and b.names() == set() and kept.size > 0


@pytest.mark.parametrize("which", ["question", "answer", "box"])
def test_somebody_in_the_middle_when_a_computer_is_let_in(scene: Scene, which: str) -> None:
    """The server knows the fingerprint of the code and passes on every letter."""
    a, b = scene.a, scene.b
    a.add("工作", note="geheim-wort")
    scene.first()
    _, public = boxes.new_pair()
    own = starting._seal(
        "WRONGCODE2345678",
        starting.ASK,
        starting._Question(computer=uuid.uuid4(), public=b64(public), name="x"),
    )

    def forged_box(body: dict[str, Any], honest: Any) -> Any:
        said = honest(body)
        given = boxes.read_label(unb64(said.json()["box"])) if said.json().get("box") else None
        if given is None or len(given.given) < 2:
            return said
        here = b_public()
        box = boxes.pack(
            b"{}",
            vault=given.vault,
            number=given.number,
            key=Key.new(),
            computers=here,
            recovery=public,
            earlier={},
        )
        return {"number": given.number, "box": b64(box)}

    def b_public() -> dict[uuid.UUID, bytes]:
        return {c.id: c.public for c in people.computers(a.here.kept.book).values()}

    def evil(path: str, body: dict[str, Any], honest: Any) -> Any:
        if which == "question" and path == "/ask" and body.get("text"):
            body = {"text": own}
        if which == "answer" and path == "/answer" and body.get("text"):
            body = {**body, "text": own}
        if which == "box" and path == "/read" and body["known"] == 0:
            return forged_box(body, honest)
        return honest(body)

    scene.wire.evil = evil
    invitation = a.sync("POST", "/invitations", status=201, json=PASSWORD)
    done, codes_seen = threading.Event(), set[str]()

    def show() -> None:
        while not done.wait(0.05):
            answer = a.client.get(f"/api/workspaces/{a.workspace_id}/sync/invitations/{invitation['id']}")
            codes_seen.add(answer.json().get("error", {}).get("code", "fine"))

    thread = threading.Thread(target=show, daemon=True)
    thread.start()
    before, starting.PATIENCE = starting.PATIENCE, 1.5
    try:
        refused = b.refused("POST", "/sync/start", json={"link": invitation["link"]})
    finally:
        starting.PATIENCE = before
        done.set()
        thread.join(10)
    assert refused["code"] == ("sync_no_answer" if which == "question" else "sync_link_deceived")
    assert which != "question" or "sync_link_deceived" in codes_seen
    assert b.sync()["state"] == "off" and b.names() == set()
    if which == "question":
        assert public not in {c.public for c in people.computers(a.here.kept.book).values()}


def test_numbers_that_would_use_them_up(scene: Scene) -> None:
    a = scene.a
    a.add("工作")
    scene.both()
    number, wrote = a.here.kept.number, []
    box = scene.stored().box

    def far(path: str, body: dict[str, Any], honest: Any) -> Any:
        if path == "/write":
            wrote.append(body["number"])
        return {"number": 2**52 - 1, "box": box} if path == "/read" else honest(body)

    scene.wire.evil = far
    a.change("工作", note="x")
    assert not a.exchange() and a.why == "server_wrong" and not wrote and a.here.kept.number == number


@pytest.mark.parametrize(
    "said", [{}, {"number": "x"}, {"number": 3, "box": "%%"}, {"number": 3, "box": "AAAA"}, []]
)
def test_nonsense(scene: Scene, said: Any) -> None:
    a = scene.a
    a.add("工作")
    scene.both()
    scene.wire.evil = lambda path, body, honest: _Said(said) if path == "/read" else honest(body)
    a.exchange()
    assert a.names() == {"工作"} and a.sync()["state"] == "on"
    scene.wire.evil = None
    scene.settle()


class _Said:
    status_code = 200

    def __init__(self, what: Any) -> None:
        self.content = json.dumps(what).encode()


# ---------------------------------------------------------------- what does not go out


def test_a_list_that_nobody_could_read_is_not_sent(scene: Scene, monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = scene.a, scene.b
    a.add("工作")
    scene.both()
    before = scene.stored()
    monkeypatch.setattr("thingprism.integrations.sync.boxes.MAX_BOX", 1000)
    a.change("工作", note="zu viel")
    assert not a.exchange() and a.why == "sync_too_large"
    assert scene.stored().box == before.box and a.sync()["state"] == "on"
    monkeypatch.undo()
    scene.settle()
    assert b.named("工作").note == "zu viel"


# ---------------------------------------------------------------- by itself, over a real connection


def test_it_goes_by_itself(
    app: FastAPI, client: TestClient, workspace_id: str, apps: dict[str, FastAPI]
) -> None:
    """Without HTTPS, in one's own network: with threads, and nobody who says when."""
    with (
        set_up(apps["b"]) as (there, workspace),
        set_up(apps["server"]) as (keeper, _),
        served(apps["server"]) as port,
    ):
        apps["server"].state.join_limit.reset()
        apps["server"].state.vault_writes = apps["server"].state.vault_tries = _Unlimited()
        made = []
        for one, browser, id in ((app, client, workspace_id), (apps["b"], there, workspace)):
            one.state.outbound = Outbound(transport=httpx2.MockTransport(lambda _: httpx2.Response(500)))
            one.state.syncer.stop()
            one.state.syncer = Syncer(
                replace(one.state.syncer.tools, transport=None),
                quiet=0.05,
                at_most=0.5,
                again=0.2,
                wait_seconds=5,
            )
            made.append(Joined(one, browser, id, syncer=one.state.syncer))
        a, b = made
        scene = Scene(a, b, apps["server"], keeper, Wire(apps["server"]))
        code = joining.read_link(keeper.post("/api/vault/links").json()["link"]).code
        a.add("工作")
        a.sync(
            "POST", "/start", json={"link": joining.JoinLink(f"http://127.0.0.1:{port}", code, sync=True).app}
        )
        scene.let_in(b)
        b.sync("POST", "/begin")
        try:
            for one in made:
                one.syncer.start()
            a.change("工作", note="von A")
            wait_until(lambda: b.named("工作").note == "von A", 30)
            b.add("von B")
            wait_until(lambda: a.names() == {"工作", "von B"}, 30)
            wait_until(lambda: not a.sync()["waiting"] and not b.sync()["waiting"], 30)
        finally:
            for one in made:
                one.syncer.stop()


# ---------------------------------------------------------------- who may, and where


def test_it_is_for_the_owner_on_their_own_computer(scene: Scene) -> None:
    a = scene.a
    add_member(a.app, a.workspace_id, "ann@example.com", "admin")
    ann = TestClient(a.app)
    login_as(ann, "ann@example.com")
    assert a.refused("GET", "/sync", client=ann)["status"] == 403
    before, a.app.state.syncer = a.app.state.syncer, None
    try:
        assert a.refused("GET", "/sync")["code"] == "sync_is_server"
    finally:
        a.app.state.syncer = before
    assert a.refused("POST", "/sync/invitations", json=PASSWORD)["code"] == "sync_not_on"
    link = joining.JoinLink(SERVER, joining.new_code())
    assert a.refused("POST", "/sync/look", json={"link": link.page})["code"] == "sync_wrong_link"
    far = joining.JoinLink("http://203.0.113.7", joining.new_code(), sync=True)
    assert a.refused("POST", "/sync/look", json={"link": far.page})["code"] == "join_needs_https"


SOMETHING = str(uuid.uuid4())


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("DELETE", f"/sync/computers/{SOMETHING}", None),
        ("PUT", "/sync/secrets", {**PASSWORD, "on": True}),
        ("POST", "/sync/recovery", PASSWORD),
        ("POST", "/sync/recovery/saved", None),
        ("POST", "/sync/answers", {"ids": [SOMETHING], "keep": True}),
        ("POST", "/sync/choices", {"id": SOMETHING, "field": "note", "other": True}),
        ("POST", "/sync/code", {"code": "2345-6789-ABCD-EFGH-JKMN-PQRS-TVWX"}),
        ("POST", "/sync/begin", None),
        ("POST", "/sync/invitations", PASSWORD),
    ],
)
def test_the_page_of_another_window_is_still_open(
    scene: Scene, method: str, path: str, body: dict[str, Any] | None
) -> None:
    """Somebody has switched it off in one window, and presses something in the other."""
    answer = scene.a.refused(method, path, json=body)
    assert (answer["status"], answer["code"]) == (409, "sync_not_on")


# ---------------------------------------------------------------- nothing of it is told


def test_nothing_of_it_is_in_a_log_or_on_the_server(scene: Scene, caplog: pytest.LogCaptureFixture) -> None:
    """After everything a person can do: the box, the codes, the tokens, the keys and the list are in no
    log, no trace, no answer of an error and not in the diagnostics package, and the server has none."""
    caplog.set_level("DEBUG")
    a, b = scene.a, scene.b
    a.add(
        "Konto-Eins",
        note="geheime-notiz",
        tags=["geheimes-schild"],
        proxy_id=uuid.UUID(a.add_proxy("geheimer-weg")),
    )
    a.add_key("Konto-Zwei")
    a.call("PUT", f"/accounts/{a.named('Konto-Eins').id}/otp", json={"secret": OTP})
    first = scene.link()
    scene.code = a.sync("POST", "/start", json={"link": first})["recovery_code"]
    seen: list[str] = []
    invite = starting.invite

    def remember(*args: Any) -> Any:
        made = invite(*args)
        seen.append(made.link.code)
        return made

    starting.invite = remember
    try:
        scene.let_in(b)
    finally:
        starting.invite = invite
    b.sync("POST", "/begin")
    a.sync("PUT", "/secrets", json={**PASSWORD, "on": True})
    scene.settle()
    keys = [a.here.keys, b.here.keys]
    b.refused("POST", "/sync/code", json={"code": scene.code})
    newer = a.sync("POST", "/recovery", json=PASSWORD)["recovery_code"]
    a.change("Konto-Eins", note="andere-notiz")
    broken = bytearray(unb64(scene.stored().box))
    broken[-5] ^= 1
    scene.put(bytes(broken))
    scene.settle()
    scene.wire.cut = True
    a.exchange()
    scene.wire.cut = False
    a.sync("DELETE", f"/computers/{b.here.computer_id}")
    a.exchange()
    b.exchange()
    keys += [a.here.keys, b.here.keys]
    b.sync("DELETE")

    code = joining.read_link(first).code
    all_codes = [scene.code, newer, code, *seen]
    secrets = {
        *all_codes,
        *(c.replace("-", "") for c in all_codes),
        *(joining.written(c) for c in (code, *seen)),
    }
    for one in keys:
        secrets |= {one.token, one.private, one.secret} - {""}
        secrets |= {unb64(one.secret).hex(), unb64(one.private).hex()} - {""}
    words = {"geheime-notiz", "andere-notiz", "geheimes-schild", "proxy-secret-1", GOOD_KEY, OTP}
    assert len(secrets) > 12

    told = [caplog.text]
    for one in (a, b):
        one.app.state.log_keeper.flush()
        with one.app.state.session_factory() as session:
            told += [
                str({c.name: getattr(e, c.name) for c in LogEventRow.__table__.columns})
                for e in session.scalars(select(LogEventRow))
            ]
        told += [p.read_text(errors="replace") for p in (one.app.state.settings.data_dir / "logs").glob("*")]
        told.append(_package(one))
    everything = "\n".join(told)
    assert "sync." in everything and len(everything) > 5000
    assert [s for s in secrets | words if s in everything] == []

    with scene.server.state.engine.connect() as conn:
        rows = [str(tuple(r)) for t in Base.metadata.sorted_tables for r in conn.execute(select(t))]
    kept = "\n".join(rows)
    names = {"Konto-Eins", "Konto-Zwei", "geheimer-weg", "sg.example.com"}
    assert [
        s for s in secrets | words | names if s in kept or s in "\n".join(t for _, t in scene.wire.said)
    ] == []
    assert not {b64(s.encode())[:-3] for s in words if b64(s.encode())[:-3] in kept}


def _package(one: Joined) -> str:
    """Every file of the diagnostics package, as it is saved."""
    answer = one.client.get(f"/api/workspaces/{one.workspace_id}/diagnostics")
    assert answer.status_code == 200, answer.text
    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        return "\n".join(archive.read(name).decode(errors="replace") for name in archive.namelist())
