"""Custom workspace roles: CRUD, granular permission enforcement, owner guards and cleanup."""

import uuid

from fastapi.testclient import TestClient

from .conftest import add_member, login_as
from .hub import Hub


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

    # Custom roles can never grant workspace.owner.
    hub.call(
        "POST",
        "/roles",
        status=409,
        json={"name": "Super", "permissions": ["workspace.owner"]},
    )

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
