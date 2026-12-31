"""Team department groups: member assignment, inherited pool/proxy/toolkit shares, and group budgets."""

import uuid

from fastapi.testclient import TestClient

from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.modules.sharing import service as sharing
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport

from .conftest import add_member, login_as
from .hub import Hub


def _member(hub: Hub, name: str) -> tuple[uuid.UUID, TestClient]:
    email = f"{name}@example.com"
    add_member(hub.app, hub.workspace_id, email, "member")
    members = hub.call("GET", "/members")
    uid = uuid.UUID(next(m["user_id"] for m in members if m["email"] == email))
    client = TestClient(hub.app)
    login_as(client, email)
    return uid, client


def test_team_group_crud_inheritance_and_budget(hub: Hub) -> None:
    alice_id, alice_client = _member(hub, "alice")
    bob_id, _ = _member(hub, "bob")

    key_acc = hub.account("OpenAI Key", provider="openai")
    pool = hub.call("POST", "/pools", status=201, json={"name": "Eng Pool", "use": "gateway"})
    hub.call(
        "PUT",
        f"/pools/{pool['id']}/members",
        json=[{"account_id": str(key_acc), "backup": False, "paused": False}],
    )

    # Create Engineering department group with Alice & Bob and a 1000-token monthly budget.
    group = hub.call(
        "POST",
        "/team/groups",
        status=201,
        json={"name": "Engineering", "monthly_tokens": 1000, "member_ids": [str(alice_id), str(bob_id)]},
    )
    assert group["name"] == "Engineering"
    assert group["monthly_tokens"] == 1000
    assert set(group["member_ids"]) == {str(alice_id), str(bob_id)}

    # Share the gateway pool and toolkit with the group.
    hub.call(
        "PUT",
        f"/team/groups/{group['id']}/shares",
        status=204,
        json={"kind": "pool", "target_id": pool["id"], "shared": True},
    )
    hub.call(
        "PUT",
        f"/team/groups/{group['id']}/shares",
        status=204,
        json={"kind": "toolkit", "target_id": None, "shared": True},
    )

    # Both Alice and Bob inherit the pool and toolkit automatically through sharing.
    with hub.session() as session:
        assert uuid.UUID(pool["id"]) in sharing.targets(session, hub.ws, alice_id, "pool")
        assert sharing.has_toolkit(session, hub.ws, bob_id) is True

    # Member view (`GET /team/mine`) reflects inherited shares and live budget status.
    mine = hub.call("GET", "/team/mine", client=alice_client)
    assert any(s["kind"] == "pool" and s["target_id"] == pool["id"] for s in mine["shares"])
    assert any(s["kind"] == "toolkit" for s in mine["shares"])
    assert mine["stopped"] is None

    # Record 600 tokens for Alice and 500 tokens for Bob -> combined 1100 >= 1000 group budget!
    now = utcnow()
    with hub.session() as session:
        usage.record(
            session,
            hub.ws,
            [
                UsageReport(
                    source="gateway",
                    external_id="g-1",
                    at=now,
                    account_id=key_acc,
                    user_id=alice_id,
                    provider="openai",
                    model="gpt-5.5",
                    tokens=TokenCount.of(input=400, output=200),
                ),
                UsageReport(
                    source="gateway",
                    external_id="g-2",
                    at=now,
                    account_id=key_acc,
                    user_id=bob_id,
                    provider="openai",
                    model="gpt-5.5",
                    tokens=TokenCount.of(input=300, output=200),
                ),
            ],
        )
        session.commit()

    mine_after = hub.call("GET", "/team/mine", client=alice_client)
    assert mine_after["stopped"] is not None
    assert mine_after["stopped"]["code"] == "team_group_limit_reached"

    # Raising the group budget clears the block, and deleting the group revokes inherited shares.
    updated = hub.call(
        "PATCH",
        f"/team/groups/{group['id']}",
        json={"name": "Platform Eng", "monthly_tokens": 5000, "member_ids": [str(alice_id)]},
    )
    assert updated["name"] == "Platform Eng" and updated["used_tokens"] == 600
    assert hub.call("GET", "/team/mine", client=alice_client)["stopped"] is None

    hub.call("DELETE", f"/team/groups/{group['id']}", status=204)
    with hub.session() as session:
        assert sharing.targets(session, hub.ws, alice_id, "pool") == set()
        assert sharing.has_toolkit(session, hub.ws, alice_id) is False
