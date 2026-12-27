"""Members at the gateway: their own applications with the pools that were given to them, what they get to
know of the rest, and what ends when they go."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.errors import NotFound
from thingprism.modules.gateway.models import GatewayApp
from thingprism.modules.gateway.telling import TELLING
from thingprism.modules.identity import service as identity
from thingprism.modules.proxies import service as proxies
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.sharing import service as sharing
from thingprism.modules.sharing.schemas import ShareRef
from thingprism.modules.toolkit.models import ToolkitItem
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.models import UsageRecord
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role

from .conftest import add_member, login_as, login_owner
from .hub import Hub
from .llm_fakes import read_stream
from .test_gateway import OPENAI, Desk, desk, vendors
from .test_gateway_stopping import Asking, _pausing

__all__ = ["desk", "vendors"]


class Team:
    """An admin's keys in a pool, given to one member; another member has nothing."""

    def __init__(self, desk: Desk) -> None:
        self.desk, self.hub = desk, desk.hub
        account = desk.account("openai")
        desk.account("deepseek")
        desk.read_lists()
        body = {"name": "Team", "use": "gateway", "account_ids": [str(account)]}
        self.pool = self.hub.call("POST", "/pools", status=201, json=body)["id"]
        self.admins = desk.app(name="Of the admin")
        self.member = self._join("member@example.com")
        self.other = self._join("other@example.com")
        self.give("pool", self.pool)

    def _join(self, email: str) -> uuid.UUID:
        add_member(self.hub.app, self.hub.workspace_id, email, "member")
        login_as(self.hub.client, email)
        id = uuid.UUID(self.hub.client.get("/api/auth/me").json()["id"])
        login_owner(self.hub.client)
        return id

    def give(self, kind: Any, target: str | None = None) -> None:
        with self.hub.session() as session:
            ref = ShareRef(kind=kind, target_id=uuid.UUID(target) if target else None)
            sharing.give(session, self.hub.ws, self.member, ref, by=None)

    def as_member(self) -> None:
        login_as(self.hub.client, "member@example.com")

    def app(self) -> dict[str, Any]:
        self.as_member()
        body = {"name": "Mine", "pool_id": self.pool}
        return self.hub.call("POST", "/gateway/apps", status=201, json=body)


@pytest.fixture
def team(desk: Desk) -> Team:
    return Team(desk)


# ------------------------------------------------------------------ their own applications


def test_a_member_connects_an_application_to_a_pool_that_was_given_to_them(team: Team) -> None:
    app = team.app()
    assert team.desk.ask(app["key"]).status_code == 200 and team.desk.vendors.hosts == [OPENAI]
    unknown = team.desk.ask(app["key"], model="deepseek-flash")  # not in the pool
    assert unknown.status_code != 200 and team.desk.vendors.hosts == [OPENAI]
    hub = team.hub
    needed = hub.refused("POST", "/gateway/apps", json={"name": "x"})
    assert needed["code"] == "gateway_own_pool_needed"  # "every key" is not theirs to take
    assert (
        hub.refused("PATCH", f"/gateway/apps/{app['id']}", json={"pool_id": None})["code"] == needed["code"]
    )
    login_owner(hub.client)
    body = {"name": "Secret", "use": "gateway", "account_ids": []}
    hidden = hub.call("POST", "/pools", status=201, json=body)["id"]
    team.as_member()
    assert hub.refused("POST", "/gateway/apps", json={"name": "x", "pool_id": hidden})["status"] == 404


def test_everybody_sees_their_own(team: Team) -> None:
    hub, app = team.hub, team.app()
    team.desk.ask(app["key"])
    team.desk.ask(team.admins["key"])
    assert [a["name"] for a in hub.call("GET", "/gateway/apps")] == ["Mine"]
    assert [r["app_name"] for r in hub.call("GET", "/gateway/requests")] == ["Mine"]
    theirs = f"/gateway/apps/{team.admins['id']}"
    assert hub.call("GET", "/gateway/requests", params={"app_id": team.admins["id"]}) == []
    for method, path, body in (("PATCH", "", {"name": "x"}), ("POST", "/rotate", None), ("DELETE", "", None)):
        assert hub.refused(method, theirs + path, json=body)["status"] == 404
    sources = hub.call("GET", "/activity", params={"tz": "UTC"})["sources"]
    assert [s["name"] for s in sources if s["kind"] == "app"] == ["Mine"]
    hub.call("POST", f"/gateway/apps/{app['id']}/rotate")
    login_as(hub.client, "other@example.com")
    assert hub.call("GET", "/gateway/apps") == [] == hub.call("GET", "/gateway/requests")
    login_owner(hub.client)
    assert {a["name"] for a in hub.call("GET", "/gateway/apps")} == {"Mine", "Of the admin"}
    hub.call("DELETE", f"/gateway/apps/{app['id']}", status=204)


def test_the_events_go_to_the_same_people(team: Team, monkeypatch: pytest.MonkeyPatch) -> None:
    app = team.app()
    told: list[live.Told] = []
    monkeypatch.setattr(live.channel, "send", told.append)
    TELLING._apps.clear()

    def heard(key: str) -> set[tuple[str | None, uuid.UUID | None]]:
        told.clear()
        team.desk.ask(key)
        return {(t.permission, t.user_id) for t in told if t.event.kind.startswith("activity.")}  # type: ignore[attr-defined]

    assert heard(app["key"]) == {("gateway.manage", None), ("usage.read", team.member)}
    assert heard(team.admins["key"]) == {("gateway.manage", None)}


# ------------------------------------------------------------------ what ends it


def test_a_pool_that_is_taken_back(team: Team) -> None:
    app = team.app()
    with team.hub.session() as session:
        sharing.take_all(session, team.hub.ws, team.member)
    refused = team.desk.ask(app["key"])
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "gateway_pool_taken"
    assert not team.desk.vendors.asked and team.desk.ask(team.admins["key"]).status_code == 200


def test_an_admin_who_becomes_a_member_no_longer_has_every_key(team: Team) -> None:
    hub = team.hub
    hub.call("PATCH", f"/members/{team.member}", json={"role": "admin"})
    team.as_member()
    every = hub.call("POST", "/gateway/apps", status=201, json={"name": "Every key"})["key"]
    assert team.desk.ask(every).status_code == 200
    login_owner(hub.client)
    hub.call("PATCH", f"/members/{team.member}", json={"role": "member"})
    assert team.desk.ask(every).status_code == 403


def test_the_limit_of_a_member_counts_for_all_of_their_applications(team: Team) -> None:
    first, second = team.app(), team.app()
    login_owner(team.hub.client)
    with team.hub.session() as session:
        usage.set_limit(session, team.hub.ws, team.member, 200, own=True)
    assert [team.desk.ask(a["key"]).status_code for a in (first, second, first, second)] == [
        200,
        200,
        429,
        429,
    ]
    assert team.desk.ask(first["key"]).json()["error"]["code"] == "member_limit_reached"
    assert team.desk.ask(team.admins["key"]).status_code == 200


def test_who_leaves_loses_keys_and_running_answers(team: Team) -> None:
    app = team.app()
    team.desk.vendors.script(OPENAI, _pausing("chat"))
    asking = Asking(team.desk, app["key"], model="gpt-5.5")
    login_owner(team.hub.client)
    team.hub.call("DELETE", f"/members/{team.member}")
    assert "gateway_member_removed" in str(read_stream(asking.end().content)[-1][1])
    assert team.desk.ask(app["key"]).status_code == 401
    assert team.desk.ask(team.admins["key"]).status_code == 200


def test_a_removal_that_fails_stops_nothing(team: Team, monkeypatch: pytest.MonkeyPatch) -> None:
    def fails(*_: Any) -> None:
        raise RuntimeError("canary")

    app = team.app()
    monkeypatch.setattr(workspace, "_removed", [*workspace._removed, fails])
    login_owner(team.hub.client)
    quiet = TestClient(team.hub.app, raise_server_exceptions=False, cookies=team.hub.client.cookies)
    quiet.headers.update(team.hub.client.headers)
    path = f"/api/workspaces/{team.hub.workspace_id}/members/{team.member}"
    assert quiet.delete(path).status_code == 500
    assert team.desk.ask(app["key"]).status_code == 200


def test_how_long_an_answer_took_is_told(team: Team) -> None:
    team.desk.ask(team.app()["key"])
    with team.hub.session() as session:
        row = session.scalars(select(UsageRecord)).one()
        assert row.duration_ms is not None and row.duration_ms >= 0 and row.user_id == team.member
        assert session.scalars(select(GatewayApp).where(GatewayApp.name == "Mine")).one()


# ------------------------------------------------------------------ proxies and tools


def test_members_have_only_the_proxies_that_were_given_to_them(team: Team, hub: Hub) -> None:
    with hub.session() as session:
        for port, name in enumerate(("Given", "Other"), start=4711):
            row = Proxy(
                workspace_id=hub.ws, name=name, kind="socks5", host="proxy.example", port=port, state="ok"
            )
            row.username, row.exit_ip, row.exit_country = "canary-user", "203.0.113.5", "JP"
            row.exit_checked_at = utcnow()
            session.add(row)
        session.flush()
        ids = dict(session.execute(select(Proxy.name, Proxy.id)).tuples().all())
    team.give("proxy", str(ids["Given"]))
    assert len(hub.call("GET", "/proxies")) == 2
    team.as_member()
    (proxy,) = hub.call("GET", "/proxies")
    assert (proxy["name"], proxy["state"], proxy["exit"]["country"]) == ("Given", "ok", "JP")
    assert proxy == hub.call("GET", f"/proxies/{ids['Given']}") and "canary" not in str(proxy)
    assert hub.refused("GET", f"/proxies/{ids['Other']}")["status"] == 404
    assert hub.refused("GET", f"/proxies/{ids['Given']}/quality")["status"] == 403
    with hub.session() as session:
        user = identity.users_by_id(session, [team.member])[team.member]
        ctx = workspace.context(session, hub.ws, user, Role.MEMBER)
        found = [proxies.same_as(session, ctx, "Proxy.example", port, "canary-user") for port in (4711, 4712)]
        assert found == [ids["Given"], None]
        assert proxies.visible(session, ctx, ids["Given"]).id == ids["Given"]
        with pytest.raises(NotFound):
            proxies.visible(session, ctx, ids["Other"])
    login_as(hub.client, "other@example.com")
    assert hub.call("GET", "/proxies") == []


def test_the_teams_tools_only_for_whom_they_were_given_to(team: Team, hub: Hub) -> None:
    hub.computer()
    with hub.session() as session:
        row = ToolkitItem(workspace_id=hub.ws, kind="rule", name="Team rule", source="team", content="x")
        session.add(row)
        session.flush()
        id = str(row.id)

    def names() -> list[str]:
        return [item["name"] for item in hub.call("GET", "/toolkit")]

    assert names() == ["Team rule"]
    team.as_member()
    assert names() == [] and hub.refused("GET", f"/toolkit/{id}")["code"] == "toolkit_item_not_found"
    team.give("toolkit")
    assert names() == ["Team rule"] and hub.call("GET", f"/toolkit/{id}")["content"] == "x"
    assert hub.refused("DELETE", f"/toolkit/{id}")["status"] == 403
