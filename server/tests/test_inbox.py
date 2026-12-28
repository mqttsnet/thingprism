"""The inbox, what the app polls, pop-up preferences and announcements."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.models import User
from thingprism.modules.notifications import service
from thingprism.modules.notifications.models import Notification, NotificationEvent
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.schemas import UpdateRelease
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role

from .conftest import OWNER, add_member, login_as, use_csrf
from .fakes import note


def tell(app: FastAPI, workspace_id: str, emails: list[str], title: str, **kwargs: Any) -> None:
    with app.state.session_factory.begin() as session:
        ids = list(session.scalars(select(User.id).where(User.email.in_(emails))).all())
        service.notify(session, uuid.UUID(workspace_id), ids, Category.QUOTA_LOW, title=note(title), **kwargs)


def member_id(client: TestClient, workspace_id: str, email: str) -> str:
    members = client.get(f"/api/workspaces/{workspace_id}/members").json()
    return next(m["user_id"] for m in members if m["email"] == email)


def inbox(client: TestClient, workspace_id: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/workspaces/{workspace_id}/notifications", params=params)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- inbox


def test_notifications_reach_the_admins_without_mail(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "member")
    proxy = uuid.uuid4()

    def report() -> int:
        with app.state.session_factory.begin() as session:
            return service.notify_admins(
                session,
                uuid.UUID(workspace_id),
                Category.PROXY_PROBLEM,
                title=note("代理「东京」连不上"),
                detail=note("3 个账号受影响"),
                link=f"/w/{workspace_id}/proxies",
                ref_id=proxy,
                level="error",
                quiet_for=timedelta(hours=1),
            )

    assert report() == 1  # the owner; members do not look after proxies
    assert report() == 0  # still down: said once

    page = inbox(client, workspace_id)
    [item] = page["items"]
    assert page["unread"] == 1 and not page["has_more"]
    assert (item["category"], item["level"]) == ("proxy_problem", "error")
    assert (item["title"], item["detail"]) == ("代理「东京」连不上", "3 个账号受影响")
    assert item["link"] == f"/w/{workspace_id}/proxies" and item["read"] is False
    with app.state.session_factory() as session:  # no mail service, so nothing waits for a digest
        assert session.scalars(select(NotificationEvent)).all() == []


def test_what_belongs_to_one_person_is_told_to_nobody_else(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "member@example.com", "member")
    member = uuid.UUID(member_id(client, workspace_id, "member@example.com"))
    owner = uuid.UUID(member_id(client, workspace_id, OWNER["email"]))
    account = uuid.uuid4()

    def tell_about(category: Category, **who: Any) -> int:
        with app.state.session_factory.begin() as session:
            return service.notify_admins(
                session,
                uuid.UUID(workspace_id),
                category,
                title=note("「个人」要重新登录"),
                ref_id=account,
                quiet_for=timedelta(hours=1),
                **who,
            )

    assert tell_about(Category.SIGN_IN_NEEDED, owner_id=member) == 1
    assert inbox(client, workspace_id)["items"] == []  # an admin, but it is not theirs
    assert tell_about(Category.SIGN_IN_NEEDED, owner_id=member) == 0
    # Who was told already does not keep the news from the others.
    assert tell_about(Category.SIGN_IN_NEEDED) == 1
    assert tell_about(Category.MEMBER_LIMIT, but_not=owner) == 0


def test_reading_and_deleting(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    for n in range(3):
        tell(app, workspace_id, [OWNER["email"]], f"报告 {n}")
    first, second, third = (i["id"] for i in inbox(client, workspace_id)["items"])
    url = f"/api/workspaces/{workspace_id}/notifications"

    assert client.post(f"{url}/read", json={"ids": [first]}).json() == {"unread": 2}
    assert [i["id"] for i in inbox(client, workspace_id, unread_only=True)["items"]] == [second, third]
    assert client.delete(f"{url}/{second}").status_code == 204
    assert client.post(f"{url}/read", json={"all": True}).json() == {"unread": 0}
    assert [(i["id"], i["read"]) for i in inbox(client, workspace_id)["items"]] == [
        (first, True),
        (third, True),
    ]


def test_pages_go_back_in_time(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    for n in range(5):
        tell(app, workspace_id, [OWNER["email"]], f"报告 {n}")

    first = inbox(client, workspace_id, limit=3)
    rest = inbox(client, workspace_id, limit=3, before=first["items"][-1]["id"])

    assert [i["title"] for i in first["items"]] == ["报告 4", "报告 3", "报告 2"] and first["has_more"]
    assert [i["title"] for i in rest["items"]] == ["报告 1", "报告 0"] and not rest["has_more"]
    assert inbox(client, workspace_id, category="proxy_problem")["items"] == []


def test_each_member_sees_only_their_own(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "editor@example.com", "member")
    tell(app, workspace_id, [OWNER["email"]], "只给所有者")
    mine = inbox(client, workspace_id)["items"][0]["id"]

    login_as(client, "editor@example.com")

    assert inbox(client, workspace_id) == {"items": [], "has_more": False, "unread": 0}
    response = client.delete(f"/api/workspaces/{workspace_id}/notifications/{mine}")
    assert response.status_code == 404
    client.post(f"/api/workspaces/{workspace_id}/notifications/read", json={"ids": [mine]})
    login_as_owner(client)
    assert inbox(client, workspace_id)["unread"] == 1


def test_people_who_left_are_not_told(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    with app.state.session_factory.begin() as session:
        told = service.notify(
            session, uuid.UUID(workspace_id), [uuid.uuid4(), None], Category.QUOTA_LOW, title=note("没人")
        )
    assert told == 0


def test_a_member_hears_when_their_role_changes(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "editor@example.com", "member")
    editor = member_id(client, workspace_id, "editor@example.com")

    changed = client.patch(f"/api/workspaces/{workspace_id}/members/{editor}", json={"role": "viewer"})

    assert changed.status_code == 200, changed.text
    assert inbox(client, workspace_id)["items"] == []
    login_as(client, "editor@example.com")
    [item] = inbox(client, workspace_id)["items"]
    assert item["category"] == "membership"
    assert item["title"] == f"{OWNER['display_name']} 改了你在工作区「我的工作区」的角色"
    assert item["title_reason"]["params"] == {"actor": OWNER["display_name"], "workspace": "我的工作区"}
    assert (item["detail"], item["detail_reason"]["code"]) == ("角色：只读", "note_role_viewer")


def test_the_other_owners_hear_that_accounts_were_exported(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    for name, role in (("second", "owner"), ("admin", "admin")):
        add_member(app, workspace_id, f"{name}@example.com", role)

    def export(**details: Any) -> None:
        with app.state.session_factory.begin() as session:
            user = session.scalars(select(User).where(User.email == OWNER["email"])).one()
            ctx = workspace.context(
                session,
                uuid.UUID(workspace_id),
                identity.users_by_id(session, [user.id])[user.id],
                Role.OWNER,
            )
            audit.record(session, ctx, "account.exported", target_type="account", details=details)

    export(count=2)  # a list without anything secret
    export(locked=True, count=4, accounts=["甲", "乙", "丙", "丁"], keys=True)

    assert inbox(client, workspace_id)["items"] == []  # who did it knows
    login_as(client, "second@example.com")
    [item] = inbox(client, workspace_id)["items"]
    assert item["title"] == f"{OWNER['display_name']} 导出了 4 个账号"
    assert item["detail"] == "甲 · 乙 · 丙 …。文件里有 API Key" and item["level"] == "warning"
    login_as(client, "admin@example.com")
    assert inbox(client, workspace_id)["items"] == []


def test_old_notifications_are_cleared(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    for title in ("读过很久了", "一直没读", "新的"):
        tell(app, workspace_id, [OWNER["email"]], title)
    now = utcnow()
    with app.state.session_factory.begin() as session:
        rows = {r.title: r for r in session.scalars(select(Notification)).all()}
        rows["读过很久了"].read_at = now - timedelta(days=91)
        rows["一直没读"].created_at = now - timedelta(days=366)
    with app.state.session_factory.begin() as session:
        assert service.prune(session, now) == 2

    assert [i["title"] for i in inbox(client, workspace_id)["items"]] == ["新的"]


def test_server_wide_notices_reach_super_admins_in_every_workspace(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "member")
    created = client.post(
        "/api/admin/users",
        json={"email": "boss@example.com", "display_name": "另一位", "password": "another long password"},
    ).json()
    client.patch(f"/api/admin/users/{created['id']}", json={"platform_role": "superadmin"})
    with app.state.session_factory.begin() as session:
        told = service.notify_superadmins(
            session, Category.SYSTEM_UPDATE, title=note("发现新版本 0.0.5"), link="/w/-/settings/about"
        )
    assert told == 2

    [item] = inbox(client, workspace_id)["items"]
    assert (item["category"], item["link"]) == ("system_update", "/w/-/settings/about")
    prefs = client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").json()
    update = next(c for c in prefs["categories"] if c["key"] == "system_update")
    assert update["banner"] is True and update["email"] is None
    assert client.post(f"/api/workspaces/{workspace_id}/notifications/read", json={"all": True}).json() == {
        "unread": 0
    }
    with app.state.session_factory() as session:  # never mailed
        assert session.scalars(select(NotificationEvent)).all() == []

    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "boss@example.com", "password": "another long password"})
    use_csrf(client)
    own = client.get("/api/workspaces").json()[0]["id"]
    assert [i["title"] for i in inbox(client, own)["items"]] == ["发现新版本 0.0.5"]

    login_as(client, "editor@example.com")
    assert inbox(client, workspace_id)["items"] == []
    prefs = client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").json()
    assert "system_update" not in [c["key"] for c in prefs["categories"]]


def test_the_update_check_tells_super_admins_about_a_new_release(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    release = UpdateRelease(
        version="0.0.9",
        name="ThingPrism 0.0.9",
        notes="- 通知中心",
        url="https://github.com/mqttsnet/thingprism/releases/tag/v0.0.9",
        published_at=None,
        prerelease=False,
    )
    assert service.on_new_release in updates._announcers  # pyright: ignore[reportPrivateUsage]
    with app.state.session_factory.begin() as session:
        service.on_new_release(session, release)

    [item] = inbox(client, workspace_id)["items"]
    assert (item["category"], item["title"], item["link"]) == (
        "system_update",
        "ThingPrism 0.0.9 可以更新了",
        "/w/-/settings/about",
    )


# ---------------------------------------------------------------- preferences


def test_ways_are_chosen_one_by_one(client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/notifications/preferences"

    def chosen(answer: dict[str, Any]) -> dict[str, tuple[bool, bool, bool | None]]:
        return {c["key"]: (c["banner"], c["sound"], c["email"]) for c in answer["categories"]}

    first = client.get(url).json()
    assert first["quiet_in_front"] is True and first["everywhere"] is False
    before = chosen(first)
    assert before["waiting"] == (True, True, None) and before["proxy_problem"] == (True, True, True)
    assert before["quota_low"] == (True, False, True)
    assert before["account_switched"] == (False, False, None)  # went well by itself; never by mail
    assert "all_used_up" not in before  # it follows quota_low

    change = [
        {"key": "quota_low", "banner": False},
        {"key": "account_switched", "banner": True, "sound": True},
    ]
    client.put(url, json={"categories": change, "everywhere": True})
    after = client.put(url, json={"categories": [{"key": "quota_low", "email": False}]}).json()

    assert after["everywhere"] is True and after["quiet_in_front"] is True
    differs = {key: ways for key, ways in chosen(after).items() if ways != before[key]}
    assert differs == {"quota_low": (False, False, False), "account_switched": (True, True, None)}
    # Back to how it was: nothing is kept that is not a choice.
    client.put(url, json={"categories": [{"key": "quota_low", "banner": True, "email": True}]})
    assert chosen(client.get(url).json())["quota_low"] == before["quota_low"]


# ---------------------------------------------------------------- announcements

NOTICE = {
    "title": "周五晚上停机维护",
    "body": "22:00 到 23:00 升级服务器。\n期间不能发布。",
    "display": "banner",
}


def announce(client: TestClient, workspace_id: str, **change: Any) -> dict[str, Any]:
    response = client.post(f"/api/workspaces/{workspace_id}/announcements/manage", json=NOTICE | change)
    assert response.status_code == 201, response.text
    return response.json()


def visible(client: TestClient, workspace_id: str) -> list[str]:
    return [a["title"] for a in client.get(f"/api/workspaces/{workspace_id}/announcements").json()]


def test_an_announcement_from_publish_to_withdrawal(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "member")
    made = announce(client, workspace_id, level="warning", link="/w/x/publish", link_label="看排期")
    assert made["status"] == "active" and made["audience_label"] == "全体成员"
    assert made["author_name"] == OWNER["display_name"] and made["scope"] == "workspace"
    announce(client, workspace_id, title="下周的选题会", starts_at=(utcnow() + timedelta(days=2)).isoformat())
    [own] = client.get(f"/api/workspaces/{workspace_id}/announcements").json()
    assert own["read"] is True  # the author is not shown their own announcement as new

    login_as(client, "editor@example.com")
    [seen] = client.get(f"/api/workspaces/{workspace_id}/announcements").json()
    assert seen["title"] == NOTICE["title"] and seen["body"] == NOTICE["body"] and seen["read"] is False
    assert client.post(f"/api/workspaces/{workspace_id}/announcements/{seen['id']}/read").status_code == 204
    pulse = client.post(f"/api/workspaces/{workspace_id}/notifications/pulse", json={}).json()
    assert [(a["title"], a["read"]) for a in pulse["announcements"]] == [(NOTICE["title"], True)]
    assert client.get(f"/api/workspaces/{workspace_id}/announcements/manage").status_code == 403

    login_as_owner(client)
    managed = client.get(f"/api/workspaces/{workspace_id}/announcements/manage").json()
    assert [(a["title"], a["status"], a["read_count"]) for a in managed] == [
        ("下周的选题会", "scheduled", 0),
        (NOTICE["title"], "active", 1),
    ]
    ended = client.put(
        f"/api/workspaces/{workspace_id}/announcements/manage/{made['id']}",
        json=NOTICE | {"ends_at": (utcnow() + timedelta(seconds=1)).isoformat()},
    )
    assert ended.status_code == 200, ended.text
    assert ended.json()["starts_at"] == made["starts_at"]  # editing keeps it where it was
    deleted = client.delete(f"/api/workspaces/{workspace_id}/announcements/manage/{made['id']}")
    assert deleted.status_code == 204
    assert visible(client, workspace_id) == []
    actions = [e["action"] for e in client.get(f"/api/workspaces/{workspace_id}/audit").json()["items"]]
    assert actions[:4] == [
        "announcement.withdrawn",
        "announcement.updated",
        "announcement.published",
        "announcement.published",
    ]


def test_announcements_for_a_role_or_some_members(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "viewer@example.com", "viewer")
    add_member(app, workspace_id, "member@example.com", "member")
    viewer = member_id(client, workspace_id, "viewer@example.com")
    announce(client, workspace_id, title="给成员以上", min_role="member")
    personal = announce(client, workspace_id, title="给只读的提醒", user_ids=[viewer])
    assert personal["audience_label"] == "指定成员：viewer"
    stranger = client.post(
        f"/api/workspaces/{workspace_id}/announcements/manage",
        json=NOTICE | {"user_ids": [str(uuid.uuid4())]},
    )
    assert stranger.status_code == 422
    assert stranger.json()["error"]["code"] == "announcement_strangers"

    assert visible(client, workspace_id) == ["给成员以上"]
    login_as(client, "member@example.com")
    assert visible(client, workspace_id) == ["给成员以上"]
    login_as(client, "viewer@example.com")
    assert visible(client, workspace_id) == ["给只读的提醒"]
    response = client.post(f"/api/workspaces/{workspace_id}/announcements/{personal['id']}/read")
    assert response.status_code == 204


def test_announcements_refuse_unsafe_links_and_backwards_times(client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/announcements/manage"
    for link in ("javascript:alert(1)", "//evil.example.com", "ftp://example.com"):
        assert client.post(url, json=NOTICE | {"link": link}).status_code == 422, link
    for link in ("https://docs.example.com/maintenance", "/w/x/publish", ""):
        assert client.post(url, json=NOTICE | {"link": link}).status_code == 201, link
    now = utcnow()
    backwards = client.post(
        url, json=NOTICE | {"starts_at": now.isoformat(), "ends_at": (now - timedelta(hours=1)).isoformat()}
    )
    assert backwards.status_code == 422
    naive = client.post(url, json=NOTICE | {"starts_at": "2026-12-12T08:00:00"})
    assert naive.status_code == 422


def test_system_announcements_reach_every_workspace(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    created = client.post(
        "/api/admin/users",
        json={"email": "other@example.com", "display_name": "别的团队", "password": "another long password"},
    )
    assert created.status_code == 201, created.text
    made = client.post("/api/admin/announcements", json=NOTICE | {"display": "popup", "pinned": True}).json()
    announce(client, workspace_id, title="只在这个工作区")
    assert made["scope"] == "system" and made["audience_label"] == "所有用户"
    filtered = client.post("/api/admin/announcements", json=NOTICE | {"min_role": "admin"})
    assert filtered.status_code == 422

    assert visible(client, workspace_id) == [NOTICE["title"], "只在这个工作区"]  # pinned first
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "other@example.com", "password": "another long password"})
    use_csrf(client)
    own = client.get("/api/workspaces").json()[0]["id"]
    [seen] = client.get(f"/api/workspaces/{own}/announcements").json()
    assert (seen["title"], seen["display"], seen["scope"]) == (NOTICE["title"], "popup", "system")
    assert client.post(f"/api/workspaces/{own}/announcements/{seen['id']}/read").status_code == 204
    assert client.get("/api/admin/announcements").status_code == 403

    login_as_owner(client)
    [listed] = client.get("/api/admin/announcements").json()
    assert listed["read_count"] == 1
    assert client.delete(f"/api/admin/announcements/{made['id']}").status_code == 204
    assert visible(client, workspace_id) == ["只在这个工作区"]


def login_as_owner(client: TestClient) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    assert response.status_code == 200, response.text
    use_csrf(client)


def test_open_pages_of_that_person_hear_of_it(
    app: FastAPI, client: TestClient, workspace_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_member(app, workspace_id, "member@example.com", "member")
    owner = uuid.UUID(member_id(client, workspace_id, OWNER["email"]))
    heard: list[live.Told] = []
    monkeypatch.setattr(live.channel, "send", heard.append)

    tell(app, workspace_id, [OWNER["email"]], "代理连不上")
    [told] = heard
    assert isinstance(told.event, live.Changed) and told.event.what == "notifications"
    assert (str(told.workspace_id), told.user_id) == (workspace_id, owner)

    client.post(f"/api/workspaces/{workspace_id}/notifications/read", json={"all": True})
    assert heard[1:] == [told]  # their other tabs show it as read, too

    heard.clear()
    with app.state.session_factory.begin() as session:  # about the whole server
        service.notify_users(session, [owner], Category.SYSTEM_UPDATE, title=note("新版本"))
    assert [(str(t.workspace_id), t.user_id) for t in heard] == [(workspace_id, owner)]
    heard.clear()
    body = {"title": "今晚维护"}
    assert client.post(f"/api/workspaces/{workspace_id}/announcements/manage", json=body).status_code == 201
    assert [t.user_id for t in heard] == [None]  # everybody
