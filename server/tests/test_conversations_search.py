"""Finding an earlier conversation: by words of its title, its folder and the names beside it."""

import time
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.modules.accounts.models import Account
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Conversation, ConversationMove, Instance

from .conftest import add_member, login_as
from .hub import Computer, Hub


def talk(
    hub: Hub, computer: Computer, title: str, project: str = "/Users/me/Documents/x", **more: Any
) -> str:
    values = {"provider": "claude", "updated_at": utcnow()} | more
    with hub.session() as session:
        row = Conversation(
            workspace_id=hub.ws, device_id=computer.id, external_id=str(uuid.uuid4()), title=title,
            project=project, **values,
        )  # fmt: skip
        session.add(row)
        session.flush()
        return str(row.id)


def me(hub: Hub) -> uuid.UUID:
    return uuid.UUID(hub.client.get("/api/auth/me").json()["id"])


def found(hub: Hub, **params: Any) -> list[str]:
    return [row["title"] for row in hub.call("GET", "/conversations", params=params)]


def test_words_of_the_title_the_folder_and_the_names(hub: Hub) -> None:
    mac, study = hub.computer(), hub.computer("书房", owner_id=me(hub), embedded=False)
    work = hub.account("公司 Max", computer=mac)
    with hub.session() as session:
        window = Instance(
            workspace_id=hub.ws, name="商城后端", provider="claude", device_id=mac.id,
            working_dir="/", open_mode="cli",
        )  # fmt: skip
        session.add(window)
        session.flush()
        window_id = window.id
    now = utcnow()
    talk(hub, mac, "改登录页", "/Users/me/Documents/shop-web", updated_at=now, account_id=work)
    talk(
        hub,
        mac,
        "Ünicode im Titel",
        r"D:\Work\Shop-API",
        updated_at=now - timedelta(hours=1),
        provider="codex",
    )
    talk(hub, study, "登录失败的原因", updated_at=now - timedelta(hours=2), instance_id=window_id)

    assert found(hub) == ["改登录页", "Ünicode im Titel", "登录失败的原因"]
    assert found(hub, q="登录") == ["改登录页", "登录失败的原因"], "newest first"
    assert found(hub, q="SHOP") == ["改登录页", "Ünicode im Titel"]
    assert found(hub, q="ünicode titel") == ["Ünicode im Titel"], "all words, in any case"
    assert found(hub, q="公司 max 登录") == ["改登录页"]
    assert found(hub, q="商城") == ["登录失败的原因"]
    assert found(hub, q="documents") == found(hub, q="%") == found(hub, q="nothing") == []
    assert found(hub, q="   ") == found(hub)
    assert found(hub, q="登录", device_id=str(study.id)) == ["登录失败的原因"]
    assert found(hub, provider="codex") == ["Ünicode im Titel"]
    assert found(hub, provider="codex", q="登录") == []


def test_nobody_finds_what_is_not_theirs(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    mac = hub.computer()
    talk(hub, mac, "secret plan")  # the tool's own, before ThingPrism: for the owner of the computer
    with hub.session() as session:
        number = uuid.uuid4()
        owner = session.scalars(select(User.id).where(User.email != "ann@example.com")).one()
        session.add(
            Account(id=number, identity_id=number, workspace_id=hub.ws, provider="claude", kind="tool",
                    name="private", owner_id=owner, device_id=mac.id, login_method="link")
        )  # fmt: skip
    talk(hub, mac, "mine alone", account_id=number)
    assert found(hub, q="alone") == ["mine alone"]
    login_as(hub.client, "ann@example.com")
    for q in ("secret", "alone", "private", ""):
        assert found(hub, q=q) == [], q


def test_all_of_them_are_searched_and_shown_step_by_step(hub: Hub) -> None:
    mac, now = hub.computer(), utcnow()
    with hub.session() as session:
        session.add_all(
            Conversation(
                workspace_id=hub.ws, device_id=mac.id, external_id=str(n), title=f"talk {n}",
                project="/srv/x", provider="claude", updated_at=now - timedelta(minutes=n),
            )
            for n in range(3000)
        )  # fmt: skip
    assert len(found(hub)) == 200
    assert found(hub, limit=450)[-1] == "talk 449"
    began = time.monotonic()
    assert found(hub, q="2987") == ["talk 2987"]
    assert time.monotonic() - began < 2, "while somebody types"
    assert len(found(hub, q="talk")) == 200
    assert hub.refused("GET", "/conversations", params={"limit": 5001})["status"] == 422


def test_one_that_is_being_moved_is_followed_however_old_it_is(hub: Hub) -> None:
    mac, study = hub.computer(), hub.computer("书房", owner_id=me(hub), embedded=False)
    old = talk(hub, mac, "old", updated_at=utcnow() - timedelta(days=90))
    for n in range(3):
        talk(hub, mac, f"new {n}")
    with hub.session() as session:
        session.add(
            ConversationMove(
                workspace_id=hub.ws, conversation_id=uuid.UUID(old), source_id=mac.id, target_id=study.id,
                provider="claude", external_id="x", account_id=uuid.uuid4(), folder="/srv", state="running",
                step="pack", target_name="书房",
            )
        )  # fmt: skip
    rows = hub.call("GET", "/conversations", params={"limit": 2})
    assert [row["title"] for row in rows][2:] == ["old"] and rows[2]["move"]["state"] == "running"
