"""The inbox, what the app polls, pop-up preferences and announcements (docs/notifications.md)."""

import uuid
from datetime import timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.modules.accounts.models import Runner
from thingprism.modules.audit import service as audit
from thingprism.modules.identity.models import User
from thingprism.modules.notifications import service
from thingprism.modules.notifications.models import Notification, NotificationEvent
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.schemas import UpdateRelease

from .conftest import OWNER, add_member, login_as, use_csrf
from .test_notifications import configure


def record(app: FastAPI, workspace_id: str, action: str, **kwargs: Any) -> None:
    with app.state.session_factory.begin() as session:
        audit.record(session, None, action, workspace_id=uuid.UUID(workspace_id), **kwargs)


def tell(app: FastAPI, workspace_id: str, emails: list[str], title: str, **kwargs: Any) -> None:
    with app.state.session_factory.begin() as session:
        ids = list(session.scalars(select(User.id).where(User.email.in_(emails))).all())
        service.notify(session, uuid.UUID(workspace_id), ids, Category.AGENT_REPORT, title=title, **kwargs)


def member_id(client: TestClient, workspace_id: str, email: str) -> str:
    members = client.get(f"/api/workspaces/{workspace_id}/members").json()
    return next(m["user_id"] for m in members if m["email"] == email)


def inbox(client: TestClient, workspace_id: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/workspaces/{workspace_id}/notifications", params=params)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------- inbox


def test_notifications_reach_the_inbox_without_mail(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    record(
        app,
        workspace_id,
        "publish.failed",
        target_type="job",
        target_id=uuid.uuid4(),
        target_label="春日露营装备清单",
        details={"platform": "xiaohongshu", "account": "生活研究所", "reason": "登录已失效"},
    )

    page = inbox(client, workspace_id)

    [item] = page["items"]
    assert page["unread"] == 1 and not page["has_more"]
    assert item["category"] == "publish_problem" and item["level"] == "error"
    assert item["title"] == "发布失败：春日露营装备清单"
    assert item["detail"] == "小红书 · 生活研究所 · 登录已失效"
    assert item["link"].startswith(f"/w/{workspace_id}/publish?job=")
    assert item["read"] is False
    with app.state.session_factory() as session:  # no mail service, so nothing waits for a digest
        assert session.scalars(select(NotificationEvent)).all() == []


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
    assert inbox(client, workspace_id, category="publish_problem")["items"] == []


def test_each_member_sees_only_their_own(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "editor@example.com", "editor")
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
            session, uuid.UUID(workspace_id), [uuid.uuid4(), None], Category.AGENT_REPORT, title="没人"
        )
    assert told == 0


def test_the_pulse_carries_only_what_is_new(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/notifications/pulse"
    assert client.get(url).json() == {"unread": 0, "latest": [], "cursor": None, "announcements": []}
    tell(app, workspace_id, [OWNER["email"]], "打开之前就有")

    opened = client.get(url).json()
    assert opened["unread"] == 1 and opened["latest"] == []  # nothing pops up for what was there before
    assert client.get(url, params={"after": opened["cursor"]}).json()["latest"] == []

    tell(app, workspace_id, [OWNER["email"]], "新的一条", detail="附上摘要", level="success")
    later = client.get(url, params={"after": opened["cursor"]}).json()

    assert later["unread"] == 2
    [new] = later["latest"]
    assert (new["title"], new["detail"], new["level"]) == ("新的一条", "附上摘要", "success")
    assert later["cursor"] == new["id"]


def test_publishing_success_goes_to_the_people_concerned(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    configure(client, workspace_id)
    add_member(app, workspace_id, "operator@example.com", "operator")
    operator = member_id(client, workspace_id, "operator@example.com")
    account = client.post(
        f"/api/workspaces/{workspace_id}/accounts",
        json={"platform": "douyin", "name": "小满的厨房", "owner_id": operator},
    ).json()

    record(
        app,
        workspace_id,
        "publish.succeeded",
        target_type="job",
        target_id=uuid.uuid4(),
        target_label="周末咖啡地图",
        account_id=uuid.UUID(account["id"]),
        details={"platform": "douyin", "account": "小满的厨房"},
    )

    assert inbox(client, workspace_id)["items"] == []  # admins hear about problems, not every success
    login_as(client, "operator@example.com")
    [item] = inbox(client, workspace_id)["items"]
    assert (item["category"], item["level"], item["title"]) == (
        "publish_done",
        "success",
        "发布成功：周末咖啡地图",
    )
    assert item["detail"] == "抖音 · 小满的厨房"
    with app.state.session_factory() as session:  # successes are never mailed
        assert session.scalars(select(NotificationEvent)).all() == []


def test_a_member_hears_when_their_role_changes(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "editor@example.com", "editor")
    editor = member_id(client, workspace_id, "editor@example.com")

    changed = client.patch(f"/api/workspaces/{workspace_id}/members/{editor}", json={"role": "operator"})

    assert changed.status_code == 200, changed.text
    assert inbox(client, workspace_id)["items"] == []
    login_as(client, "editor@example.com")
    [item] = inbox(client, workspace_id)["items"]
    assert item["category"] == "membership"
    assert item["title"].endswith("的角色变为「运营」")
    assert item["detail"] == f"由 {OWNER['display_name']} 修改，之前是「编辑」"


def test_runners_offline_are_noticed_without_mail(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    runner = client.post(f"/api/workspaces/{workspace_id}/runners", json={"name": "工作室电脑"}).json()
    now = utcnow()
    with app.state.session_factory.begin() as session:
        session.execute(
            update(Runner)
            .where(Runner.id == uuid.UUID(runner["id"]))
            .values(last_seen_at=now - timedelta(minutes=10))
        )
    with app.state.session_factory.begin() as session:
        assert service.check_runners(session, now) == 1
        assert service.check_runners(session, now) == 0

    [item] = inbox(client, workspace_id)["items"]
    assert (item["title"], item["level"]) == ("执行节点离线：工作室电脑", "warning")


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
    add_member(app, workspace_id, "editor@example.com", "editor")
    created = client.post(
        "/api/admin/users",
        json={"email": "boss@example.com", "display_name": "另一位", "password": "another long password"},
    ).json()
    client.patch(f"/api/admin/users/{created['id']}", json={"platform_role": "superadmin"})
    with app.state.session_factory.begin() as session:
        told = service.notify_superadmins(
            session, Category.SYSTEM_UPDATE, title="发现新版本 0.0.5", link="/w/-/settings/about"
        )
    assert told == 2

    [item] = inbox(client, workspace_id)["items"]
    assert (item["category"], item["link"]) == ("system_update", "/w/-/settings/about")
    prefs = client.get(f"/api/workspaces/{workspace_id}/notifications/preferences").json()
    update = next(c for c in prefs["categories"] if c["key"] == "system_update")
    assert (update["channels"], update["email"]) == (["push"], False)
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


def test_pop_ups_and_mail_are_chosen_apart(client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/notifications/preferences"

    client.put(url, json={"muted_push": ["publish_done", "agent_report"]})
    prefs = client.put(url, json={"muted": ["agent_report"]}).json()  # leaves pop-ups as they are

    by_key = {c["key"]: c for c in prefs["categories"]}
    assert (by_key["publish_done"]["push"], by_key["publish_done"]["email"]) == (False, False)
    assert by_key["publish_done"]["channels"] == ["push"]
    assert (by_key["agent_report"]["push"], by_key["agent_report"]["email"]) == (False, False)
    assert (by_key["publish_problem"]["push"], by_key["publish_problem"]["email"]) == (True, True)
    assert by_key["publish_problem"]["channels"] == ["push", "email"]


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
    add_member(app, workspace_id, "editor@example.com", "editor")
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
    pulse = client.get(f"/api/workspaces/{workspace_id}/notifications/pulse").json()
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
    add_member(app, workspace_id, "editor@example.com", "editor")
    add_member(app, workspace_id, "operator@example.com", "operator")
    editor = member_id(client, workspace_id, "editor@example.com")
    announce(client, workspace_id, title="给运营以上", min_role="operator")
    personal = announce(client, workspace_id, title="给编辑的提醒", user_ids=[editor])
    assert personal["audience_label"] == "指定成员：editor"
    stranger = client.post(
        f"/api/workspaces/{workspace_id}/announcements/manage",
        json=NOTICE | {"user_ids": [str(uuid.uuid4())]},
    )
    assert stranger.status_code == 422
    assert stranger.json()["error"]["code"] == "invalid_announcement"

    assert visible(client, workspace_id) == ["给运营以上"]
    login_as(client, "operator@example.com")
    assert visible(client, workspace_id) == ["给运营以上"]
    login_as(client, "editor@example.com")
    assert visible(client, workspace_id) == ["给编辑的提醒"]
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
