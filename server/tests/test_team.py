"""Teams (modules/team, modules/sharing, modules/usage/limits.py and team.py): what belongs to one person
and stays theirs, what is shared, how much of it, what is taken back when somebody goes, and who used
what for how long."""

import csv
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts import sign_ins
from thingprism.modules.accounts.models import Account
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.devices.models import Device
from thingprism.modules.pools import service as pools
from thingprism.modules.sharing.models import Share
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport
from thingprism.modules.usage.team import covered

from .conftest import OWNER, add_member, login_as
from .hub import GOOD_KEY, KEY_PROVIDER, OTHER_TOOL, TOOL, Computer, Hub

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


class Person:
    def __init__(self, hub: Hub, name: str, role: str) -> None:
        self.hub, self.email = hub, f"{name}@example.com"
        add_member(hub.app, hub.workspace_id, self.email, role)
        members = hub.call("GET", "/members")
        self.id = uuid.UUID(next(m["user_id"] for m in members if m["email"] == self.email))
        self.client = TestClient(hub.app)
        login_as(self.client, self.email)

    def call(self, method: str, path: str, **more: Any) -> Any:
        return self.hub.call(method, path, client=self.client, **more)

    def refused(self, method: str, path: str, **more: Any) -> dict[str, Any]:
        return self.hub.refused(method, path, client=self.client, **more)


@pytest.fixture
def admin(hub: Hub) -> Person:
    return Person(hub, "admin", "admin")


@pytest.fixture
def member(hub: Hub) -> Person:
    return Person(hub, "member", "member")


def owner_id(hub: Hub) -> uuid.UUID:
    return uuid.UUID(next(m["user_id"] for m in hub.call("GET", "/members") if m["email"] == OWNER["email"]))


def api_pool(hub: Hub, name: str = "API 池") -> tuple[str, uuid.UUID]:
    account = hub.account("公司", provider=KEY_PROVIDER)
    body = {"name": name, "use": "gateway", "account_ids": [str(account)]}
    return hub.call("POST", "/pools", status=201, json=body)["id"], account


def told(hub: Hub, person: Person) -> dict[str, Any]:
    """What the page of the team says about somebody."""
    return next(m for m in hub.call("GET", "/team/members") if m["user_id"] == str(person.id))


def share(hub: Hub, person: Person, kind: str, target: str | None = None, shared: bool = True) -> None:
    body = {"kind": kind, "target_id": target, "user_id": str(person.id), "shared": shared}
    hub.call("PUT", "/team/shares", status=204, json=body)


# ---------------------------------------------------------------- what belongs to one person


def test_nobody_learns_of_an_account_that_belongs_to_somebody_else(hub: Hub, admin: Person) -> None:
    secret = "陈伟的私人账号"
    mine = hub.account(secret, owner_id=owner_id(hub), email="chen.private@example.com")
    shared = hub.account("公司", provider=KEY_PROVIDER)
    hub.quota(mine, 3, 3)
    body = {"name": f"{secret}的号池", "provider": TOOL, "account_ids": [str(mine)]}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    hub.call("PATCH", f"/accounts/{mine}", json={"note": "x"})
    at = utcnow()
    count = TokenCount.of(input=77, output=0)
    report = UsageReport(source="tool", provider=TOOL, external_id="a", at=at, tokens=count, account_id=mine)
    hub.with_session(
        lambda s: usage.record(s, hub.ws, [report.model_copy(update={"project": f"~/{secret}"})])
    )
    assert len(hub.call("GET", "/accounts")) == 2, "the owner sees both"

    everything = {
        path: admin.call("GET", path)
        for path in (
            "/accounts",
            "/pools",
            "/usage?days=7",
            "/audit",
            "/logs?limit=200",
            "/notifications",
            "/team/members",
            "/team/shares",
            "/team/usage",
            "/activity",
            "/todo",
        )
    }
    everything["export"] = (
        admin.call("GET", "/accounts/export").text + admin.call("GET", "/usage/export").text
    )
    for where, answer in everything.items():
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        for what in (secret, "chen.private", str(mine), pool):
            assert what not in text, f"{where} tells an admin of {what}"
    assert [a["id"] for a in everything["/accounts"]] == [str(shared)]
    assert everything["/usage?days=7"]["total"]["total"] == 0

    for method, path, more in (
        ("GET", f"/accounts/{mine}", {}),
        ("PATCH", f"/accounts/{mine}", {"json": {"name": "x"}}),
        ("DELETE", f"/accounts/{mine}", {}),
        ("POST", f"/accounts/{mine}/refresh", {}),
        ("POST", f"/accounts/{mine}/otp/code", {}),
        ("GET", f"/accounts/{mine}/actions", {}),
        ("POST", "/sign-ins", {"json": {"provider": TOOL, "method": "browser", "account_id": str(mine)}}),
        ("GET", f"/pools/{pool}", {}),
        ("DELETE", f"/pools/{pool}", {}),
        ("GET", f"/pools/{pool}/events", {}),
    ):
        assert admin.refused(method, path, **more)["status"] == 404, f"{method} {path}"
    batch = admin.call("POST", "/accounts/batch", json={"ids": [str(mine)], "action": "delete"})
    assert batch["done"] == [] and hub.row(mine).name == secret
    [told] = [m for m in admin.call("GET", "/team/members") if m["email"] == OWNER["email"]]
    assert told["private_accounts"] == 1, "that there is one, and nothing else about it"


def test_an_account_belongs_to_whoever_signs_it_in(hub: Hub, admin: Person) -> None:
    hub.computer("laptop", owner_id=admin.id, embedded=False)
    body = {"provider": TOOL, "method": "browser", "name": "甲"}
    begun = admin.call("POST", "/sign-ins", status=201, json=body)
    assert hub.refused("GET", f"/sign-ins/{begun['id']}")["status"] == 404, "its link and code are theirs too"
    with hub.session() as session:
        device = session.scalars(select(Device)).one()
        sign_ins.progress(session, device, begun["id"], {"state": "done", "identity": {"key": "k1"}})
    assert hub.row(begun["account_id"]).owner_id == admin.id
    assert hub.call("GET", "/accounts") == [] and len(admin.call("GET", "/accounts")) == 1
    notes = hub.call("GET", "/notifications")["items"]
    with hub.session() as session:
        row = session.get_one(Account, uuid.UUID(begun["account_id"]))
        accounts.set_status(session, row, AccountStatus.NEEDS_LOGIN)
    assert hub.call("GET", "/notifications")["items"] == notes, "only its owner is told"
    assert admin.call("GET", "/notifications?category=sign_in_needed")["items"]


def test_two_people_may_have_the_same_account_without_knowing_it(hub: Hub, admin: Person) -> None:
    """Both have a login of one tool under one account of the workspace's: neither takes the other's."""
    hub.computer()
    hub.computer("laptop", owner_id=admin.id, embedded=False)
    key = hub.account("公司", provider=KEY_PROVIDER)
    first = {"provider": TOOL, "method": "browser", "account_id": str(key)}
    mine = hub.call("POST", "/sign-ins", status=201, json=first)["account_id"]
    theirs = admin.call("POST", "/sign-ins", status=201, json=first)["account_id"]
    assert mine != theirs and hub.row(mine).identity_id == key != hub.row(theirs).identity_id


# ---------------------------------------------------------------- sharing


def test_a_pool_of_keys_is_shared_and_taken_back(hub: Hub, member: Person) -> None:
    pool, _ = api_pool(hub)
    assert member.call("GET", "/pools") == []
    assert member.refused("GET", f"/pools/{pool}")["status"] == 404

    def may() -> bool:
        return hub.with_session(lambda s: pools.open_to(s, hub.ws, member.id, uuid.UUID(pool)))

    assert may() is False
    for _ in range(2):  # saying it twice changes nothing
        share(hub, member, "pool", pool)
    assert [p["name"] for p in member.call("GET", "/pools")] == ["API 池"] and may() is True
    [thing] = [t for t in hub.call("GET", "/team/shares") if t["kind"] == "pool"]
    assert thing["user_ids"] == [str(member.id)]
    assert member.call("GET", "/team/mine")["shares"][0]["name"] == "API 池"
    assert GOOD_KEY not in json.dumps(member.call("GET", "/accounts"))
    share(hub, member, "pool", pool, shared=False)
    assert member.call("GET", "/pools") == [] and may() is False
    actions = [e["action"] for e in hub.call("GET", "/audit")["items"]]
    assert actions.count("team.shared") == actions.count("team.unshared") == 1


def test_a_subscription_of_a_person_is_not_shared(hub: Hub, member: Person) -> None:
    mine = hub.account("我的", owner_id=owner_id(hub))
    body = {"name": "我的池", "provider": TOOL, "account_ids": [str(mine)]}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    asked = {"kind": "pool", "target_id": pool, "user_id": str(member.id), "shared": True}
    assert hub.refused("PUT", "/team/shares", json=asked)["code"] == "share_personal"


def test_what_cannot_be_given(hub: Hub, member: Person) -> None:
    viewer, (pool, _) = Person(hub, "viewer", "viewer"), api_pool(hub)

    def ask(person: Person | uuid.UUID, kind: str, target: str | None) -> str:
        user = person.id if isinstance(person, Person) else person
        body = {"kind": kind, "target_id": target, "user_id": str(user), "shared": True}
        return hub.refused("PUT", "/team/shares", json=body)["code"]

    assert ask(viewer, "pool", pool) == "share_viewer"
    assert ask(uuid.uuid4(), "pool", pool) == "member_not_found"
    assert ask(member, "pool", str(uuid.uuid4())) == "pool_not_found"
    assert ask(member, "proxy", str(uuid.uuid4())) == ask(member, "pool", None) == "share_target_gone"
    assert member.refused("PUT", "/team/shares", json={})["code"] == "permission_denied"
    share(hub, member, "toolkit")
    assert told(hub, member)["shares"] == [{"kind": "toolkit", "target_id": None}]


def test_an_invitation_gives_what_it_promised(hub: Hub) -> None:
    pool, _ = api_pool(hub)
    gone = {"kind": "pool", "target_id": str(uuid.uuid4())}
    shares = [{"kind": "pool", "target_id": pool}, gone, {"kind": "toolkit"}]
    invited = hub.call("POST", "/invitations", status=201, json={"role": "member", "shares": shares})
    account = {"email": "new@example.com", "display_name": "新人", "password": "a long password 1"}
    client = TestClient(hub.app)
    joined = client.post(f"/api/invitations/{invited['token']}/accept", json=account)
    assert joined.status_code == 200, joined.text
    mine = hub.call("GET", "/team/mine", client=client)
    assert sorted(s["kind"] for s in mine["shares"]) == ["pool", "toolkit"]


# ---------------------------------------------------------------- seats


def take_seat(hub: Hub, person: Person, seat: str, computer: Computer) -> uuid.UUID:
    body = {"provider": TOOL, "method": "browser", "seat_id": seat, "device_id": str(computer.id)}
    begun = person.call("POST", "/sign-ins", status=201, json=body)
    with hub.session() as session:
        device = session.get_one(Device, computer.id)
        sign_ins.progress(
            session, device, begun["id"], {"state": "done", "identity": {"email": person.email}}
        )
    return uuid.UUID(begun["account_id"])


def test_a_seat_is_for_one_person_who_signs_in_with_it(hub: Hub, member: Person) -> None:
    body = {"provider": TOOL, "name": "ChatGPT Team", "places": 1}
    seat = hub.call("POST", "/team/seats", status=201, json=body)["id"]
    signing = {"provider": TOOL, "method": "browser", "seat_id": seat}
    assert member.refused("POST", "/sign-ins", json=signing)["code"] == "seat_not_yours"
    share(hub, member, "seat", seat)
    other = Person(hub, "other", "member")
    full = {"kind": "seat", "target_id": seat, "user_id": str(other.id), "shared": True}
    assert hub.refused("PUT", "/team/shares", json=full)["code"] == "seats_taken"
    assert (
        member.refused("POST", "/sign-ins", json={**signing, "provider": OTHER_TOOL})["code"]
        == "seat_other_vendor"
    )
    assert (
        member.refused("POST", "/sign-ins", json={"provider": TOOL, "method": "browser"})["code"]
        == "permission_denied"
    )

    laptop = hub.computer("笔记本", owner_id=member.id, embedded=False)
    account = take_seat(hub, member, seat, laptop)
    hub.quota(account, 62, 80)

    assert member.call("GET", "/team/mine")["shares"][0]["account_id"] == str(account)
    [shown] = told(hub, member)["seats"]
    assert (shown["name"], shown["signed_in"], shown["remaining"]) == ("ChatGPT Team", True, 62)
    assert hub.call("GET", "/accounts") == [], "how they call it and what they do with it stays theirs"
    assert take_seat(hub, member, seat, laptop) == account, "signing in again is the same account"
    assert hub.refused("DELETE", f"/team/seats/{seat}")["code"] == "seats_in_use"
    assert hub.refused("PATCH", f"/team/seats/{seat}", json={"places": 0})["status"] == 422

    laptop.commands()
    share(hub, member, "seat", seat, shared=False)

    assert laptop.command("forget_account").payload["account_id"] == str(account), "it is signed out there"
    assert member.call("GET", "/accounts") == []
    hub.call("DELETE", f"/team/seats/{seat}", status=204)


# ---------------------------------------------------------------- limits


def spend(hub: Hub, person: Person, tokens: int, name: str, **more: Any) -> None:
    more.setdefault("at", utcnow())
    count = TokenCount.of(input=tokens, output=0)
    report = UsageReport(
        source="gateway", provider=KEY_PROVIDER, external_id=name, user_id=person.id, tokens=count, **more
    )
    hub.with_session(lambda s: usage.record(s, hub.ws, [report]))


def stopped(hub: Hub, person: Person) -> str | None:
    why = hub.with_session(lambda s: usage.limit_reached(s, hub.ws, person.id, utcnow()))
    return why.code if why else None


def test_a_member_uses_up_to_their_limit(hub: Hub, member: Person) -> None:
    pool, _ = api_pool(hub)
    share(hub, member, "pool", pool)
    assert stopped(hub, member) is None, "no limit until somebody sets one"
    hub.call("PUT", "/team/settings", json={"member_tokens": 1000, "at_limit": "stop"})
    spend(hub, member, 900, "a")
    spend(hub, member, 5000, "last month", at=utcnow().replace(day=1) - timedelta(days=1))
    assert stopped(hub, member) is None
    spend(hub, member, 100, "b")
    assert stopped(hub, member) == "member_limit_reached"
    mine = member.call("GET", "/team/mine")
    assert (mine["tokens"], mine["limit"], mine["stopped"]["code"]) == (1000, 1000, "member_limit_reached")

    path = f"/team/members/{member.id}/limit"
    hub.call("PUT", path, status=204, json={"tokens": 2000})
    assert stopped(hub, member) is None
    shown = told(hub, member)
    assert (shown["tokens"], shown["limit"], shown["own_limit"]) == (1000, 2000, True)
    hub.call("PUT", path, status=204, json={"tokens": None})
    assert stopped(hub, member) is None, "no limit for them"
    hub.call("PUT", path, status=204, json={"own": False})
    assert stopped(hub, member) == "member_limit_reached", "back to what everybody has"
    hub.call("PUT", "/team/settings", json={"member_tokens": 1000, "at_limit": "tell"})
    assert stopped(hub, member) is None, "it is only said"


def test_it_is_said_in_time_and_once(hub: Hub, member: Person) -> None:
    hub.call("PUT", "/team/settings", json={"member_tokens": 1000})

    def notes(client: TestClient | None) -> list[str]:
        items = hub.call("GET", "/notifications?category=member_limit", client=client)["items"]
        return [n["title_reason"]["code"] for n in items]

    def look() -> None:
        for _ in range(2):
            hub.with_session(lambda s: usage.tell(s, utcnow()))

    spend(hub, member, 799, "a")
    look()
    assert notes(member.client) == notes(None) == []
    spend(hub, member, 1, "b")
    look()
    assert notes(member.client) == ["note_limit_near"] and notes(None) == ["note_member_near"]
    spend(hub, member, 500, "c")
    look()
    assert notes(member.client) == ["note_limit_reached", "note_limit_near"]
    assert notes(None) == ["note_member_reached", "note_member_near"]


# ---------------------------------------------------------------- when somebody goes


def test_everything_is_taken_back_when_a_member_goes(hub: Hub, member: Person) -> None:
    pool, key = api_pool(hub)
    seat = hub.call("POST", "/team/seats", status=201, json={"provider": TOOL, "name": "Team", "places": 3})[
        "id"
    ]
    for kind, target in (("pool", pool), ("seat", seat), ("toolkit", None)):
        share(hub, member, kind, target)
    server, laptop = hub.computer(), hub.computer("笔记本", owner_id=member.id, embedded=False)
    seated = take_seat(hub, member, seat, laptop)
    at_home = hub.account("自己的", computer=laptop, owner_id=member.id)
    on_server = hub.account("自己的 2", computer=server, owner_id=member.id)
    hub.call("PUT", f"/team/members/{member.id}/limit", status=204, json={"tokens": 5})
    laptop.commands()

    before = hub.call("GET", f"/team/members/{member.id}/removal")
    assert (before["seats"], before["shares"], before["private_accounts"]) == (1, 2, 2)
    result = hub.call("DELETE", f"/members/{member.id}")

    todo = {one["what"]["code"]: one for one in result["left_to_do"]}
    assert todo.keys() == {"seat_left_at_vendor", "device_leaving"}, "the seat is still signed out there"
    assert todo["seat_left_at_vendor"] in before["left_to_do"]
    with hub.session() as session:
        assert session.scalars(select(Share)).all() == []
        assert set(session.scalars(select(Account.id))) == {key}, "nothing of theirs stays in the workspace"
    forgotten = {c.payload["account_id"] for c in laptop.commands() if c.kind == "forget_account"}
    assert forgotten == {str(seated)}, "their own account on their own computer is not touched"
    assert at_home not in {uuid.UUID(f) for f in forgotten}
    assert {c.payload["account_id"] for c in server.commands()} == {str(on_server)}
    assert hub.client.get("/api/workspaces").status_code == 200
    assert member.client.get(f"/api/workspaces/{hub.workspace_id}/pools").status_code == 404


def test_a_seat_stays_a_task_until_it_is_removed_at_the_vendor(hub: Hub, member: Person) -> None:
    """The vendor goes on charging for it, and only somebody who was there can say that it is gone."""
    body = {"provider": TOOL, "name": "Team", "places": 3}
    seat = hub.call("POST", "/team/seats", status=201, json=body)["id"]
    share(hub, member, "seat", seat)
    assert hub.call("GET", "/team/seats/removed") == []
    share(hub, member, "seat", seat, shared=False)
    share(hub, member, "seat", seat)
    assert hub.call("GET", "/team/seats/removed") == [], "it was given back, so it must not go over there"

    hub.call("DELETE", f"/members/{member.id}")
    [left] = hub.call("GET", "/team/seats/removed")
    assert (left["name"], left["person"], left["email"]) == ("Team", "member", member.email)
    assert left["vendor"] == "OpenAI" and left["url"].startswith("https://")
    hub.call("DELETE", f"/team/seats/{seat}", status=204)
    assert len(hub.call("GET", "/team/seats/removed")) == 1, "the plan may be gone from here"

    colleague = Person(hub, "colleague", "member")
    done = f"/team/seats/removed/{left['id']}"
    assert colleague.refused("GET", "/team/seats/removed")["code"] == "permission_denied"
    assert colleague.refused("POST", done)["code"] == "permission_denied"
    hub.call("POST", done, status=204)
    hub.call("POST", done, status=204)  # another administrator was a moment later
    assert hub.call("GET", "/team/seats/removed") == []
    said = [e for e in hub.call("GET", "/audit")["items"] if e["action"] == "team.seat_removed"]
    assert [(e["target_label"], e["details"]["member"]) for e in said] == [("Team", "member")]


def test_half_a_removal_does_not_happen(hub: Hub, member: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    from thingprism.modules.workspace import service as workspace

    pool, _ = api_pool(hub)
    share(hub, member, "pool", pool)

    def broken(*_: Any) -> None:
        raise RuntimeError("the gateway could not take the keys back")

    monkeypatch.setattr(workspace, "_removed", [*workspace._removed, broken])
    with pytest.raises(RuntimeError):
        hub.client.delete(f"/api/workspaces/{hub.workspace_id}/members/{member.id}")
    assert [p["id"] for p in member.call("GET", "/pools")] == [pool], "they still have everything"


def test_a_member_can_leave_by_themselves(hub: Hub, member: Person) -> None:
    share(hub, member, "toolkit")
    member.call("POST", "/leave", status=204)
    assert len(hub.call("GET", "/members")) == 1
    assert "member.left" in [e["action"] for e in hub.call("GET", "/audit")["items"]]
    assert hub.refused("POST", "/leave")["code"] == "last_owner"


# ---------------------------------------------------------------- who used what, for how long


def test_overlapping_time_counts_once() -> None:
    assert covered([]) == 0
    assert covered([(0, 10), (5, 15), (20, 30)]) == 25
    assert covered([(20, 30), (0, 100), (50, 60)]) == 100
    assert covered([(0, 10), (10, 20)]) == 20


def test_the_teams_usage_by_member_and_by_account(hub: Hub, member: Person, admin: Person) -> None:
    _, key = api_pool(hub)
    second = hub.account("DeepSeek", provider=KEY_PROVIDER)
    mine = hub.account("自己的", owner_id=member.id)
    start = utcnow() - timedelta(minutes=30)
    minute = 60_000
    spend(hub, member, 100, "a", at=start, account_id=key, duration_ms=10 * minute)
    spend(hub, member, 50, "b", at=start + timedelta(minutes=5), account_id=second, duration_ms=10 * minute)
    spend(hub, admin, 10, "c", at=start, account_id=key, duration_ms=5 * minute)
    spend(hub, admin, 5, "d", at=start, account_id=key)  # nobody knows how long
    spend(hub, member, 9999, "private", at=start, account_id=mine, duration_ms=60 * minute)

    by_member = hub.call("GET", "/team/usage", params={"days": "7", "by": "member"})

    assert (by_member["tokens"], by_member["people"]) == (165, 2), "their own account is not in it"
    assert by_member["seconds"] == (15 + 5) * 60, "what ran at the same time counts once for a person"
    [first, other] = by_member["groups"]
    assert (first["id"], first["tokens"], first["seconds"]) == (str(member.id), 150, 15 * 60)
    assert [(r["account_name"], r["seconds"]) for r in first["rows"]] == [("公司", 600), ("DeepSeek", 600)]
    assert (other["rows"][0]["untimed"], other["rows"][0]["seconds"]) == (1, 300)
    by_account = hub.call("GET", "/team/usage", params={"days": "7", "by": "account"})
    [company, _] = by_account["groups"]
    assert (company["name"], company["tokens"], company["seconds"]) == ("公司", 115, 900), (
        "two people, two times"
    )
    assert "自己的" not in json.dumps([by_member, by_account], ensure_ascii=False)

    text = hub.call("GET", "/team/usage/export", params={"days": "7"}).text
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    assert (rows[0]["account"], rows[0]["tokens"], rows[0]["seconds"]) == ("公司", "100", "600")
    assert str(mine) not in text and "9999" not in text


def test_time_nobody_knows_is_not_zero(hub: Hub, member: Person) -> None:
    _, key = api_pool(hub)
    spend(hub, member, 100, "a", account_id=key)
    out = hub.call("GET", "/team/usage")
    assert out["seconds"] is None and out["groups"][0]["rows"][0]["untimed"] == 1


def test_a_seat_is_the_teams_and_its_holder_works_with_it(hub: Hub, member: Person) -> None:
    body = {"provider": TOOL, "name": "Team", "places": 1}
    seat = hub.call("POST", "/team/seats", status=201, json=body)["id"]
    share(hub, member, "seat", seat)
    account = take_seat(hub, member, seat, hub.computer("笔记本", owner_id=member.id, embedded=False))
    page = f"/accounts/{account}"
    for method, path, more in (
        ("PATCH", page, {"json": {"name": "我的"}}),
        ("PATCH", page, {"json": {"expires_on": "2030-01-01"}}),
        ("DELETE", page, {}),
    ):
        assert member.refused(method, path, **more)["code"] == "seat_of_the_team", f"{method} {more}"
    done = member.call("POST", "/accounts/batch", json={"ids": [str(account)], "action": "delete"})
    assert done["done"] == [] and member.call("GET", page)["name"] != "我的"

    for mine in ({"color": "3"}, {"note": "x"}, {"proxy_id": None}, {"cli_timezone": True}):
        member.call("PATCH", page, json=mine)
    member.call("POST", f"{page}/refresh")


def test_a_seat_counts_under_its_own_name(hub: Hub, member: Person) -> None:
    seat = hub.call("POST", "/team/seats", status=201, json={"provider": TOOL, "name": "Team", "places": 1})[
        "id"
    ]
    share(hub, member, "seat", seat)
    account = take_seat(hub, member, seat, hub.computer("笔记本", owner_id=member.id, embedded=False))
    member.call("PATCH", f"/accounts/{account}", status=403, json={"name": "x"})
    spend(hub, member, 42, "a", account_id=account)
    [row] = hub.call("GET", "/team/usage")["groups"][0]["rows"]
    assert (row["account_name"], row["seat"], row["tokens"]) == ("Team", True, 42)


def test_what_others_did_is_shown_without_their_folders(hub: Hub, member: Person) -> None:
    _, key = api_pool(hub)
    spend(hub, member, 100, "a", account_id=key, project="~/code/secret-project")
    out = hub.call("GET", "/usage", params={"days": "7"})
    assert out["total"]["total"] == 100 and "secret-project" not in json.dumps(out)
    assert "secret-project" not in hub.call("GET", "/usage/export").text
    assert member.call("GET", "/usage", params={"days": "7"})["by_project"][0]["name"] == "secret-project"
