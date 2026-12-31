"""Custom workspace roles: CRUD, granular permission enforcement, owner guards and cleanup."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.reasons import reason
from thingprism.modules.devices.models import Device
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.models import Notification
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace import service as workspace

from .conftest import add_member, login_as
from .hub import Hub
from .test_gateway import Desk, desk, vendors
from .test_mcp import Client as McpClient

__all__ = ["desk", "vendors"]


def _member(hub: Hub, name: str, role: str = "member") -> tuple[uuid.UUID, TestClient]:
    email = f"{name}@example.com"
    add_member(hub.app, hub.workspace_id, email, role)
    members = hub.call("GET", "/members")
    uid = uuid.UUID(next(m["user_id"] for m in members if m["email"] == email))
    client = TestClient(hub.app)
    login_as(client, email)
    return uid, client


def test_custom_role_crud_enforcement_and_cleanup(hub: Hub) -> None:
    alice_id, alice = _member(hub, "alice", "member")
    _, admin_client = _member(hub, "carol", "admin")

    # Non-owners cannot create custom roles.
    hub.call(
        "POST",
        "/roles",
        client=admin_client,
        status=403,
        json={"name": "Nope", "permissions": ["proxies.read"]},
    )

    # What only owners have is in no custom role: who owns the workspace, and the accounts with their keys.
    for only_owners in ("workspace.owner", "accounts.export"):
        body = {"name": "Super", "permissions": ["accounts.read", only_owners]}
        refused = hub.refused("POST", "/roles", json=body)
        assert refused["code"] == "custom_role_invalid_permission" and "所有者" in refused["message"]
        assert refused["details"] == {"permissions": [only_owners]}

    # Create a "Proxy Operator" role that can manage proxies and read accounts, but cannot manage accounts.
    role = hub.call(
        "POST",
        "/roles",
        status=201,
        json={
            "name": "Proxy Operator",
            "description": "Manages proxies without touching team or accounts",
            "permissions": ["proxies.read", "proxies.manage", "accounts.read", "workspace.read"],
        },
    )
    assert role["name"] == "Proxy Operator"
    assert role["member_count"] == 0
    assert set(role["permissions"]) == {"proxies.read", "proxies.manage", "accounts.read", "workspace.read"}

    # Assign the custom role to Alice (owners only).
    hub.call(
        "PATCH",
        f"/members/{alice_id}",
        client=admin_client,
        status=403,
        json={"role": "member", "custom_role_id": role["id"]},
    )
    updated_member = hub.call(
        "PATCH",
        f"/members/{alice_id}",
        json={"role": "member", "custom_role_id": role["id"]},
    )
    assert updated_member["custom_role_id"] == role["id"]
    assert updated_member["custom_role_name"] == "Proxy Operator"

    # Alice's workspace permissions match the custom role exactly.
    ws = alice.get(f"/api/workspaces/{hub.workspace_id}").json()
    assert ws["custom_role_name"] == "Proxy Operator"
    assert set(ws["permissions"]) == {"proxies.read", "proxies.manage", "accounts.read", "workspace.read"}

    # Alice can create a proxy (proxies.manage), even though her base role is member!
    proxy = hub.call(
        "POST",
        "/proxies",
        client=alice,
        status=201,
        json={"name": "Ops Proxy", "kind": "http", "host": "203.0.113.10", "port": 8080},
    )
    assert proxy["name"] == "Ops Proxy"

    # Alice is blocked from actions not in her custom role (e.g. creating a pool or viewing logs).
    hub.call("POST", "/pools", client=alice, status=403, json={"name": "Blocked Pool", "use": "gateway"})
    hub.call("GET", "/logs", client=alice, status=403)

    # Team member list exposes custom role details, and roles list reports member_count=1.
    team_members = hub.call("GET", "/team/members")
    alice_row = next(m for m in team_members if m["user_id"] == str(alice_id))
    assert alice_row["custom_role_name"] == "Proxy Operator"
    roles_list = hub.call("GET", "/roles")
    assert roles_list[0]["member_count"] == 1

    late = hub.refused("PATCH", f"/roles/{role['id']}", json={"permissions": ["accounts.export"]})
    assert late["code"] == "custom_role_invalid_permission"

    # Updating the custom role's permissions takes effect immediately.
    edited = hub.call(
        "PATCH",
        f"/roles/{role['id']}",
        json={"permissions": ["proxies.read", "workspace.read"]},
    )
    assert edited["permissions"] == ["proxies.read", "workspace.read"]
    hub.call(
        "POST",
        "/proxies",
        client=alice,
        status=403,
        json={"name": "Denied Proxy", "kind": "http", "host": "203.0.113.11", "port": 8080},
    )

    # Deleting the custom role clears custom_role_id and restores Alice's base `member` permissions.
    hub.call("DELETE", f"/roles/{role['id']}", status=204)
    ws_after = alice.get(f"/api/workspaces/{hub.workspace_id}").json()
    assert ws_after["custom_role_id"] is None
    assert "logs.read" in ws_after["permissions"]
    assert "proxies.manage" not in ws_after["permissions"]


# ------------------------------------------------------------------ what goes on without them

# The page sends the role somebody has along with the custom one, so an admin came with ``admin``. Whatever
# asked for the bare role took them for an admin still.


def _limited(hub: Hub, user_id: uuid.UUID, base: str, *permissions: str) -> dict[str, Any]:
    body = {"name": f"R{uuid.uuid4().hex[:6]}", "permissions": list(permissions)}
    role = hub.call("POST", "/roles", status=201, json=body)
    hub.call("PATCH", f"/members/{user_id}", json={"role": base, "custom_role_id": role["id"]})
    return role


def _ask(client: TestClient, key: str) -> int:
    body = {"model": "gpt-5.5", "messages": [{"role": "user", "content": "hi"}]}
    return client.post(
        "/v1/chat/completions", json=body, headers={"authorization": f"Bearer {key}"}
    ).status_code


def test_the_keys_of_an_admin_do_no_more_than_their_custom_role(desk: Desk) -> None:
    hub = desk.hub
    desk.account("openai")
    desk.read_lists()
    carol_id, carol = _member(hub, "carol", "admin")
    every = hub.call("POST", "/gateway/apps", client=carol, status=201, json={"name": "All", "mcp": True})
    outside = TestClient(hub.app)
    assert _ask(outside, every["key"]) == 200
    mcp = McpClient(hub.app, every["key"])
    assert "list_accounts" in mcp.tools()

    _limited(hub, carol_id, "admin", "proxies.read", "gateway.read", "gateway.connect")
    assert _ask(outside, every["key"]) == 403, "every key is not theirs to use any more"
    assert "list_accounts" not in mcp.tools(), "over MCP they see what they see on the pages"


def test_a_custom_role_that_manages_the_gateway_really_does(desk: Desk) -> None:
    hub = desk.hub
    desk.account("openai")
    desk.read_lists()
    dan_id, dan = _member(hub, "dan")
    _limited(hub, dan_id, "member", "gateway.read", "gateway.connect", "gateway.manage")
    app = hub.call("POST", "/gateway/apps", client=dan, status=201, json={"name": "All"})
    assert _ask(TestClient(hub.app), app["key"]) == 200


def test_who_loses_the_gateway_by_a_custom_role_is_not_answered(desk: Desk) -> None:
    hub = desk.hub
    account = desk.account("openai")
    desk.read_lists()
    eve_id, eve = _member(hub, "eve")
    body = {"name": "Team", "use": "gateway", "account_ids": [str(account)]}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    given = {"kind": "pool", "target_id": pool, "user_id": str(eve_id), "shared": True}
    hub.call("PUT", "/team/shares", status=204, json=given)
    app = hub.call("POST", "/gateway/apps", client=eve, status=201, json={"name": "Mine", "pool_id": pool})
    outside = TestClient(hub.app)
    assert _ask(outside, app["key"]) == 200
    _limited(hub, eve_id, "member", "accounts.read", "gateway.read")
    assert _ask(outside, app["key"]) == 403


def test_a_proxy_is_withheld_from_an_admin_who_manages_none(hub: Hub) -> None:
    fred_id, _ = _member(hub, "fred", "admin")
    body = {"name": "P", "kind": "http", "host": "203.0.113.10", "port": 8080}
    proxy = uuid.UUID(hub.call("POST", "/proxies", status=201, json=body)["id"])
    with hub.session() as session:
        assert proxies.withheld(session, hub.ws, {(fred_id, proxy)}) == {}
    _limited(hub, fred_id, "admin", "accounts.read", "accounts.use")
    with hub.session() as session:
        assert (
            proxies.withheld(session, hub.ws, {(fred_id, proxy)})[fred_id, proxy].code == "proxy_not_shared"
        )


def test_an_admin_with_a_custom_role_is_none_underneath(hub: Hub) -> None:
    """Deleting the role that limits somebody would make them an admin again, without a word."""
    kim_id, kim = _member(hub, "kim", "admin")
    role = _limited(hub, kim_id, "admin", "accounts.read", "instances.use")
    [shown] = [m for m in hub.call("GET", "/members") if m["user_id"] == str(kim_id)]
    assert (shown["role"], shown["custom_role_id"]) == ("member", role["id"])
    hub.call("DELETE", f"/roles/{role['id']}", status=204)
    held = kim.get(f"/api/workspaces/{hub.workspace_id}").json()["permissions"]
    assert "accounts.use" in held and "accounts.manage" not in held


def test_who_looks_after_something_hears_of_it(hub: Hub) -> None:
    """By the right it takes, not by what the role is called."""
    lea_id, lea = _member(hub, "lea")
    max_id, max_ = _member(hub, "max")
    _member(hub, "ned")
    _limited(hub, lea_id, "member", "proxies.read", "proxies.manage")
    _limited(hub, max_id, "member", "accounts.read", "accounts.manage", "workspace.members")

    def told(category: Category) -> set[uuid.UUID]:
        with hub.session() as session:
            title = reason("note_quota_back", name="x")
            notifications.notify_admins(session, hub.ws, category, title=title)
        with hub.session() as session:
            found = select(Notification.user_id).where(Notification.category == category.value)
            return set(session.scalars(found))

    owner = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    assert told(Category.PROXY_PROBLEM) == {owner, lea_id}
    assert told(Category.SIGN_IN_NEEDED) == {owner, max_id}
    assert told(Category.MEMBER_LIMIT) == {owner}

    def offered(client: TestClient) -> set[str]:
        shown = hub.call("GET", "/notifications/preferences", client=client)["categories"]
        return {c["key"] for c in shown} & {"proxy_problem", "member_joined"}

    assert (offered(lea), offered(max_)) == ({"proxy_problem"}, {"member_joined"})


# ------------------------------------------------------------------ inviting


def test_a_link_ends_with_the_right_to_invite(hub: Hub) -> None:
    gina_id, gina = _member(hub, "gina", "admin")
    link = hub.call("POST", "/invitations", client=gina, status=201, json={"role": "member"})
    assert gina.get(f"/api/invitations/{link['token']}").json()["status"] == "pending"
    _limited(hub, gina_id, "admin", "accounts.read", "workspace.read")
    assert gina.get(f"/api/invitations/{link['token']}").json()["status"] == "revoked"


def test_whoever_may_only_invite_promises_nothing(hub: Hub) -> None:
    """Else they would invite a second address of their own and give it what they do not have."""
    hugo_id, hugo = _member(hub, "hugo")
    pool = hub.call("POST", "/pools", status=201, json={"name": "Team", "use": "gateway"})["id"]
    _limited(hub, hugo_id, "member", "workspace.read", "workspace.members")
    promised = {"role": "member", "shares": [{"kind": "pool", "target_id": pool}]}
    hub.call("POST", "/invitations", client=hugo, status=403, json=promised)
    hub.call("POST", "/invitations", client=hugo, status=403, json={"role": "admin"})
    link = hub.call("POST", "/invitations", client=hugo, status=201, json={"role": "member"})
    assert hugo.get(f"/api/invitations/{link['token']}").json()["status"] == "pending", "a right that works"


# ------------------------------------------------------------------ what they had running


@pytest.mark.parametrize("how", ["given one", "it is changed", "it is deleted"])
def test_what_somebody_had_running_ends_when_they_only_look(hub: Hub, how: str) -> None:
    ida_id, _ = _member(hub, "ida", "viewer" if how == "it is deleted" else "member")
    role = None
    if how != "given one":
        base = "viewer" if how == "it is deleted" else "member"
        role = _limited(hub, ida_id, base, "instances.read", "instances.use")
    with hub.session() as session:
        session.add(Device(workspace_id=hub.ws, kind="remote", name="Laptop", owner_id=ida_id))
    if role is None:
        _limited(hub, ida_id, "member", "accounts.read")
    elif how == "it is changed":
        hub.call("PATCH", f"/roles/{role['id']}", json={"permissions": ["instances.read"]})
    else:
        hub.call("DELETE", f"/roles/{role['id']}", status=204)
    with hub.session() as session:
        assert session.scalars(select(Device).where(Device.owner_id == ida_id)).all() == []


def test_a_role_that_keeps_the_work_disconnects_nothing(hub: Hub) -> None:
    jack_id, _ = _member(hub, "jack")
    with hub.session() as session:
        session.add(Device(workspace_id=hub.ws, kind="remote", name="Laptop", owner_id=jack_id))
    role = _limited(hub, jack_id, "member", "instances.read", "instances.use")
    hub.call("PATCH", f"/roles/{role['id']}", json={"permissions": ["instances.use", "logs.read"]})
    with hub.session() as session:
        assert len(session.scalars(select(Device).where(Device.owner_id == jack_id)).all()) == 1
        assert workspace.held_by(session, hub.ws, jack_id) == {"instances.use", "logs.read"}
