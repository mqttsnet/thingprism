"""Whose conversation it is: who shares a computer keeps what they talked about on it before."""

# ruff: noqa: F811 - fixtures of other files

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event, select

from thingprism.core.db import utcnow
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.instances import owning
from thingprism.modules.instances.models import Conversation, Instance, InstanceRun

from .computer import wait_until
from .conftest import OWNER, add_member, login_as, login_owner
from .test_instances import World, running, world  # noqa: F401
from .test_instances_moving import talked
from .test_instances_screen import Another, Served, another, served  # noqa: F401

SECRET = "Kündigung an den Chef"


def conversations(world: World) -> list[dict[str, Any]]:
    return world.client.get(f"{world.url}/conversations").json()


def earlier(world: World, device: uuid.UUID, title: str, **more: Any) -> str:
    """A conversation the tool had listed before ThingPrism knew anything of it."""
    with world.app.state.session_factory.begin() as session:
        row = Conversation(
            workspace_id=uuid.UUID(world.workspace_id),
            device_id=device,
            provider="claude",
            external_id=str(uuid.uuid4()),
            title=title,
            project="/home/ben/privat",
            updated_at=utcnow(),
            **more,
        )
        session.add(row)
        session.flush()
        return str(row.id)


def test_who_shares_a_computer_does_not_share_what_they_talked_about(
    world: World, served: Served, another: Callable[..., Another], tmp_path: Path
) -> None:
    for email, role in (
        ("ben@example.com", "member"),
        ("ada@example.com", "admin"),
        ("ann@example.com", "member"),
    ):
        add_member(world.app, world.workspace_id, email, role)
    study = another("ben@example.com")
    team = study.account(world.app, world.workspace_id, "seat@example.com")
    with world.app.state.session_factory.begin() as session:
        ann = session.scalars(select(User.id).where(User.email == "ann@example.com")).one()
        session.get_one(Device, study.id).access = "workspace"
        own = Account(
            id=(number := uuid.uuid4()), identity_id=number, workspace_id=uuid.UUID(world.workspace_id),
            provider="claude", kind="tool", name="Ann", owner_id=ann, device_id=study.id, login_method="link",
        )  # fmt: skip
        session.add(own)
    private = earlier(world, study.id, SECRET)
    shared = earlier(world, study.id, "Totals of the shop", account_id=uuid.UUID(team))
    anns = earlier(world, study.id, "Ann's own", account_id=number)
    sees = {
        "ben@example.com": {private, shared},
        "ann@example.com": {shared, anns},
        "ada@example.com": {shared},
        OWNER["email"]: {shared},
    }
    for email, ids in sees.items():
        login_owner(world.client) if email == OWNER["email"] else login_as(world.client, email)
        assert {row["id"] for row in conversations(world)} == ids, email
        for hidden in {private, shared, anns} - ids:
            url = f"{world.url}/conversations/{hidden}"
            somewhere = {"device_id": str(study.id), "working_dir": "/srv"}
            for answer in (
                world.client.post(f"{url}/resume", json={}),
                world.client.post(f"{url}/move", json=somewhere),
            ):
                assert (answer.status_code, SECRET in answer.text) == (404, False), email


def test_an_earlier_conversation_stays_private_while_it_goes_on_with_a_team_account(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On the server's own computer: in the desktop app that is somebody's Mac."""
    monkeypatch.setattr(owning, "ROUNDED", timedelta(0))  # here the two windows are only a moment apart
    team = world.account("claude", "seat@example.com")
    row = talked(world, "claude", team)
    with world.app.state.session_factory.begin() as session:  # as if it had been led without ThingPrism
        session.get_one(Conversation, uuid.UUID(row["id"])).account_id = None
        session.get_one(Conversation, uuid.UUID(row["id"])).title = SECRET
        for run in session.scalars(select(InstanceRun)).all():
            session.delete(run)
    add_member(world.app, world.workspace_id, "ann@example.com", "admin")
    window = world.client.post(
        f"{world.url}/conversations/{row['id']}/resume", json={"account_id": team}
    ).json()
    world.until(window["id"], lambda r: running(r) and r["conversation_id"])
    world.keeper._done.clear()
    world.keeper.tick(utcnow())  # it is listed anew while the team's account has it open
    wait_until(lambda: conversations(world)[0]["title"] != SECRET)
    assert conversations(world)[0]["account_id"] is None

    login_as(world.client, "ann@example.com")
    assert conversations(world) == []
    seen = world.get(window["id"])
    assert seen["theirs"] and not seen["mine"] and seen["conversation_id"] is None
    (listed,) = world.client.get(f"{world.url}/instances").json()
    assert listed["theirs"]
    # Going on with it under an account of her own would show her all of it.
    mine = world.account("claude", "ann@example.com")
    switched = world.post(window["id"], "switch", account_id=mine, keep_conversation=True)
    assert (switched.status_code, switched.json()["error"]["code"]) == (403, "window_private")
    assert world.client.get(f"{world.url}/instances/{window['id']}/screen").status_code == 403

    login_owner(world.client)
    world.post(window["id"], "stop")
    world.until(window["id"], lambda r: r["state"] == "stopped")
    login_as(world.client, "ann@example.com")
    assert conversations(world) == [] and SECRET not in json.dumps(world.get(window["id"]))


def test_what_begins_here_with_a_team_account_is_for_whoever_may_use_it(world: World) -> None:
    row = talked(world, "claude", world.account("claude", "seat@example.com"))
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    login_as(world.client, "ann@example.com")
    assert [c["id"] for c in conversations(world)] == [row["id"]]


def test_what_the_owner_opens_on_their_own_computer_is_theirs(
    world: World, served: Served, another: Callable[..., Another]
) -> None:
    """Also with an account of the team: who lets others work on a computer is not watched by them."""
    for name, role in (("ben", "member"), ("ada", "admin"), ("ann", "member")):
        add_member(world.app, world.workspace_id, f"{name}@example.com", role)
    study = another("ben@example.com")
    team = study.account(world.app, world.workspace_id, "seat@example.com")
    with world.app.state.session_factory.begin() as session:
        session.get_one(Device, study.id).access = "workspace"
    where = {"device_id": str(study.id), "working_dir": str(study.computer.project)}
    made = {}
    for person in ("ben", "ann"):
        login_as(world.client, f"{person}@example.com")
        made[person] = world.create("claude", team, name=f"von {person}", **where)["id"]
        world.until(made[person], running)
    ann = {row["id"]: row for row in world.client.get(f"{world.url}/instances").json()}
    assert ann[made["ben"]]["theirs"] and "ben" not in json.dumps(ann[made["ben"]])
    assert ann[made["ann"]]["mine"] and not ann[made["ann"]]["theirs"]
    for method, what, body in (
        ("GET", "screen", None),
        ("POST", "screen/input", {"text": "x"}),
        ("POST", "switch", {"account_id": team}),
        ("POST", "stop", {}),
    ):
        url = f"{world.url}/instances/{made['ben']}/{what}"
        assert world.client.request(method, url, json=body).status_code == 403, what
    log = json.dumps(world.client.get(f"{world.url}/logs").json(), ensure_ascii=False)
    assert "von ann" in log and "von ben" not in log
    login_as(world.client, "ben@example.com")
    assert not world.get(made["ann"])["theirs"], "what others do there with the team's account he may see"
    login_as(world.client, "ada@example.com")
    assert world.client.get(f"{world.url}/instances/{made['ben']}/screen").status_code == 403
    assert world.post(made["ben"], "stop").status_code == 200, "who looks after the computers may close it"


def test_only_the_owner_starts_a_tool_with_an_earlier_conversation(
    world: World, served: Served, another: Callable[..., Another]
) -> None:
    for name in ("ben", "ann"):
        add_member(world.app, world.workspace_id, f"{name}@example.com", "member")
    study = another("ben@example.com")
    team = study.account(world.app, world.workspace_id, "seat@example.com")
    with world.app.state.session_factory.begin() as session:
        session.get_one(Device, study.id).access = "workspace"
    window = {"name": "x", "provider": "claude", "account_id": team, "start": False}
    window |= {"device_id": str(study.id), "working_dir": str(study.computer.project)}
    login_as(world.client, "ann@example.com")
    for args in ("--continue", "--model opus -c", "--resume=1234", "'--resume' 1234", "-r1234"):
        answer = world.client.post(f"{world.url}/instances", json=window | {"args": args})
        assert (answer.status_code, answer.json()["error"]["code"]) == (403, "args_open_earlier"), args
    harmless = world.client.post(f"{world.url}/instances", json=window | {"args": "--model opus"})
    assert harmless.status_code == 201
    url = f"{world.url}/instances/{harmless.json()['id']}"
    assert world.client.patch(url, json={"args": "-r"}).status_code == 403
    with world.app.state.session_factory.begin() as session:  # from before there was this rule
        session.get_one(Instance, uuid.UUID(harmless.json()["id"])).args = "--continue"
    assert world.client.post(f"{url}/start").json()["error"]["code"] == "args_open_earlier"
    login_as(world.client, "ben@example.com")
    assert (
        world.client.post(f"{world.url}/instances", json=window | {"args": "--continue"}).status_code == 201
    )


def test_whose_many_windows_are_is_asked_at_once(world: World) -> None:
    team = world.account("claude", "seat@example.com")
    for number in range(12):
        world.create("claude", team, name=f"w{number}", start=False)
    with world.app.state.session_factory() as session:
        rows = session.scalars(select(Instance)).all()
        asked: list[str] = []
        engine = session.get_bind()
        event.listen(engine, "before_cursor_execute", lambda *a: asked.append(a[2]))
        few = len(asked)
        owning.owners_of(session, rows[:1])
        one = len(asked) - few
        owning.owners_of(session, rows)
        assert len(asked) - few - one <= one
