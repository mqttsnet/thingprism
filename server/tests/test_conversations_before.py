"""Ways a private conversation could turn into one of the team: our list forgets, and never had them all."""

# ruff: noqa: F401, F811

import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.modules.devices.models import Device
from thingprism.modules.instances import history
from thingprism.modules.instances.models import Conversation, InstanceRun

from .computer import wait_until
from .conftest import add_member, login_as, login_owner
from .test_conversations_owner import SECRET, conversations, earlier
from .test_instances import World, running, world
from .test_instances_screen import Served, served


def listed(world: World, number: str, when: Any, began: Any) -> None:
    """The computer answers with its list, in which this conversation is."""
    found = {
        "provider": "claude",
        "id": number,
        "title": SECRET,
        "project": "/home/ben/privat",
        "updated_at": when.isoformat(),
        "began_at": began.isoformat() if began else None,
    }
    with world.app.state.session_factory.begin() as session:
        device = session.scalars(select(Device).where(Device.kind == "embedded")).one()
        history._listed(session, device, None, {"conversations": [found]})


def device_id(world: World) -> uuid.UUID:
    with world.app.state.session_factory() as session:
        return session.scalars(select(Device.id).where(Device.kind == "embedded")).one()


def ann_sees(world: World, *, again: bool = False) -> bool:
    if not again:
        add_member(world.app, world.workspace_id, "ann@example.com", "member")
    login_as(world.client, "ann@example.com")
    seen = SECRET in str(conversations(world))
    login_owner(world.client)
    return seen


@pytest.mark.parametrize("told", [True, False])
def test_one_that_was_never_listed_before(world: World, told: bool) -> None:
    """The list has the newest hundred. An older one, picked with /resume in a window with the team's
    account, is listed for the first time after that start. When a tool does not tell the beginning, it
    counts as old."""
    made = world.create("claude", world.account("claude", "seat@example.com"))
    window = world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    listed(world, window["conversation_id"], utcnow(), utcnow() - timedelta(days=300) if told else None)
    assert not ann_sees(world)
    login_as(world.client, "ann@example.com")
    assert world.get(made["id"])["theirs"], "while it is open there, the window is not the team's either"


def test_one_that_was_forgotten(world: World) -> None:
    """Its owner went on with it once with the team's account. After 180 days it is dropped from our list,
    and then the computer lists it again."""
    team = world.account("claude", "seat@example.com")
    row_id = earlier(world, device_id(world), SECRET)
    made = world.create("claude", team, start=False)
    long_ago = utcnow() - timedelta(days=200)
    with world.app.state.session_factory.begin() as session:
        row = session.get_one(Conversation, uuid.UUID(row_id))
        number, row.updated_at = row.external_id, long_ago
        run = InstanceRun(
            workspace_id=uuid.UUID(world.workspace_id),
            instance_id=uuid.UUID(made["id"]),
            account_id=uuid.UUID(team),
            conversation_id=number,
            started_at=utcnow(),
        )
        session.add(run)
    listed(world, number, long_ago, long_ago)
    assert not ann_sees(world)
    with world.app.state.session_factory.begin() as session:
        history.forget_old(session, utcnow())
    listed(world, number, long_ago, long_ago)
    assert not ann_sees(world, again=True)
