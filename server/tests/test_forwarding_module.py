"""Forwarding a member's own notifications: only what they have not read, only the title, only theirs."""

import json
import logging
import socket
import uuid
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.integrations.web import AddressRule, Outbound
from thingprism.modules.forwarding.models import ForwardItem, ForwardTarget
from thingprism.modules.forwarding.service import GIVE_UP
from thingprism.modules.forwarding.worker import Forwarder
from thingprism.modules.identity.models import User
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.models import Notification, NotificationPlace
from thingprism.modules.notifications.schemas import Category

from .conftest import add_member, login_as, login_owner
from .hub import Hub

KEY = "canary-key-0123456789"
WECOM = {"place": "wecom", "address": f"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={KEY}"}
DETAIL = "canary-detail"


class World:
    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.got: list[str] = []
        self.answer: Any = {"errcode": 0}
        self.address = "93.184.215.14"

        def resolver(host: str, port: int, **_: Any) -> list[tuple[Any, ...]]:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (self.address, port))]

        def handle(request: httpx2.Request) -> httpx2.Response:
            if isinstance(self.answer, Exception):
                raise self.answer
            body = json.loads(request.content)
            self.got.append(body["text"]["content"] if "text" in body else body["title"])
            return httpx2.Response(200, json=self.answer)

        rule = AddressRule(resolver=resolver)
        hub.app.state.outbound = Outbound(transport=httpx2.MockTransport(handle), addresses=rule)
        hub.app.state.forward_limit.reset()
        state = hub.app.state
        self.worker = Forwarder(state.session_factory, state.secret_box, lambda: state.outbound)

    def add(self, **more: Any) -> dict[str, Any]:
        made = self.hub.call("POST", "/forwards", status=201, json={**WECOM, **more})
        self.got.clear()
        return made

    def tell(
        self, user: uuid.UUID | None = None, category: Category = Category.PROXY_PROBLEM, **more: Any
    ) -> uuid.UUID:
        user = user or self.me
        with self.hub.session() as session:
            notifications.notify(
                session,
                self.hub.ws,
                [user],
                category,
                title=reason("note_proxy_down", name="Tokyo"),
                detail=reason("note_proxy_unclean_detail", source=DETAIL, score=1, limit=2),
                link=f"/w/{self.hub.workspace_id}/proxies",
                **more,
            )
            newest = select(Notification.id).order_by(Notification.id.desc()).limit(1)
            return session.scalars(newest).one()

    @property
    def me(self) -> uuid.UUID:
        return uuid.UUID(self.hub.client.get("/api/auth/me").json()["id"])

    def is_there(self, idle: int = 0) -> None:
        """Their page says when it was last touched."""
        place = {"id": str(uuid.uuid4()), "kind": "desktop", "idle_seconds": idle}
        place |= {"in_front": False, "can_show": True}
        self.hub.call("POST", "/notifications/pulse", json={"place": place})

    def after(self, **delta: float) -> int:
        return self.worker.round(utcnow() + timedelta(**delta))

    def waiting(self) -> int:
        with self.hub.session() as session:
            return len(session.scalars(select(ForwardItem)).all())


@pytest.fixture
def world(hub: Hub) -> World:
    return World(hub)


# ------------------------------------------------------------------ when, and what


def test_it_goes_out_once_nobody_is_there_any_more(world: World) -> None:
    world.add()
    world.is_there()
    world.tell()
    assert world.after(minutes=1) == 0 and world.after(minutes=4) == 0 and world.got == []
    assert world.after(minutes=6) == 1
    assert world.got == ["ThingPrism：代理「Tokyo」连不上了"]  # the title: no detail, no address
    assert world.after(minutes=20) == 0 and world.waiting() == 0
    assert world.hub.call("GET", "/forwards")[0]["last_sent_at"]


def test_at_once_when_they_have_been_away_for_long(world: World) -> None:
    world.add()
    world.is_there(idle=3600)
    world.tell()
    assert world.after(seconds=5) == 0  # many things come together, or are over at once
    assert world.after(seconds=30) == 1


def test_not_while_they_keep_working(world: World) -> None:
    world.add()
    world.is_there()
    world.tell()
    assert world.after(minutes=4) == 0
    with world.hub.session() as session:
        later = utcnow() + timedelta(minutes=4)
        session.execute(update(NotificationPlace).values(active_at=later, seen_at=later))
    assert world.after(minutes=6) == 0 and world.waiting() == 1
    assert world.after(minutes=10) == 1


def test_what_is_settled_or_was_seen_stays_here(world: World) -> None:
    world.add()
    world.tell(matter="proxy:1")
    with world.hub.session() as session:
        notifications.settle(session, world.hub.ws, "proxy:1")
    assert world.after(minutes=6) == 0 and world.waiting() == 0
    world.tell(in_front=True)
    assert world.waiting() == 0


def test_what_was_read_stays_here(world: World) -> None:
    world.add()
    id = world.tell()
    with world.hub.session() as session:
        session.execute(update(Notification).where(Notification.id == id).values(read_at=utcnow()))
    assert world.after(minutes=6) == 0 and world.got == [] and world.waiting() == 0
    gone = world.tell()
    with world.hub.session() as session:
        session.delete(session.get_one(Notification, gone))
    assert world.waiting() == 0 and world.after(minutes=6) == 0


def test_only_chosen_kinds_and_only_while_it_is_on(world: World) -> None:
    made = world.add(categories=["sign_in_needed"])
    world.tell()
    assert world.waiting() == 0
    world.tell(category=Category.SIGN_IN_NEEDED)
    assert world.waiting() == 1
    path = f"/forwards/{made['id']}"
    assert world.hub.call("PATCH", path, json={"enabled": False})["enabled"] is False
    assert world.waiting() == 0
    world.tell(category=Category.SIGN_IN_NEEDED)
    assert world.waiting() == 0
    on = world.hub.call("PATCH", path, json={"enabled": True, "categories": ["proxy_problem"]})
    assert on["enabled"] and on["categories"] == ["proxy_problem"]
    world.tell()
    assert world.waiting() == 1


def test_many_at_once_become_one(world: World) -> None:
    world.add()
    for _ in range(3):
        world.tell()
    assert [world.after(minutes=6) for _ in range(4)] == [1, 1, 1, 0]
    for _ in range(5):
        world.tell()
    world.got.clear()
    assert world.after(minutes=6) == 1 and world.waiting() == 0
    assert world.got == ["ThingPrism：有 5 条通知在等你看"]


def test_in_the_readers_language(world: World) -> None:
    world.add()
    with world.hub.session() as session:
        session.execute(update(User).values(language="en"))
    world.tell()
    world.after(minutes=6)
    assert world.got[0].startswith("ThingPrism：Proxy “Tokyo” cannot be reached")


def test_old_news_is_dropped(world: World) -> None:
    world.add()
    world.tell()
    assert world.after(hours=3) == 0 and world.waiting() == 0 and world.got == []


def test_a_name_that_is_an_address_is_masked(world: World) -> None:
    world.add(categories=["sign_in_needed"])
    with world.hub.session() as session:
        title = reason("note_sign_in_needed", name="someone@example.com")
        notifications.notify(session, world.hub.ws, [world.me], Category.SIGN_IN_NEEDED, title=title)
    assert world.after(minutes=6) == 1
    assert "someone@example.com" not in world.got[0] and "需要重新登录" in world.got[0]


# ------------------------------------------------------------------ when it fails


def test_a_place_that_is_down_is_tried_again_and_then_let_be(world: World) -> None:
    world.add()
    world.tell()
    world.answer = httpx2.ConnectError("no")
    assert world.after(minutes=6) == 0
    assert world.hub.call("GET", "/forwards")[0]["error"]["code"] == "forward_unreachable"
    assert world.after(minutes=6) == 0 and world.waiting() == 1  # not at once
    world.answer = {"errcode": 0}
    assert world.after(minutes=8) == 1
    assert world.hub.call("GET", "/forwards")[0]["error"] is None
    world.tell()
    world.answer = httpx2.ConnectError("no")
    for minutes in (6, 8, 15, 60):
        world.after(minutes=minutes)
    assert world.waiting() == 0


def test_a_robot_that_is_gone_is_not_asked_twice(world: World) -> None:
    world.add()
    world.tell()
    world.answer = {"errcode": 93000}
    world.after(minutes=6)
    assert world.waiting() == 0
    assert world.hub.call("GET", "/forwards")[0]["error"]["code"] == "forward_gone"
    world.hub.app.state.log_keeper.flush()
    with world.hub.session() as session:
        rows = [str(vars(row)) for row in session.scalars(select(LogEventRow))]
    assert any("forward_gone" in row for row in rows) and not any(KEY in row for row in rows)


def test_a_place_that_never_works_is_left_alone(world: World) -> None:
    made = world.add()
    world.answer = {"errcode": 93000}
    for _ in range(GIVE_UP):
        world.tell()
        world.after(minutes=6)
    [place] = world.hub.call("GET", "/forwards")
    assert place["stopped"] is True and place["error"]["code"] == "forward_gone"
    world.tell()
    assert world.waiting() == 0
    world.answer = {"errcode": 0}
    assert world.hub.call("POST", f"/forwards/{made['id']}/test")["stopped"] is False
    world.tell()
    assert world.waiting() == 1


def test_a_key_of_the_server_that_was_changed(world: World) -> None:
    made = world.add()
    world.tell()
    with world.hub.session() as session:
        session.execute(update(ForwardTarget).values(address_sealed="nonsense"))
    assert world.after(minutes=6) == 0 and world.waiting() == 0
    assert world.hub.call("GET", "/forwards")[0]["error"]["code"] == "forward_unreadable"
    assert world.hub.refused("POST", f"/forwards/{made['id']}/test")["code"] == "forward_unreadable"


# ------------------------------------------------------------------ adding, and whose it is


def test_an_address_that_does_not_work_is_not_kept(world: World, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    world.answer = {"errcode": 93000}
    assert world.hub.refused("POST", "/forwards", json=WECOM)["code"] == "forward_gone"
    wrong = world.hub.refused("POST", "/forwards", json={**WECOM, "place": "feishu"})
    assert wrong["code"] == "forward_wrong_place" and wrong["params"] == {"service": "飞书"}
    assert world.hub.call("GET", "/forwards") == []
    world.got.clear()
    world.answer = {"errcode": 0}
    made = world.hub.call("POST", "/forwards", status=201, json=WECOM)
    assert world.got == ["ThingPrism：转发已经接通，以后的通知会发到这里"]
    assert made["hint"] == "qyapi.weixin.qq.com…6789" and KEY not in json.dumps(made)
    assert world.hub.call("POST", f"/forwards/{made['id']}/test")["error"] is None and len(world.got) == 2
    world.answer = httpx2.ConnectError("no")
    failed = world.hub.call("POST", f"/forwards/{made['id']}/test")
    assert failed["error"]["code"] == "forward_unreachable"
    with world.hub.session() as session:
        assert KEY not in str(vars(session.scalars(select(ForwardTarget)).one()))
    assert KEY not in caplog.text
    world.answer = {"errcode": 0}
    for _ in range(9):
        world.add()
    assert world.hub.refused("POST", "/forwards", json=WECOM)["code"] == "forward_too_many"


def test_everybody_has_only_their_own(app: FastAPI, client: TestClient, world: World) -> None:
    mine, owner = world.add(), world.me
    add_member(app, world.hub.workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    assert world.hub.call("GET", "/forwards") == []
    for method, path in (("PATCH", ""), ("DELETE", ""), ("POST", "/test")):
        body = {"enabled": False} if method == "PATCH" else None
        refused = world.hub.refused(method, f"/forwards/{mine['id']}{path}", json=body)
        assert refused["code"] == "forward_target_not_found"
    world.add()
    world.tell(user=owner)
    assert world.after(minutes=6) == 1  # only to the owner's place
    login_owner(client)
    assert [t["id"] for t in world.hub.call("GET", "/forwards")] == [mine["id"]]
    world.hub.call("DELETE", f"/forwards/{mine['id']}", status=204)
    assert world.hub.call("GET", "/forwards") == []


def test_nobody_sends_messages_in_a_row_through_the_server(world: World) -> None:
    made = world.add()
    for _ in range(19):
        world.hub.call("POST", f"/forwards/{made['id']}/test")
    refused = world.hub.refused("POST", f"/forwards/{made['id']}/test")
    assert refused["status"] == 429 and refused["code"] == "too_many_requests"
