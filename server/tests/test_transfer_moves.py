"""Taking a sign-in along (modules/transfer/moving.py), from one computer to another, with fake official
tools and this server in between. The server must never have anything to open a sign-in with."""

import base64
import contextlib
import json
import os
import threading
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations import bundle
from thingprism.integrations.bundle import Cost
from thingprism.models import Base
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.models import User
from thingprism.modules.sharing.models import SeatPlan, Share
from thingprism.modules.transfer import moving
from thingprism.modules.transfer.models import SignInMove, SignInMoveItem
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.runner.host import Host
from thingprism.runner.protocol import AccountSpec, Command, CommandResult, Kind

from .computer import Computer, wait_until
from .conftest import OWNER, add_member, login_as, login_owner
from .fake_tools import SECRET
from .hub import OTHER_TOOL, TOOL, Hub
from .hub import Computer as Shown

PASSWORD = "correct horse"
WHO = "me@example.com"


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bundle, "Cost", lambda *a: Cost(*a) if a else Cost(1024, 1, 1))


class Machine:
    """A computer as the server knows it, together with the program that runs on it."""

    def __init__(self, hub: Hub, root: Path, name: str, **more: Any) -> None:
        self.hub = hub
        self.real = Computer(root)
        self.shown: Shown = hub.computer(name, **more)
        self.host = Host(self.real.profiles, machine=self.real.machine, supervisor=self.real.supervisor)
        self.asked: list[str] = []
        self.off = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def _work(self) -> None:
        while not self._stop.wait(0.03):
            if self.off.is_set():
                continue
            for command in self.shown.commands():
                self.asked.append(command.kind)
                self.host.handle(command, self._reply(command))

    def _reply(self, command: Command) -> Any:
        def reply(result: dict[str, Any], *, final: bool = True, ok: bool = True, reason: Any = None) -> None:
            answer = CommandResult(id=command.id, final=final, ok=ok, result=result, reason=reason)
            with self.hub.session() as session:
                devices.answer(session, self.shown.id, answer)

        return reply

    def account(self, name: str = "海外", **more: Any) -> uuid.UUID:
        """An account that was signed in here by its official program."""
        account_id = self.hub.account(name, computer=self.shown, email=WHO, **more)
        done = self.real.sign_in(AccountSpec(id=account_id, provider=TOOL), WHO)
        assert done.identity is not None
        self.real.profiles.remember_identity(self.folder(account_id), done.identity)
        with self.hub.session() as session:
            session.get_one(Account, account_id).identity_key = done.identity.key
        return account_id

    def folder(self, account_id: uuid.UUID | str) -> Path:
        folder = self.real.homes(AccountSpec(id=uuid.UUID(str(account_id)), provider=TOOL)).account
        assert folder is not None
        return folder

    def signed_in(self, account_id: uuid.UUID | str) -> bool:
        return (self.folder(account_id) / "auth.json").exists()

    def holds_a_sign_in(self) -> bool:
        """Asked while the computer deletes it: what goes between being found and being read is gone."""
        for path in self.real.profiles.root.rglob("*"):
            with contextlib.suppress(FileNotFoundError):
                if path.is_file() and not path.is_symlink() and SECRET.encode() in path.read_bytes():
                    return True
        return False

    def close(self) -> None:
        self._stop.set()
        self._thread.join(5)
        self.real.close()


@pytest.fixture
def old(hub: Hub, tmp_path: Path) -> Iterator[Machine]:
    machine = Machine(hub, tmp_path / "old", "家里的 Mac mini")
    yield machine
    machine.close()


@pytest.fixture
def new(hub: Hub, tmp_path: Path) -> Iterator[Machine]:
    with hub.session() as session:
        person = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
    machine = Machine(hub, tmp_path / "new", "公司的 MacBook", embedded=False, owner_id=person)
    yield machine
    machine.close()


@pytest.fixture
def me(hub: Hub) -> uuid.UUID:
    with hub.session() as session:
        return session.scalars(select(User.id)).one()


def begin(hub: Hub, *ids: Any) -> dict[str, Any]:
    body = {"ids": [str(i) for i in ids], "password": PASSWORD, "my_password": OWNER["password"]}
    return hub.call("POST", "/transfer/moves", status=201, json=body)


def now(hub: Hub, move: dict[str, Any]) -> dict[str, Any]:
    return hub.call("GET", f"/transfer/moves/{move['id']}")


def packed(hub: Hub, *ids: Any) -> dict[str, Any]:
    move = begin(hub, *ids)
    wait_until(lambda: now(hub, move)["state"] != "packing")
    return now(hub, move)


def fetch(hub: Hub, move: dict[str, Any]) -> str:
    return base64.b64encode(hub.call("POST", f"/transfer/moves/{move['id']}/file").content).decode()


def bring(hub: Hub, file: str, machine: Machine) -> dict[str, Any]:
    chosen = [{"key": "a1", "if_here": "both"}]
    body = {"file": file, "password": PASSWORD, "accounts": chosen, "device_id": str(machine.shown.id)}
    return hub.call("POST", "/transfer/import", json=body)


def signs(hub: Hub, file: str) -> list[str]:
    """What the file says about the sign-in of each account."""
    preview = hub.call("POST", "/transfer/preview", json={"file": file, "password": PASSWORD})
    return [a["logins"][0]["sign_in"] for a in preview["accounts"]]


def account(hub: Hub, account_id: Any) -> dict[str, Any]:
    return hub.call("GET", f"/accounts/{account_id}")


def all_that_is_kept(hub: Hub) -> str:
    """The whole database, with what this server can open opened."""
    out: list[str] = []
    box = hub.app.state.secret_box
    with hub.session() as session:
        for table in Base.metadata.sorted_tables:
            out += [str(tuple(row)) for row in session.execute(select(table))]
        for command in session.scalars(select(DeviceCommand)):
            if command.payload_sealed:
                out.append(box.open(command.payload_sealed, context=f"device-command:{command.id}"))
    return "\n".join(out)


# ---------------------------------------------------------------- the whole way


def test_a_sign_in_moves(hub: Hub, old: Machine, new: Machine) -> None:
    source = old.account()
    move = packed(hub, source)
    assert (move["state"], [i["state"] for i in move["items"]]) == ("ready", ["packed"])
    assert not old.signed_in(source), "set aside before anything was sealed"
    packed_one = account(hub, source)["status_reason"]
    assert packed_one["code"] == "moving_away", "set aside, though the file has not left yet"

    file = fetch(hub, move)
    here = account(hub, source)
    assert (here["status"], here["status_reason"]["code"]) == ("needs_login", "signed_in_elsewhere")
    assert signs(hub, file) == ["carried"]

    done = bring(hub, file, new)
    [target] = done["arriving"]
    assert done["to_sign_in"] == []
    wait_until(lambda: account(hub, target)["status"] == "ok")
    assert new.signed_in(target) and account(hub, target)["email"] == WHO

    assert hub.call("POST", f"/transfer/moves/{move['id']}/arrived")["state"] == "arrived"
    wait_until(lambda: not old.holds_a_sign_in())
    assert new.holds_a_sign_in()
    assert hub.call("GET", "/transfer/moves") == []
    events = hub.call("GET", "/audit")["items"]
    actions = [e["action"] for e in events]
    assert {"account.moved", "account.exported", "account.signed_in"} <= set(actions)
    assert "account.login_lost" not in actions, "nothing was lost, and nobody is warned"
    [exported] = [e for e in events if e["action"] == "account.exported"]
    assert exported["details"]["sign_ins"] == ["海外"]


def test_this_server_can_open_nothing(hub: Hub, old: Machine, new: Machine, caplog: Any) -> None:
    """Whatever is kept at any moment of the way: no sign-in, no key for one, no password."""
    source = old.account()
    old.off.set()
    move = begin(hub, source)
    kept = [all_that_is_kept(hub)]
    old.off.clear()
    wait_until(lambda: now(hub, move)["state"] == "ready")
    kept.append(all_that_is_kept(hub))
    file = fetch(hub, move)
    content = json.loads(bundle.read(base64.b64decode(file), PASSWORD).content)
    private = content["accounts"][0]["logins"][0]["sign_in"]["private"]

    held = threading.Event()
    unpack = new.host._doing[Kind.SIGN_IN_UNPACK]
    new.host._doing[Kind.SIGN_IN_UNPACK] = lambda command, reply: (held.wait(10), unpack(command, reply))[1]
    done = bring(hub, file, new)
    waiting = all_that_is_kept(hub)
    assert '"sealed"' in waiting, "the command that takes it in is among what was looked at"
    kept.append(waiting)
    held.set()
    wait_until(lambda: account(hub, done["arriving"][0])["status"] == "ok")
    hub.call("POST", f"/transfer/moves/{move['id']}/arrived")
    kept.append(all_that_is_kept(hub))
    hub.app.state.log_keeper.flush()
    kept.append(json.dumps(hub.call("GET", "/logs?limit=200"), ensure_ascii=False))
    kept.append(caplog.text)
    for text in kept:
        for secret in (SECRET, private, PASSWORD, OWNER["password"]):
            assert secret not in text
    with hub.session() as session:
        assert [i.sealed for i in session.scalars(select(SignInMoveItem))] == [""]
        assert [m.locked for m in session.scalars(select(SignInMove))] == [""]


# ---------------------------------------------------------------- not so far, or not at all


def test_given_up_before_it_left(hub: Hub, old: Machine) -> None:
    source = old.account()
    move = packed(hub, source)
    assert move["may_come_back"] is True
    # Reloading the page must not leave it looking as if nothing were going on.
    here = account(hub, source)
    assert (here["status"], here["status_reason"]["code"]) == ("needs_login", "moving_away")
    [todo] = hub.call("GET", "/todo")
    assert (todo["title"]["code"], todo["action"]) == ("todo_moving", "finish_move")
    assert todo["refs"]["move_id"] == move["id"]
    assert hub.call("POST", f"/transfer/moves/{move['id']}/back")["state"] == "back"
    wait_until(lambda: account(hub, source)["status"] == "ok")
    assert old.signed_in(source) and hub.call("GET", "/todo") == []
    assert hub.refused("POST", f"/transfer/moves/{move['id']}/file")["code"] == "move_not_ready"


def test_given_up_while_the_computer_was_still_at_it(hub: Hub, old: Machine) -> None:
    """The computer hears of both at once and may do them in any order: it is told once more at the end."""
    source = old.account()
    old.off.set()
    move = begin(hub, source)
    hub.call("POST", f"/transfer/moves/{move['id']}/back")
    old.off.clear()
    wait_until(lambda: old.asked.count("sign_in_back") >= 2)
    wait_until(lambda: old.signed_in(source))


def test_a_lost_file_can_be_fetched_again_and_comes_back_only_when_it_is_too_old(
    hub: Hub, old: Machine
) -> None:
    source = old.account()
    move = packed(hub, source)
    assert fetch(hub, move) == fetch(hub, move)
    refused = hub.refused("POST", f"/transfer/moves/{move['id']}/back")
    assert refused["code"] == "move_still_usable", "it could be taken in over there, too"
    with hub.session() as session:
        session.get_one(SignInMove, uuid.UUID(move["id"])).use_until = utcnow() - timedelta(seconds=1)
    assert hub.call("GET", "/transfer/moves")[0]["may_come_back"] is True
    assert hub.refused("POST", f"/transfer/moves/{move['id']}/file")["code"] == "move_not_ready"
    hub.call("POST", f"/transfer/moves/{move['id']}/back")
    wait_until(lambda: account(hub, source)["status"] == "ok")
    assert old.signed_in(source)


def test_it_is_back_when_its_computer_says_so(hub: Hub, old: Machine) -> None:
    """The computer is off when somebody decides, and stays off for longer than a move is remembered."""
    source = old.account()
    move = packed(hub, source)
    old.off.set()  # a moment ago: by when it was last seen it still counts as connected
    done = hub.call("POST", f"/transfer/moves/{move['id']}/back")
    assert (done["state"], done["waiting"]) == ("back", True)
    here = account(hub, source)
    assert (here["status"], here["status_reason"]["code"]) == ("needs_login", "moving_back")
    assert hub.call("GET", "/todo") == [], "nothing is left to decide"
    with hub.session() as session:
        moving.tidy(session, utcnow() + timedelta(days=90))
    old.off.clear()
    wait_until(lambda: account(hub, source)["status"] == "ok")
    assert old.signed_in(source) and now(hub, move)["waiting"] is False
    with hub.session() as session:
        moving.tidy(session, utcnow() + timedelta(days=90))
    assert hub.refused("GET", f"/transfer/moves/{move['id']}")["code"] == "move_gone"


@pytest.mark.parametrize("how", ["back", "arrived"])
def test_nothing_is_said_before_the_computer_has_answered(
    hub: Hub, old: Machine, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when it does not answer for so long that the command is given up: it is asked again."""
    heard: list[tuple[str, Any]] = []
    source = old.account()
    move = packed(hub, source)
    if how == "arrived":
        fetch(hub, move)
    old.off.set()
    assert hub.call("POST", f"/transfer/moves/{move['id']}/{how}")["waiting"] is True
    for weeks in (9, 18):
        with hub.session() as session:
            devices.sweep(session, utcnow() + timedelta(weeks=weeks))
        with hub.session() as session:
            moving.tidy(session, utcnow() + timedelta(weeks=weeks))
        assert now(hub, move)["waiting"] is True and old.holds_a_sign_in()

    send = live.channel.send
    monkeypatch.setattr(
        live.channel, "send", lambda told: (heard.append((told.event.kind, told)), send(told))[1]
    )
    old.off.clear()
    wait_until(lambda: now(hub, move)["waiting"] is False)
    assert old.signed_in(source) is (how == "back") and old.holds_a_sign_in() is (how == "back")
    told = [t for _, t in heard if isinstance(t.event, live.Changed) and t.event.what == "moves"]
    with hub.session() as session:
        me = session.scalars(select(User.id)).one()
    assert told and all(t.user_id == me and str(t.event.id) == move["id"] for t in told), "nobody else hears"


def test_too_late_it_is_signed_in_by_hand(
    hub: Hub, old: Machine, new: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(moving, "USE_FOR", timedelta(seconds=3))
    move = packed(hub, old.account())
    file = fetch(hub, move)
    assert signs(hub, file) == ["carried"]
    wait_until(lambda: now(hub, move)["may_come_back"])
    assert signs(hub, file) == ["needed"]
    done = bring(hub, file, new)
    assert done["arriving"] == [] and len(done["to_sign_in"]) == 1
    assert not new.holds_a_sign_in()


def test_what_nobody_goes_on_with(hub: Hub, old: Machine) -> None:
    first, second = old.account("一"), old.account("二")
    waiting, away = packed(hub, first), packed(hub, second)
    fetch(hub, away)

    def later(**time: int) -> list[str]:
        with hub.session() as session:
            moving.tidy(session, utcnow() + timedelta(**time))
        return [now(hub, m)["state"] for m in (waiting, away)]

    assert later(minutes=30) == ["ready", "away"]
    assert later(hours=2) == ["back", "away"]
    wait_until(lambda: account(hub, first)["status"] == "ok")
    assert old.signed_in(first) and account(hub, second)["status"] == "needs_login"
    assert later(days=8) == ["back", "away"]
    with hub.session() as session:
        moving.tidy(session, utcnow() + timedelta(days=400))
    assert now(hub, away)["state"] == "away", "nobody said that it arrived: nothing is deleted"
    assert not old.signed_in(second) and old.holds_a_sign_in()
    with hub.session() as session:
        session.get_one(SignInMove, uuid.UUID(away["id"])).use_until = utcnow() - timedelta(days=30)
    [todo] = hub.call("GET", "/todo")
    assert todo["detail"]["code"] == "todo_moved_back" and todo["refs"]["move_id"] == away["id"]
    hub.call("POST", f"/transfer/moves/{away['id']}/back")
    wait_until(lambda: old.signed_in(second))


def test_a_move_of_accounts_that_are_gone_is_over(hub: Hub, old: Machine) -> None:
    source = old.account()
    move = packed(hub, source)
    fetch(hub, move)
    hub.call("DELETE", f"/accounts/{source}", status=204)
    with hub.session() as session:
        moving.tidy(session, utcnow())
    assert now(hub, move)["state"] == "arrived" and hub.call("GET", "/todo") == []


# ---------------------------------------------------------------- in one place only


def test_a_sign_in_is_taken_in_once(hub: Hub, old: Machine, new: Machine, tmp_path: Path) -> None:
    move = packed(hub, old.account())
    file = fetch(hub, move)
    new.real.tools.set(signed_out=True)
    [target] = bring(hub, file, new)["arriving"]
    assert signs(hub, file) == ["used"], "on its way to that computer"
    wait_until(lambda: account(hub, target)["status_reason"]["code"] == "move_not_accepted")
    assert signs(hub, file) == ["carried"], "it did not arrive: nothing is lost, and it may be tried again"

    new.real.tools.set(signed_out=False)
    [target] = bring(hub, file, new)["arriving"]
    wait_until(lambda: account(hub, target)["status"] == "ok")
    assert signs(hub, file) == ["used"]
    third = Machine(hub, tmp_path / "third", "第三台", embedded=False)
    try:
        done = bring(hub, file, third)
        assert done["arriving"] == []
        [by_hand] = done["to_sign_in"]
        assert account(hub, by_hand)["status_reason"]["code"] == "sign_in_used"
        assert not third.holds_a_sign_in()
    finally:
        third.close()
    assert now(hub, move)["items"][0]["taken"] is True
    assert hub.call("GET", "/todo")[0]["detail"]["code"] == "todo_moved_works"


def test_what_works_over_there_does_not_come_back(hub: Hub, old: Machine, new: Machine) -> None:
    """Of two, one was brought to another computer. When the file is too old, only the other returns."""
    first, second = old.account("用上了"), old.account("没用上")
    move = packed(hub, first, second)
    [target] = bring(hub, fetch(hub, move), new)["arriving"]
    wait_until(lambda: account(hub, target)["status"] == "ok")
    with hub.session() as session:
        session.get_one(SignInMove, uuid.UUID(move["id"])).use_until = utcnow() - timedelta(minutes=1)
    hub.call("POST", f"/transfer/moves/{move['id']}/back")
    wait_until(lambda: old.signed_in(second))
    wait_until(lambda: not (old.folder(first) / ".tp" / "moving").exists())
    assert not old.signed_in(first) and new.holds_a_sign_in()
    wait_until(lambda: account(hub, second)["status"] == "ok")
    assert account(hub, first)["status"] == "needs_login"


@pytest.mark.skipif(not os.environ.get("THINGPRISM_TEST_DATABASE_URL"), reason="SQLite has no row locks")
@pytest.mark.parametrize("fetch_first", [True, False])
def test_fetching_and_taking_back_at_once(hub: Hub, old: Machine, fetch_first: bool) -> None:
    """One of them wins, and the other hears it: never a file outside and the sign-in back at once."""
    move = uuid.UUID(packed(hub, old.account())["id"])
    first, second = (moving.fetch, moving.back) if fetch_first else (moving.back, moving.fetch)
    one, other = hub.app.state.session_factory(), hub.app.state.session_factory()
    refused: list[str] = []
    try:
        ctxs = []
        for session in (one, other):
            me = session.scalars(select(User.id)).one()
            user = identity.users_by_id(session, [me])[me]
            ctxs.append(workspace.context(session, hub.ws, user, Role.OWNER))
            moving.get(session, ctxs[-1], move)  # both have seen it while nothing was decided

        def later() -> None:
            try:
                second(other, ctxs[1], move)
                other.commit()
            except AppError as exc:
                refused.append(exc.code)
                other.rollback()

        first(one, ctxs[0], move)
        thread = threading.Thread(target=later)
        thread.start()
        thread.join(0.7)
        assert thread.is_alive(), "it waits until the first is through"
        one.commit()
        thread.join(10)
        assert refused == ["move_still_usable" if fetch_first else "move_not_ready"]
    finally:
        one.close()
        other.close()


def test_one_that_cannot_go_stays_and_the_others_go(hub: Hub, old: Machine) -> None:
    source, busy = old.account("走"), old.account("在用")
    folder = old.folder(busy)
    old.real.supervisor.in_use = lambda home: home == folder  # type: ignore[method-assign]
    move = packed(hub, source, busy)
    assert [(i["name"], i["state"]) for i in move["items"]] == [("走", "packed"), ("在用", "failed")]
    assert move["items"][1]["reason"]["code"] == "account_in_use"
    assert signs(hub, fetch(hub, move)) == ["carried", "needed"]
    assert old.signed_in(busy) and account(hub, busy)["status"] == "ok"


def test_when_none_can_go_it_is_over(hub: Hub, old: Machine) -> None:
    source = old.account()
    (old.folder(source) / "auth.json").unlink()
    move = packed(hub, source)
    assert move["state"] == "failed" and move["items"][0]["reason"]["code"] == "sign_in_missing"


def test_the_vendor_does_not_accept_it_over_there(hub: Hub, old: Machine, new: Machine) -> None:
    """Nothing else is lost: the account is there and is signed in by hand."""
    file = fetch(hub, packed(hub, old.account()))
    new.real.tools.set(signed_out=True)
    [target] = bring(hub, file, new)["arriving"]
    wait_until(lambda: account(hub, target)["status_reason"]["code"] == "move_not_accepted")
    assert account(hub, target)["status"] == "needs_login" and not new.holds_a_sign_in()


# ---------------------------------------------------------------- who may, and what


def joins(hub: Hub, email: str, role: str) -> None:
    add_member(hub.app, hub.workspace_id, email, role)


def test_who_exports_nothing_any_more_still_gets_their_sign_in_back(
    hub: Hub, tmp_path: Path, me: uuid.UUID
) -> None:
    old = Machine(hub, tmp_path / "old", "自己的", embedded=False, owner_id=me)
    try:
        source = old.account(owner_id=me)
        move = packed(hub, source)
        fetch(hub, move)
        joins(hub, "second@example.com", "owner")
        login_as(hub.client, "second@example.com")
        hub.call("PATCH", f"/members/{me}", json={"role": "member"})
        assert hub.refused("GET", f"/transfer/moves/{move['id']}")["code"] == "move_gone", "not theirs"
        login_owner(hub.client)
        file = hub.refused("POST", f"/transfer/moves/{move['id']}/file")
        assert file["code"] == "permission_denied", "the keys of the workspace are in it"
        with hub.session() as session:
            session.scalars(select(SignInMove)).one().use_until = utcnow() - timedelta(minutes=1)
        assert hub.call("GET", "/todo")[0]["refs"]["move_id"] == move["id"]
        assert hub.call("POST", f"/transfer/moves/{move['id']}/back")["state"] == "back"
        wait_until(lambda: old.signed_in(source))
    finally:
        old.close()


@pytest.mark.parametrize("off", [False, True])
def test_who_leaves_in_the_middle_gets_it_back(hub: Hub, tmp_path: Path, me: uuid.UUID, off: bool) -> None:
    old = Machine(hub, tmp_path / "old", "自己的", embedded=False, owner_id=me)
    try:
        source = old.account(owner_id=me)
        packed(hub, source)
        assert not old.signed_in(source)
        joins(hub, "second@example.com", "owner")
        if off:
            old.off.set()
        login_as(hub.client, "second@example.com")
        hub.call("DELETE", f"/members/{me}")
        old.off.clear()
        wait_until(lambda: old.signed_in(source))
    finally:
        old.close()


def test_only_the_person_themselves(hub: Hub, old: Machine) -> None:
    source = old.account()
    body = {"ids": [str(source)], "password": PASSWORD, "my_password": "not my password"}
    assert hub.refused("POST", "/transfer/moves", json=body)["code"] == "wrong_password"
    assert old.signed_in(source)

    move = packed(hub, source)
    add_member(hub.app, hub.workspace_id, "second@example.com", "owner")
    login_as(hub.client, "second@example.com")
    assert hub.call("GET", "/transfer/moves") == []
    assert hub.refused("GET", f"/transfer/moves/{move['id']}")["code"] == "move_gone"
    for what in ("file", "arrived", "back"):
        assert hub.refused("POST", f"/transfer/moves/{move['id']}/{what}")["code"] == "move_gone"


def test_not_onto_somebody_elses_computer(hub: Hub, old: Machine, new: Machine) -> None:
    file = fetch(hub, packed(hub, old.account()))
    add_member(hub.app, hub.workspace_id, "second@example.com", "admin")
    with hub.session() as session:
        row = session.get_one(Device, new.shown.id)
        row.owner_id = session.scalars(select(User).where(User.email == "second@example.com")).one().id
        row.access = "workspace"
    done = bring(hub, file, new)
    assert done["arriving"] == [] and len(done["to_sign_in"]) == 1
    assert "sign_in_key" not in new.asked and not new.holds_a_sign_in()


def test_what_is_not_offered(hub: Hub, old: Machine) -> None:
    other = hub.account("别的工具", provider=OTHER_TOOL, computer=old.shown)
    body = {"ids": [str(other)], "password": PASSWORD, "my_password": OWNER["password"]}
    assert hub.refused("POST", "/transfer/moves", json=body)["code"] == "move_nothing"
    source = old.account()
    packed(hub, source)
    again = hub.refused("POST", "/transfer/moves", json={**body, "ids": [str(source)]})
    assert again["code"] == "move_going_on"


def test_a_seat_of_the_team_is_not_moved(hub: Hub, old: Machine) -> None:
    seat = old.account("公司的席位")
    with hub.session() as session:
        plan = SeatPlan(workspace_id=hub.ws, name="Team", provider=TOOL, places=3)
        session.add(plan)
        session.flush()
        me = session.scalars(select(User.id)).one()
        share = Share(workspace_id=hub.ws, user_id=me, kind="seat", seat_plan_id=plan.id)
        share.account_id = seat
        session.add(share)
    body = {"ids": [str(seat)], "password": PASSWORD, "my_password": OWNER["password"]}
    assert hub.refused("POST", "/transfer/moves", json=body)["code"] == "transfer_seat"
    assert old.signed_in(seat) and "sign_in_pack" not in old.asked, "its computer was not even asked"


def test_an_account_that_is_removed_meanwhile(hub: Hub, old: Machine) -> None:
    source, other = old.account("删掉"), old.account("留下")
    move = packed(hub, source, other)
    hub.call("DELETE", f"/accounts/{source}", status=204)
    assert now(hub, move)["state"] == "back"
    wait_until(lambda: old.signed_in(other))
