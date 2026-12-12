"""Platform admins and super admins: who they are, and what they can do to users and settings."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from thingprism.core.db import create_db_engine
from thingprism.core.migrate import alembic_config
from thingprism.integrations.mail import MailError

from .conftest import MEMBER_PASSWORD, OWNER, add_member, use_csrf
from .fakes import FakeMailer

MEMBER = "member@example.com"


def signed_in(app: FastAPI, email: str, password: str = MEMBER_PASSWORD) -> TestClient:
    browser = TestClient(app)
    response = browser.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    use_csrf(browser)
    return browser


def user_id(client: TestClient, email: str) -> str:
    page = client.get("/api/admin/users", params={"q": email}).json()
    return next(u["id"] for u in page["items"] if u["email"] == email)


def test_the_first_user_is_the_super_admin(client: TestClient, owner: dict) -> None:
    assert owner["platform_role"] == "superadmin"
    assert client.get("/api/auth/me").json()["platform_role"] == "superadmin"


def test_other_users_cannot_administer(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "admin")  # a workspace admin is not a super admin
    member = signed_in(app, MEMBER)

    some = uuid.uuid4()
    for method, path in (
        ("GET", "/api/admin/users"),
        ("POST", "/api/admin/users"),
        ("PATCH", f"/api/admin/users/{some}"),
        ("PUT", f"/api/admin/users/{some}/password"),
        ("POST", f"/api/admin/users/{some}/approve"),
        ("DELETE", f"/api/admin/users/{some}"),
        ("POST", f"/api/admin/users/{some}/workspaces"),
        ("GET", "/api/admin/signup-links"),
        ("POST", "/api/admin/signup-links"),
        ("DELETE", f"/api/admin/signup-links/{some}"),
        ("GET", "/api/admin/workspaces"),
        ("PUT", f"/api/admin/workspaces/{workspace_id}/plan"),
        ("GET", "/api/admin/workspace-defaults"),
        ("PUT", "/api/admin/workspace-defaults"),
        ("GET", "/api/admin/system"),
        ("PUT", "/api/admin/system/registration"),
        ("POST", "/api/admin/system/mail-test"),
    ):
        body = {
            "password": "x" * 12,
            "email": "a@b.c",
            "display_name": "x",
            "name": "x",
            "features": [],
            "mode": "closed",
            "email_verification": False,
            "approval_required": False,
            "domains": [],
        }
        response = member.request(method, path, json=body if method not in ("GET", "DELETE") else None)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] in {"platform_admin_required", "superadmin_required"}


def test_list_and_search_users(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "editor")
    add_member(app, workspace_id, "another@example.org", "viewer")
    signed_in(app, MEMBER)

    page = client.get("/api/admin/users").json()
    assert (page["total"], page["pending"]) == (3, 0)
    assert [u["email"] for u in page["items"]] == [
        "another@example.org",
        MEMBER,
        OWNER["email"],
    ]  # newest first
    member = page["items"][1]
    assert (member["status"], member["platform_role"]) == ("active", "user")
    assert member["last_login_at"] is not None and page["items"][0]["last_login_at"] is None
    assert member["providers"] == [] and member["signup_link_id"] is None
    assert [(w["id"], w["role"]) for w in member["workspaces"]] == [(workspace_id, "editor")]

    found = client.get("/api/admin/users", params={"q": "EXAMPLE.ORG"}).json()
    assert (found["total"], [u["email"] for u in found["items"]]) == (1, ["another@example.org"])
    paged = client.get("/api/admin/users", params={"limit": 1, "offset": 1}).json()
    assert (paged["total"], [u["email"] for u in paged["items"]]) == (3, [MEMBER])
    supers = client.get("/api/admin/users", params={"role": "superadmin"}).json()
    assert [u["email"] for u in supers["items"]] == [OWNER["email"]]


def test_create_a_user_with_a_workspace(client: TestClient, app: FastAPI, owner: dict) -> None:
    body = {"email": "Made@Example.com", "display_name": "Made", "password": "made by admin 1"}

    response = client.post("/api/admin/users", json=body)

    assert response.status_code == 201, response.text
    assert response.json()["email"] == "made@example.com"
    made = signed_in(app, "made@example.com", "made by admin 1")
    assert [(w["name"], w["role"]) for w in made.get("/api/workspaces").json()] == [
        ("Made 的工作区", "owner")
    ]
    assert client.post("/api/admin/users", json=body).json()["error"]["code"] == "email_taken"


def test_deactivating_signs_out_and_blocks_sign_in(
    client: TestClient, app: FastAPI, workspace_id: str
) -> None:
    add_member(app, workspace_id, MEMBER, "editor")
    member = signed_in(app, MEMBER)
    target = user_id(client, MEMBER)

    response = client.patch(f"/api/admin/users/{target}", json={"status": "disabled"})

    assert response.status_code == 200 and response.json()["status"] == "disabled"
    assert member.get("/api/auth/me").status_code == 401
    login = TestClient(app).post("/api/auth/login", json={"email": MEMBER, "password": MEMBER_PASSWORD})
    assert (login.status_code, login.json()["error"]["code"]) == (403, "account_disabled")
    wrong = TestClient(app).post("/api/auth/login", json={"email": MEMBER, "password": "not the password"})
    assert wrong.json()["error"]["code"] == "invalid_credentials"  # the state shows only to the owner
    with app.state.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM memberships")).scalar() == 2  # their work stays

    client.patch(f"/api/admin/users/{target}", json={"status": "active"})
    signed_in(app, MEMBER)


def test_super_admins_cannot_lock_themselves_out(client: TestClient, owner: dict) -> None:
    me = owner["id"]
    for change in ({"status": "disabled"}, {"platform_role": "user"}):
        response = client.patch(f"/api/admin/users/{me}", json=change)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "cannot_change_self"
    assert (
        client.put(f"/api/admin/users/{me}/password", json={"password": "a new password"}).status_code == 403
    )
    renamed = client.patch(f"/api/admin/users/{me}", json={"display_name": " Boss "})
    assert renamed.json()["display_name"] == "Boss"
    assert (
        client.patch(f"/api/admin/users/{uuid.uuid4()}", json={}).json()["error"]["code"] == "user_not_found"
    )


def test_grant_and_revoke_platform_roles(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "viewer")
    member = signed_in(app, MEMBER)
    target = user_id(client, MEMBER)

    client.patch(f"/api/admin/users/{target}", json={"platform_role": "superadmin"})
    assert member.get("/api/auth/me").json()["platform_role"] == "superadmin"
    assert member.get("/api/admin/users").status_code == 200

    client.patch(f"/api/admin/users/{target}", json={"platform_role": "admin"})
    assert member.get("/api/admin/users").status_code == 200
    assert member.put("/api/admin/system/registration", json={}).status_code == 403

    client.patch(f"/api/admin/users/{target}", json={"platform_role": "user"})
    assert member.get("/api/admin/users").status_code == 403


def test_reset_a_password(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "editor")
    member = signed_in(app, MEMBER)

    response = client.put(
        f"/api/admin/users/{user_id(client, MEMBER)}/password", json={"password": "reset by admin"}
    )

    assert response.status_code == 204
    assert member.get("/api/auth/me").status_code == 401
    signed_in(app, MEMBER, "reset by admin")
    old = TestClient(app).post("/api/auth/login", json={"email": MEMBER, "password": MEMBER_PASSWORD})
    assert old.status_code == 401


def test_system_overview_and_test_mail(client: TestClient, owner: dict, mailer: FakeMailer) -> None:
    system = client.get("/api/admin/system").json()
    assert system["registration"] == {
        "mode": "closed",
        "email_verification": True,
        "approval_required": False,
        "domains": [],
    }
    assert system["mail_configured"] is True
    assert system["providers"] == []

    sent = client.post("/api/admin/system/mail-test")
    assert sent.status_code == 200
    assert sent.json() == {"to": OWNER["email"]}
    assert [m.to for m in mailer.sent] == [OWNER["email"]]

    mailer.fail = MailError("auth_failed", "邮件服务拒绝了用户名或密码", "535 authentication failed")
    failed = client.post("/api/admin/system/mail-test")
    assert failed.status_code == 502
    assert "拒绝" in failed.json()["error"]["message"]
    assert failed.json()["error"]["details"]["detail"] == "535 authentication failed"


def test_without_mail(client: TestClient, owner: dict) -> None:
    assert client.get("/api/admin/system").json()["mail_configured"] is False
    assert client.post("/api/admin/system/mail-test").json()["error"]["code"] == "mail_not_configured"


def test_migration_makes_the_earliest_user_super_admin(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'old.db'}"
    command.upgrade(alembic_config(url), "0011")
    engine = create_db_engine(url)
    now = datetime.now(UTC).replace(tzinfo=None)
    with engine.begin() as conn:
        for name, created in (("second", now), ("first", now - timedelta(days=3))):
            conn.execute(
                text(
                    "INSERT INTO users (id, email, display_name, password_hash, is_active, created_at)"
                    " VALUES (:id, :email, :name, 'x', 1, :created)"
                ),
                {
                    "id": uuid.uuid4().hex,
                    "email": f"{name}@example.com",
                    "name": name,
                    "created": str(created),
                },
            )

    command.upgrade(alembic_config(url), "head")

    with engine.connect() as conn:
        rows = conn.execute(text("SELECT display_name, platform_role FROM users ORDER BY display_name")).all()
    assert [tuple(row) for row in rows] == [("first", "superadmin"), ("second", "user")]


@pytest.mark.parametrize("domains", [["example.com"], []])
def test_registration_settings_round_trip(
    client: TestClient, owner: dict, mailer: FakeMailer, domains: list[str]
) -> None:
    body = {"mode": "open", "email_verification": True, "approval_required": True, "domains": domains}
    response = client.put("/api/admin/system/registration", json=body)

    assert response.json()["registration"] == body
    assert client.get("/api/register").json() == {
        "mode": "open",
        "available": True,
        "invite": None,
        "email_verification": True,
        "approval": True,
        "domains": domains,
    }
