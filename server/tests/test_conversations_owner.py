"""Whose conversation it is: who shares a computer keeps what they talked about on it before."""

# ruff: noqa: F811 - fixtures of other files

import json
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Conversation, InstanceRun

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


def test_an_earlier_conversation_stays_private_while_it_goes_on_with_a_team_account(world: World) -> None:
    """On the server's own computer: in the desktop app that is somebody's Mac."""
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
    assert (switched.status_code, switched.json()["error"]["code"]) == (403, "device_is_servers_own")
    assert world.client.get(f"{world.url}/instances/{window['id']}/screen").status_code == 403

    login_owner(world.client)
    world.post(window["id"], "stop")
    world.until(window["id"], lambda r: r["state"] == "stopped")
    login_as(world.client, "ann@example.com")
    assert not world.get(window["id"])["theirs"], "the window is the team's again, the conversation is not"
    assert conversations(world) == [] and SECRET not in json.dumps(world.get(window["id"]))


def test_what_begins_here_with_a_team_account_is_for_whoever_may_use_it(world: World) -> None:
    row = talked(world, "claude", world.account("claude", "seat@example.com"))
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    login_as(world.client, "ann@example.com")
    assert [c["id"] for c in conversations(world)] == [row["id"]]
