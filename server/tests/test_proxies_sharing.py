"""Whose a proxy is: what members get to know of one that was given to them, what happens when it is taken
back, and that the admins hear in time when one ends."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, NotFound
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.accounts.schemas import AccountUpdate
from thingprism.modules.identity import service as identity
from thingprism.modules.notifications.models import Notification
from thingprism.modules.proxies import expiring, service
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.sharing import service as sharing
from thingprism.modules.sharing.schemas import ShareRef
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role

from .conftest import add_member, login_as, login_owner
from .hub import Hub

HOST, EXIT = "canary-host.example", "203.0.113.5"


def _proxy(hub: Hub, name: str = "", port: int = 4711, **more: Any) -> str:
    with hub.session() as session:
        row = Proxy(workspace_id=hub.ws, name=name or f"{HOST}:{port}", kind="socks5", host=HOST, port=port)
        row.auto_named, row.username, row.state = not name, "canary-user", "ok"
        if name:
            row.exit_ip, row.exit_country, row.exit_isp = EXIT, "JP", "canary-isp"
            row.exit_checked_at = utcnow()
        for field, value in more.items():
            setattr(row, field, value)
        session.add(row)
        session.flush()
        return str(row.id)


@pytest.fixture
def member(hub: Hub) -> uuid.UUID:
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    login_as(hub.client, "member@example.com")
    id = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    login_owner(hub.client)
    return id


def _give(hub: Hub, member: uuid.UUID, proxy_id: str) -> None:
    with hub.session() as session:
        sharing.give(session, hub.ws, member, ShareRef(kind="proxy", target_id=uuid.UUID(proxy_id)), by=None)


def _names(hub: Hub) -> list[str]:
    return [proxy["name"] for proxy in hub.call("GET", "/proxies")]


# ------------------------------------------------------------------ who has it, and what they know


def test_members_use_a_proxy_without_knowing_where_it_is(hub: Hub, member: uuid.UUID) -> None:
    moved = {"ip": EXIT, "country": "SG", "city": None, "isp": "canary-isp", "timezone": None, "locale": None}
    given, other = _proxy(hub, "Given", pending_exit=moved), _proxy(hub, "Other", 4712)
    _give(hub, member, given)
    (known, _) = hub.call("GET", "/proxies")
    assert (known["host"], known["port"], known["exit"]["ip"]) == (HOST, 4711, EXIT)
    login_as(hub.client, "member@example.com")
    (proxy,) = hub.call("GET", "/proxies")
    assert proxy == hub.call("GET", f"/proxies/{given}")
    assert (proxy["name"], proxy["state"], proxy["exit"]["country"]) == ("Given", "ok", "JP")
    assert proxy["pending_exit"]["country"] == "SG" and proxy["accounts"] == 0
    assert not any(word in str(proxy) for word in ("canary", EXIT, "4711"))
    assert hub.refused("GET", f"/proxies/{other}")["status"] == 404
    assert hub.refused("GET", f"/proxies/{given}/quality")["status"] == 403


def test_the_address_is_not_told_as_a_name_or_a_reason_either(hub: Hub, member: uuid.UUID) -> None:
    _give(hub, member, id := _proxy(hub, state="down"))
    assert _names(hub) == [f"{HOST}:4711"]  # nobody has named it, and it has not worked yet
    login_as(hub.client, "member@example.com")
    assert _names(hub) == ["SOCKS5 · 4711"]
    with hub.session() as session:
        why = service.blocked(session, uuid.UUID(id))
        assert why is not None and HOST not in str(why)


def test_who_looks_after_the_others(hub: Hub, member: uuid.UUID) -> None:
    given, other = _proxy(hub, "Given"), _proxy(hub, "Other", 4712)
    _give(hub, member, given)
    with hub.session() as session:
        user = identity.users_by_id(session, [member])[member]
        ctx = workspace.context(session, hub.ws, user, Role.MEMBER)
        same = [
            service.same_as(session, ctx, HOST.upper(), port, "canary-user") for port in (4711, 4712, 4713)
        ]
        assert same == [uuid.UUID(given), None, None]
        assert service.visible(session, ctx, uuid.UUID(given)).name == "Given"
        with pytest.raises(NotFound):
            service.visible(session, ctx, uuid.UUID(other))


# ------------------------------------------------------------------ given and taken back


def test_taken_back_means_standing_still(hub: Hub, member: uuid.UUID) -> None:
    given, other = (uuid.UUID(_proxy(hub, name, port)) for name, port in (("Given", 4711), ("Other", 4712)))
    _give(hub, member, str(given))
    stranger = uuid.uuid4()
    with hub.session() as session:
        owner = session.scalars(select(Notification.user_id)).first() or next(
            id for id, role in workspace.member_ids(session, hub.ws).items() if role == Role.OWNER
        )
        uses = [(member, given), (member, other), (owner, other), (stranger, given)]
        found = service.withheld(session, hub.ws, uses)
        assert found.keys() == {(member, other), (stranger, given)}
        assert {why.code for why in found.values()} == {"proxy_not_shared"}
        sharing.take_all(session, hub.ws, member)
        assert (member, given) in service.withheld(session, hub.ws, uses)
        assert service.withheld(session, hub.ws, []) == {}


def test_an_account_stands_still_when_its_proxy_was_taken_back(hub: Hub, member: uuid.UUID) -> None:
    given, other = _proxy(hub, "Given"), _proxy(hub, "Other", 4712)
    _give(hub, member, given)
    here, proxy_id = hub.computer(owner_id=member), uuid.UUID(given)
    account = hub.account("Mine", computer=here, owner_id=member, proxy_id=proxy_id)
    box = hub.app.state.secret_box

    def why() -> str | None:
        with hub.session() as session:
            row = session.get_one(Account, account)
            found = accounts.states(session, [row], utcnow())[account].why_not(utcnow())
            try:
                assert accounts.tool_spec(session, box, account).proxy is not None  # never without it
            except Conflict as exc:
                assert found is not None and exc.code == found.code
            return found.code if found is not None else None

    assert why() is None
    with hub.session() as session:
        sharing.take_all(session, hub.ws, member)
    assert why() == "proxy_not_shared"
    # Everything else about the account can still be changed, but it cannot go to one they were not given.
    with hub.session() as session:
        user = identity.users_by_id(session, [member])[member]
        ctx = workspace.context(session, hub.ws, user, Role.MEMBER)
        same = AccountUpdate(name="Still mine", proxy_id=proxy_id)
        assert accounts.update(session, ctx, account, same, box).name == "Still mine"
        with pytest.raises(NotFound):
            accounts.update(session, ctx, account, AccountUpdate(proxy_id=uuid.UUID(other)), box)
    _give(hub, member, given)
    assert why() is None


def test_the_default_proxy_is_for_everybody(hub: Hub, member: uuid.UUID) -> None:
    usual = _proxy(hub, "Usual")
    _proxy(hub, "Other", 4712)
    settings = hub.call("GET", "/proxy-settings") | {"default_proxy_id": usual}
    hub.call("PUT", "/proxy-settings", json=settings)
    login_as(hub.client, "member@example.com")
    assert _names(hub) == ["Usual"]
    with hub.session() as session:
        assert service.withheld(session, hub.ws, [(member, uuid.UUID(usual))]) == {}


# ------------------------------------------------------------------ the end of what was rented


def _said(hub: Hub) -> list[tuple[str, bool]]:
    with hub.session() as session:
        rows = session.scalars(select(Notification).order_by(Notification.created_at, Notification.id))
        return [(row.title, row.settled_at is not None) for row in rows]


def test_the_admins_hear_in_time_that_a_proxy_ends(hub: Hub, client: TestClient) -> None:
    today = utcnow().date()
    id = _proxy(hub, "Rented", expires_on=today + timedelta(days=3))
    _proxy(hub, "Unused", 4712, expires_on=today)

    def look(days: int = 0) -> None:
        with hub.session() as session:
            expiring.tell(session, utcnow() + timedelta(days=days))

    look()
    assert _said(hub) == []  # nobody uses them
    account = hub.account("Mine", computer=hub.computer())
    with hub.session() as session:
        session.execute(update(Account).where(Account.id == account).values(proxy_id=uuid.UUID(id)))
    look(-1)
    assert _said(hub) == []
    look()
    look(1)
    assert _said(hub) == [("代理「Rented」3 天后到期", False)]  # once
    later = (today + timedelta(days=30)).isoformat()
    hub.call("PATCH", f"/proxies/{id}", json={"expires_on": later})
    assert _said(hub) == [("代理「Rented」3 天后到期", True)]
    hub.call("PATCH", f"/proxies/{id}", json={"expires_on": (today + timedelta(days=1)).isoformat()})
    hub.call("PATCH", f"/proxies/{id}", json={"expires_on": None})
    assert _said(hub)[1:] == [("代理「Rented」明天到期", True)]
    look(-1)
    look(60)
    assert len(_said(hub)) == 2
