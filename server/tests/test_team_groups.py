"""Team department groups: member assignment, inherited pool/proxy/toolkit shares, and group budgets."""

import uuid
from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient

from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.modules.sharing import service as sharing
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport

from .conftest import add_member, login_as
from .hub import Hub
from .together import at_once, meeting


def _member(hub: Hub, name: str) -> tuple[uuid.UUID, TestClient]:
    email = f"{name}@example.com"
    add_member(hub.app, hub.workspace_id, email, "member")
    members = hub.call("GET", "/members")
    uid = uuid.UUID(next(m["user_id"] for m in members if m["email"] == email))
    client = TestClient(hub.app)
    login_as(client, email)
    return uid, client


def _spend(hub: Hub, person: uuid.UUID, tokens: int, name: str) -> None:
    report = UsageReport(
        source="gateway",
        provider="openai",
        external_id=name,
        user_id=person,
        at=utcnow(),
        tokens=TokenCount.of(input=tokens, output=0),
    )
    hub.with_session(lambda s: usage.record(s, hub.ws, [report]))


def _look(hub: Hub, at: datetime | None = None) -> None:
    hub.with_session(lambda s: usage.tell(s, at or utcnow()))


def _notes(hub: Hub, client: TestClient | None = None) -> list[dict[str, Any]]:
    return hub.call("GET", "/notifications?category=member_limit", client=client)["items"]


def test_who_manages_the_team_hears_of_a_budget_in_time_and_once(hub: Hub) -> None:
    alice, alices = _member(hub, "alice")
    bob, _ = _member(hub, "bob")
    body = {"name": "研发", "monthly_tokens": 1000, "member_ids": [str(alice), str(bob)]}
    group = hub.call("POST", "/team/groups", status=201, json=body)

    def told() -> list[str]:
        _look(hub)
        _look(hub)
        return [note["title_reason"]["code"] for note in _notes(hub)]

    _spend(hub, alice, 799, "a")
    assert told() == []
    _spend(hub, bob, 41, "b")
    assert told() == ["note_group_near"], "what all of them have used together"
    [note] = _notes(hub)
    assert note["title_reason"]["params"] == {"name": "研发", "percent": 84}
    assert note["link"] == f"/w/{hub.workspace_id}/settings/team?tab=groups"
    _spend(hub, alice, 400, "c")
    assert told() == ["note_group_reached", "note_group_near"]
    assert _notes(hub)[0]["detail_reason"]["code"] == "note_group_waits"
    assert _notes(hub, alices) == [], "they learn it when they are stopped"

    # The same budget saved once more is not told again; another one is.
    path = f"/team/groups/{group['id']}"
    hub.call("PATCH", path, json={"name": "研发部", "monthly_tokens": 1000})
    assert len(told()) == 2
    hub.call("PATCH", path, json={"monthly_tokens": 1400})
    assert told()[0] == "note_group_near" and len(_notes(hub)) == 3


def test_a_budget_that_stops_nobody_is_told_as_that(hub: Hub) -> None:
    alice, _ = _member(hub, "alice")
    hub.call("PUT", "/team/settings", json={"member_tokens": None, "at_limit": "tell"})
    body = {"name": "研发", "monthly_tokens": 100, "member_ids": [str(alice)]}
    hub.call("POST", "/team/groups", status=201, json=body)
    _spend(hub, alice, 100, "a")
    _look(hub)
    [note] = _notes(hub)
    assert note["title_reason"]["code"] == "note_group_reached" and note["detail_reason"] is None


def test_a_new_month_begins_anew(hub: Hub) -> None:
    alice, _ = _member(hub, "alice")
    body = {"name": "研发", "monthly_tokens": 100, "member_ids": [str(alice)]}
    hub.call("POST", "/team/groups", status=201, json=body)
    _spend(hub, alice, 100, "a")
    _look(hub)
    with hub.session() as session:
        [budget] = sharing.group_budgets(session)
        assert not sharing.budget_told(session, budget, f"{utcnow():%Y-%m}", 80)
        assert sharing.budget_told(session, budget, "2099-01", 80), "at 80 % of the next month again"


def test_it_is_told_once_however_many_look(hub: Hub) -> None:
    alice, _ = _member(hub, "alice")
    body = {"name": "研发", "monthly_tokens": 100, "member_ids": [str(alice)]}
    group = hub.call("POST", "/team/groups", status=201, json=body)
    _spend(hub, alice, 90, "a")
    with meeting(hub.app, at="team_groups"):
        at_once(lambda: _look(hub), lambda: _look(hub))
    assert len(_notes(hub)) == 1

    # A budget that is raised at that moment is another one: what was found out is about the old one.
    with hub.session() as session:
        [before] = sharing.group_budgets(session)
    hub.call("PATCH", f"/team/groups/{group['id']}", json={"monthly_tokens": 1000})
    with hub.session() as session:
        assert not sharing.budget_told(session, before, f"{utcnow():%Y-%m}", 100)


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
