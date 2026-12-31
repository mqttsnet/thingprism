"""A conversation on its way to another computer, one answer at a time: what a person sees, what each computer
is asked for, and what becomes of it when something happens in between."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.identity.models import User
from thingprism.modules.instances import moving
from thingprism.modules.instances.models import Conversation, ConversationMove, Instance
from thingprism.runner.protocol import Command, CommandResult, Hello

from .conftest import OWNER, add_member, login_as
from .hub import TOOL, Computer, Hub
from .together import at_once, meeting, no_deadlock, person

__all__ = ["no_deadlock"]
pytestmark = pytest.mark.usefixtures("no_deadlock")

NUMBER = "01a2b7cf-1b5a-744a-8a92-86e64661221f"
STEPS = ("expect", "pack", "place", "away")
SEALED = "c2VhbGVk"


@dataclass
class Trip:
    """Two computers of one person, a conversation on the first, and an account on each."""

    hub: Hub
    here: Computer
    there: Computer
    account: uuid.UUID
    there_account: uuid.UUID
    conversation: uuid.UUID
    seen: list[tuple[str, Command]] = field(default_factory=list)

    @property
    def path(self) -> str:
        return f"/conversations/{self.conversation}/move"

    def body(self, **more: Any) -> dict[str, Any]:
        return {"device_id": str(self.there.id), "working_dir": "~/shop", **more}

    def begin(self, *, status: int = 202, client: TestClient | None = None, **more: Any) -> dict[str, Any]:
        return self.hub.call("POST", self.path, status=status, json=self.body(**more), client=client)

    def refused(self, **more: Any) -> str:
        return self.hub.refused("POST", self.path, json=self.body(**more))["code"]

    # what the computers are asked about it, and what they answer

    def asked(self, computer: Computer) -> list[Command]:
        found = [c for c in computer.commands() if str(c.kind).startswith("conversation_")]
        self.seen += [("here" if computer is self.here else "there", c) for c in found]
        return found

    def told(self) -> list[tuple[str, str]]:
        """Who has been asked for what, in that order."""
        self.asked(self.here)
        self.asked(self.there)
        return [(where, str(c.kind).removeprefix("conversation_")) for where, c in self.seen]

    def until(self, step: str) -> tuple[Computer, Command]:
        """Up to where ``step`` has been asked for, and who has to answer that."""
        self.begin()
        for name in STEPS:
            computer = self.here if name in ("pack", "away") else self.there
            [command] = self.asked(computer)
            assert str(command.kind) == f"conversation_{name}"
            if name == step:
                return computer, command
            self.does(computer, command)
        raise AssertionError(step)

    def does(self, computer: Computer, command: Command) -> None:
        about = {"provider": TOOL, "conversation": NUMBER}
        self.says(
            computer,
            command,
            {
                "conversation_expect": {"public_key": "a2V5", "working_dir": "/home/me/shop"},
                "conversation_pack": {"sealed": SEALED},
                "conversation_place": {"ok": True},
                "conversation_away": {"ok": True, **about},
            }[str(command.kind)],
        )

    def says(self, computer: Computer, command: Command, result: dict[str, Any]) -> None:
        with self.hub.session() as session:
            devices.answer(session, computer.id, CommandResult(id=command.id, result=result))

    def cannot(self, computer: Computer, command: Command, code: str) -> None:
        computer.answer(command, ok=False, reason={"code": code, "text": code, "params": {}})

    # what a person sees

    def listed(self, client: TestClient | None = None) -> dict[str, Any]:
        [row] = self.hub.call("GET", "/conversations", client=client)
        return row

    @property
    def where(self) -> str:
        return {str(self.here.id): "here", str(self.there.id): "there"}[self.listed()["device_id"]]

    def shown(self) -> tuple[str, str, str | None]:
        move = self.listed()["move"]
        return move["state"], move["step"], move["reason"] and move["reason"]["code"]

    def kept(self) -> ConversationMove:
        with self.hub.session() as session:
            row = session.scalars(select(ConversationMove).order_by(ConversationMove.started_at.desc()))
            found = row.first()
            assert found is not None
            session.expunge(found)
            return found

    def later(self, **time: float) -> None:
        with self.hub.session() as session:
            devices.sweep(session, utcnow() + timedelta(**time))

    def looked_after(self, now: datetime) -> None:
        with self.hub.session() as session:
            moving.look_after(session, now)


def computer(hub: Hub, name: str) -> Computer:
    with hub.session() as session:
        owner = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
    made = hub.computer(name, embedded=False, owner_id=owner)
    made.set(session_id=uuid.uuid4())
    return made


@pytest.fixture
def trip(hub: Hub) -> Trip:
    here, there = computer(hub, "Laptop"), computer(hub, "Study")
    account = hub.account("a", computer=here)
    with hub.session() as session:
        row = Conversation(
            workspace_id=hub.ws, device_id=here.id, provider=TOOL, external_id=NUMBER, title="Shop",
            project="/Users/me/shop", account_id=account, updated_at=utcnow(),
        )  # fmt: skip
        session.add(row)
        session.flush()
        number = row.id
    return Trip(hub, here, there, account, hub.account("b", computer=there), number)


# ------------------------------------------------------------------ when all goes well


def test_it_is_begun_at_once_and_the_page_says_how_far_it_is(hub: Hub, trip: Trip) -> None:
    begun = trip.begin()
    assert (begun["state"], begun["step"], begun["target_id"]) == ("running", "expect", str(trip.there.id))
    for step in STEPS:
        assert trip.shown() == ("running", step, None)
        assert trip.where == ("there" if step == "away" else "here")
        busy = trip.here if step in ("pack", "away") else trip.there
        [command] = trip.asked(busy)
        trip.does(busy, command)
    row = trip.listed()
    move = row["move"]
    assert (move["id"], move["state"], move["reason"]) == (begun["id"], "done", None) and move["ended_at"]
    assert (row["id"], row["device_id"], row["project"], row["account_id"]) == (
        str(trip.conversation), str(trip.there.id), "/home/me/shop", str(trip.there_account),
    )  # fmt: skip
    window = hub.call("GET", f"/instances/{move['instance_id']}")
    assert (window["state"], window["device_id"]) == ("launching", str(trip.there.id))
    launch = trip.there.command("launch")
    assert launch.payload["resume"] == NUMBER and launch.trace_id == move["trace_id"]
    assert trip.told() == [("there", "expect"), ("here", "pack"), ("there", "place"), ("here", "away")]


def test_what_goes_through_the_server_is_kept_nowhere(hub: Hub, trip: Trip) -> None:
    there, place = trip.until("place")
    assert place.payload["sealed"] == SEALED and place.payload["working_dir"] == "/home/me/shop"
    with hub.session() as session:
        [waiting] = session.scalars(select(DeviceCommand).where(DeviceCommand.id == place.id))
        assert SEALED not in waiting.payload_sealed
    trip.does(there, place)
    with hub.session() as session:
        about = DeviceCommand.kind.in_(("conversation_pack", "conversation_place"))
        rows = session.scalars(select(DeviceCommand).where(about)).all()
        assert len(rows) == 2 and all(not row.payload_sealed and not row.answers for row in rows)
    assert SEALED not in str(vars(trip.kept()))


def test_every_step_is_in_one_trace(hub: Hub, trip: Trip) -> None:
    here, away = trip.until("away")
    trip.does(here, away)
    trace_id = trip.kept().trace_id
    events = hub.call("GET", f"/logs/traces/{trace_id}")
    steps = [(e["step"], e["state"]) for e in events if e["code"] == "conversation.move" and e["step"]]
    assert steps == [(s, state) for s in (*STEPS, "open_there") for state in ("started", "ok")]
    ends = [e["state"] for e in events if e["code"] == "conversation.move" and not e["step"]]
    assert ends[-1] == "ok" and "Shop" not in str(events), "its title is mostly what somebody asked"


# ------------------------------------------------------------------ clicked twice


def test_a_second_click_starts_nothing(hub: Hub, trip: Trip) -> None:
    first = trip.begin()
    assert trip.begin()["id"] == first["id"]
    assert trip.told() == [("there", "expect")]
    attic = computer(hub, "Attic")
    hub.account("c", computer=attic)
    assert trip.refused(device_id=str(attic.id)) == "conversation_moving"
    gone_on = hub.refused("POST", f"/conversations/{trip.conversation}/resume", json={})
    assert gone_on["code"] == "conversation_moving"


@pytest.mark.parametrize("to", ["the same", "another"])
def test_two_clicks_at_the_same_moment(hub: Hub, trip: Trip, to: str) -> None:
    attic = computer(hub, "Attic")
    hub.account("c", computer=attic)
    second = trip.body() if to == "the same" else trip.body(device_id=str(attic.id))
    url = f"/api/workspaces/{hub.workspace_id}{trip.path}"
    people = person(hub.app), person(hub.app)
    with meeting(hub.app, at="conversations"):
        answers = at_once(
            lambda: people[0].post(url, json=trip.body()), lambda: people[1].post(url, json=second)
        )
    codes = sorted(a.status_code for a in answers)
    assert codes == ([202, 202] if to == "the same" else [202, 409]), [a.text for a in answers]
    with hub.session() as session:
        assert len(session.scalars(select(ConversationMove)).all()) == 1
        asked = select(DeviceCommand).where(DeviceCommand.kind == "conversation_expect")
        assert len(session.scalars(asked).all()) == 1


# ------------------------------------------------------------------ a computer goes away


def restarted(trip: Trip, computer: Computer) -> None:
    with trip.hub.session() as session:
        devices.greet(session, computer.id, Hello(version="1", name="x", os="Linux", session_id=uuid.uuid4()))


def silent(trip: Trip, _computer: Computer) -> None:
    trip.later(minutes=6)


GOES: dict[str, Callable[[Trip, Computer], None]] = {"restarted": restarted, "silent": silent}


@pytest.mark.parametrize("how", GOES)
@pytest.mark.parametrize("step", ["expect", "pack", "place"])
def test_a_computer_that_goes_away_ends_it_and_nothing_is_lost_or_doubled(
    trip: Trip, step: str, how: str
) -> None:
    busy, command = trip.until(step)
    GOES[how](trip, busy)
    assert trip.shown() == ("failed", step, f"device_{how}") and trip.where == "here"
    trip.does(busy, command)  # late: it was given up on
    assert trip.shown() == ("failed", step, f"device_{how}") and trip.where == "here"
    asked = trip.told()
    before = STEPS.index(step) + 1
    if step != "place":
        assert len(asked) == before, "nothing has been written anywhere"
        assert trip.begin()["state"] == "running", "it can be tried again"
        return
    # It may be there. That computer sets it aside, and until it has, nothing new goes there.
    assert asked[before:] == [("there", "away")]
    undo = trip.seen[-1][1]
    assert undo.payload["number"] == command.payload["number"]
    assert trip.refused() == "conversation_settling"
    trip.does(trip.there, undo)
    assert trip.where == "here", "the first one has its own still"
    assert trip.begin()["state"] == "running"


def test_a_computer_that_is_off_is_asked_nothing(trip: Trip) -> None:
    for computer in (trip.here, trip.there):
        computer.set(last_seen_at=utcnow() - timedelta(hours=1))
        assert trip.refused() == "device_offline"
        computer.set(last_seen_at=utcnow())
    assert trip.listed()["move"] is None and trip.told() == []


@pytest.mark.parametrize("step", ["expect", "pack"])
def test_the_next_computer_is_off_by_now(trip: Trip, step: str) -> None:
    busy, command = trip.until(step)
    other = trip.there if busy is trip.here else trip.here
    other.set(last_seen_at=utcnow() - timedelta(hours=1))
    trip.does(busy, command)
    assert trip.shown() == ("failed", STEPS[STEPS.index(step) + 1], "device_offline")
    assert trip.where == "here" and len(trip.told()) == STEPS.index(step) + 1


@pytest.mark.parametrize("why", ["off", "silent"])
def test_the_first_computer_puts_its_own_away_when_it_is_back(hub: Hub, trip: Trip, why: str) -> None:
    """It has arrived. Nobody waits for a computer that is away before going on with it."""
    there, place = trip.until("place")
    if why == "off":
        trip.here.set(last_seen_at=utcnow() - timedelta(hours=1))
    trip.does(there, place)
    if why == "silent":
        trip.looked_after(utcnow() + timedelta(seconds=10))
        assert trip.shown() == ("running", "away", None)
        trip.looked_after(utcnow() + timedelta(seconds=devices.ASK_SECONDS + 1))
    assert trip.shown() == ("done", "away", None) and trip.where == "there"
    assert trip.there.command("launch")
    restarted(trip, trip.here)
    [away] = trip.asked(trip.here)
    assert str(away.kind) == "conversation_away" and "number" not in away.payload
    with hub.session() as session:  # its last list still had it
        listed = Conversation(
            workspace_id=hub.ws, device_id=trip.here.id, provider=TOOL, external_id=NUMBER,
            updated_at=utcnow(),
        )  # fmt: skip
        session.add(listed)
    trip.does(trip.here, away)
    assert trip.where == "there", "it is listed once"


# ------------------------------------------------------------------ a computer is disconnected


def disconnect(trip: Trip, computer: Computer) -> None:
    trip.hub.call("DELETE", f"/devices/{computer.id}", status=204)


@pytest.mark.parametrize("step", ["expect", "pack", "place"])
def test_the_second_computer_is_disconnected(hub: Hub, trip: Trip, step: str) -> None:
    trip.until(step)
    disconnect(trip, trip.there)
    assert trip.shown() == ("failed", step, "conversation_computer_gone") and trip.where == "here"
    with hub.session() as session:
        left = session.get(Device, trip.there.id)
        if step != "place":
            assert left is None
            return
        assert left is not None and left.leaving_at, "what may have been written there comes off first"
    undo = trip.asked(trip.there)[-1]
    assert str(undo.kind) == "conversation_away" and undo.payload["number"]
    trip.does(trip.there, undo)
    with hub.session() as session:
        assert session.get(Device, trip.there.id) is None
    assert trip.where == "here"


@pytest.mark.parametrize("step", ["expect", "pack", "place"])
def test_the_first_computer_is_disconnected(hub: Hub, trip: Trip, step: str) -> None:
    """Its conversations are off the list with it. They are still on it, so the other one keeps none."""
    trip.until(step)
    disconnect(trip, trip.here)
    row = trip.kept()
    assert (row.state, row.step) == ("failed", step)
    assert row.reason is not None and row.reason.code == "conversation_computer_gone"
    assert hub.call("GET", "/conversations") == []
    undone = [c for c in trip.asked(trip.there) if str(c.kind) == "conversation_away"]
    assert len(undone) == (1 if step == "place" else 0)


def test_the_first_computer_is_disconnected_after_it_has_arrived(hub: Hub, trip: Trip) -> None:
    _, away = trip.until("away")
    disconnect(trip, trip.here)
    assert trip.shown() == ("done", "away", None) and trip.where == "there"
    trip.does(trip.here, away)  # before it goes it puts its own away
    with hub.session() as session:
        assert session.get(Device, trip.here.id) is None
    assert trip.where == "there" and trip.there.command("launch")


def test_the_second_computer_is_disconnected_after_it_has_arrived(hub: Hub, trip: Trip) -> None:
    """The conversation is on it, and goes off the list with it. No window is left that opens for ever."""
    trip.until("away")
    disconnect(trip, trip.there)
    assert trip.kept().state == "done" and hub.call("GET", "/conversations") == []
    with hub.session() as session:
        assert session.scalars(select(Instance)).all() == []


@pytest.mark.parametrize("which", ["here", "there"])
@pytest.mark.parametrize("step", ["pack", "place"])
def test_it_is_disconnected_while_the_answer_arrives(hub: Hub, trip: Trip, step: str, which: str) -> None:
    busy, command = trip.until(step)
    gone = f"/api/workspaces/{hub.workspace_id}/devices/{getattr(trip, which).id}"
    owner = person(hub.app)
    with meeting(hub.app, at="conversation_moves", seconds=0.7):
        answers = at_once(lambda: trip.does(busy, command), lambda: owner.delete(gone))
    assert answers[0] is None and answers[1].status_code == 204, answers
    assert trip.kept().state in ("failed", "done")
    rows = hub.call("GET", "/conversations")
    assert len(rows) <= 1
    if trip.kept().state == "failed" and which == "there":
        assert rows[0]["device_id"] == str(trip.here.id)


# ------------------------------------------------------------------ what the computers say


@pytest.mark.parametrize(
    ("step", "code"),
    [
        ("expect", "working_dir_missing"),
        ("expect", "conversation_there"),
        ("pack", "conversation_open"),
        ("place", "conversation_not_written"),
        ("place", "conversation_not_opened"),
        ("place", "conversation_there"),
    ],
)
def test_a_no_ends_it_where_it_is(trip: Trip, step: str, code: str) -> None:
    """After a no nothing is there, so nothing is taken back: with ``conversation_there`` that would be
    their own."""
    busy, command = trip.until(step)
    trip.cannot(busy, command, code)
    assert trip.shown() == ("failed", step, code) and trip.where == "here"
    assert len(trip.told()) == STEPS.index(step) + 1
    assert trip.begin()["state"] == "running" and trip.shown() == ("running", "expect", None)


def test_somebody_has_gone_on_with_it_on_the_first_computer(hub: Hub, trip: Trip) -> None:
    here, away = trip.until("away")
    trip.cannot(here, away, "conversation_open")
    row = trip.listed()
    assert trip.shown() == ("failed", "away", "conversation_open")
    assert (row["device_id"], row["project"], row["account_id"]) == (
        str(trip.here.id), "/Users/me/shop", str(trip.account),
    )  # fmt: skip
    [undo] = trip.asked(trip.there)
    assert str(undo.kind) == "conversation_away" and undo.payload["number"]
    assert hub.call("GET", "/instances") == []


@pytest.mark.parametrize("step", STEPS)
def test_a_computer_that_makes_no_sense(trip: Trip, step: str) -> None:
    busy, command = trip.until(step)
    busy.answer(command, ok=False, reason={"code": 5})
    assert trip.shown() == ("failed", step, "computer_error") and trip.where == "here"
    assert [kind for where, kind in trip.told() if where == "there"].count("away") == (
        1 if step in ("place", "away") else 0
    )


def test_an_answer_without_what_was_asked_for(trip: Trip) -> None:
    there, expect = trip.until("expect")
    trip.says(there, expect, {"ok": True})
    assert trip.shown() == ("failed", "pack", "unexpected_error") and trip.where == "here"


# ------------------------------------------------------------------ meanwhile


def test_the_conversation_is_no_longer_on_the_list(hub: Hub, trip: Trip) -> None:
    """The account it belongs to is removed, say. The copy that is there by then is taken back."""
    there, place = trip.until("place")
    with hub.session() as session:
        session.delete(session.get_one(Conversation, trip.conversation))
    trip.does(there, place)
    assert trip.kept().state == "failed"
    [undo] = trip.asked(there)
    assert str(undo.kind) == "conversation_away" and undo.payload["number"]


@pytest.mark.parametrize("step", ["pack", "place", "away"])
def test_the_account_there_is_removed_meanwhile(hub: Hub, trip: Trip, step: str) -> None:
    """Before it is written there it does not go. After that it stays, and only no window opens."""
    busy, command = trip.until(step)
    with hub.session() as session:
        accounts.remove(session, session.get_one(Account, trip.there_account))
    trip.does(busy, command)
    if step == "pack":
        assert trip.shown()[:2] == ("failed", "place") and trip.where == "here"
        assert ("there", "place") not in trip.told()
        return
    if step == "place":
        trip.does(trip.here, trip.asked(trip.here)[-1])
    state, _, why = trip.shown()
    assert (state, trip.where) == ("done", "there") and why is not None
    assert trip.listed()["move"]["instance_id"] is None and hub.call("GET", "/instances") == []


def test_a_command_that_got_lost(trip: Trip) -> None:
    trip.until("place")
    with trip.hub.session() as session:
        for command in session.scalars(select(DeviceCommand)):
            session.delete(command)
    trip.looked_after(utcnow() + timedelta(minutes=2))
    assert trip.shown() == ("running", "place", None)
    trip.looked_after(utcnow() + timedelta(minutes=7))
    assert trip.shown() == ("failed", "place", "device_silent") and trip.where == "here"
    assert str(trip.asked(trip.there)[-1].kind) == "conversation_away"


# ------------------------------------------------------------------ afterwards


def test_it_is_told_for_a_day(trip: Trip) -> None:
    there, expect = trip.until("expect")
    trip.cannot(there, expect, "working_dir_missing")
    with trip.hub.session() as session:
        session.scalars(select(ConversationMove)).one().ended_at = utcnow() - timedelta(hours=25)
    assert trip.listed()["move"] is None
    trip.looked_after(utcnow())
    assert trip.kept(), "it is known as long as a computer may still have something to put away"
    trip.looked_after(utcnow() + timedelta(days=61))
    with trip.hub.session() as session:
        assert session.scalars(select(ConversationMove)).all() == []


def test_somebody_else_who_may_use_the_computer(hub: Hub, trip: Trip) -> None:
    """They see the conversation of the team's account and that it is on its way. They do not begin it."""
    with hub.session() as session:
        session.get_one(Account, trip.account).owner_id = None
    trip.here.set(access="workspace")
    trip.there.set(access="workspace")
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    ann = TestClient(hub.app)
    login_as(ann, "ann@example.com")
    refused = hub.refused("POST", trip.path, json=trip.body(), client=ann)
    assert refused["code"] == "conversation_not_your_computer"
    trip.begin()
    assert hub.refused("POST", trip.path, json=trip.body(), client=ann)["code"] == "conversation_moving"
