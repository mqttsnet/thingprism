"""The security log, sign-in limits, signed-in devices and response headers."""

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.testclient import TestClient

from thingprism.core.security import IN_THE_APP, ClientMiddleware, SecurityHeadersMiddleware, current_client
from thingprism.modules.identity import service as identity

from .conftest import OWNER, add_member, login_as

MEMBER = "member@example.com"


def attempt(client: TestClient, email: str, password: str) -> dict:
    response = client.post("/api/auth/login", json={"email": email, "password": password})
    return {"status": response.status_code, **response.json()}


def events(client: TestClient, **params: str | int | bool) -> list[dict]:
    response = client.get("/api/admin/security-events", params={"limit": 100, **params})
    assert response.status_code == 200, response.text
    return response.json()["items"]


# ---------------------------------------------------------------- sign-in limits


def test_an_address_is_locked_after_ten_failures(client: TestClient, app: FastAPI, owner: dict) -> None:
    other = TestClient(app)
    for _ in range(10):
        assert attempt(other, OWNER["email"], "wrong password")["status"] == 401

    locked = attempt(other, OWNER["email"], OWNER["password"])

    assert locked["status"] == 429
    assert locked["error"]["code"] == "login_locked"
    assert 840 < locked["error"]["details"]["retry_after"] <= 900
    assert "tp_session" not in other.cookies
    # Only that address: someone else signs in as usual, and the owner still can with Google or
    # GitHub or an existing session.
    assert client.get("/api/auth/me").status_code == 200
    failures = events(client, failures=True)
    assert len(failures) == 10
    assert {e["details"]["reason"] for e in failures} == {"wrong_password"}
    assert all(e["user_id"] == owner["id"] and e["failed"] for e in failures)


def test_unknown_addresses_fail_and_lock_the_same_way(client: TestClient, app: FastAPI, owner: dict) -> None:
    other = TestClient(app)
    first = attempt(other, "nobody@example.com", "whatever")
    known = attempt(other, OWNER["email"], "wrong password")
    assert first == known
    for _ in range(9):
        attempt(other, "nobody@example.com", "whatever")

    locked = attempt(other, "Nobody@Example.com", "whatever")
    assert locked["status"] == 429
    unknown = events(client, failures=True)[0]
    assert (unknown["email"], unknown["user_id"], unknown["details"]["reason"]) == (
        "nobody@example.com",
        None,
        "unknown_email",
    )


def test_one_ip_address_is_locked_after_many_failures(
    client: TestClient, app: FastAPI, owner: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(identity, "LOGIN_FAILURES_PER_IP", 3)
    other = TestClient(app)
    for n in range(3):
        assert attempt(other, f"guess{n}@example.com", "x")["status"] == 401

    locked = attempt(other, OWNER["email"], OWNER["password"])

    assert locked["status"] == 429
    assert locked["error"]["message"].startswith("这个网络的登录失败次数太多")


# ---------------------------------------------------------------- what is recorded, and who sees it


def test_sign_ins_and_account_changes_are_recorded(client: TestClient, app: FastAPI, owner: dict) -> None:
    client.post(
        "/api/auth/password",
        json={"current_password": OWNER["password"], "new_password": "another long password"},
    )

    recorded = [(e["action"], e["details"]) for e in reversed(events(client))]
    assert recorded == [
        ("system.setup", {"method": "setup"}),
        ("auth.login", {"method": "setup", "mfa": "none"}),
        ("auth.password_changed", {"signed_out": 0}),
    ]
    login = events(client, group="auth")[-1]
    assert login["action_label"] == "登录"
    assert (login["ip"], login["user_agent"]) == ("testclient", "testclient")
    assert (login["actor_name"], login["email"]) == ("Owner", OWNER["email"])


def test_platform_admin_actions_are_recorded(client: TestClient, owner: dict) -> None:
    created = client.post(
        "/api/admin/users",
        json={
            "email": "new@example.com",
            "display_name": "New",
            "password": "a long password",
            "platform_role": "admin",
        },
    ).json()
    user = f"/api/admin/users/{created['id']}"
    client.patch(user, json={"status": "disabled", "platform_role": "user", "display_name": "New"})
    client.put(f"{user}/password", json={"password": "another long one"})
    space = client.post(f"{user}/workspaces", json={"name": "项目空间"}).json()["id"]
    plan = {"features": ["accounts"], "max_members": 3, "max_accounts": None}
    assert client.put(f"/api/admin/workspaces/{space}/plan", json=plan).status_code == 200
    defaults = {"features": ["accounts", "gateway"], "max_members": None, "max_accounts": 5}
    assert client.put("/api/admin/workspace-defaults", json=defaults).status_code == 200
    link = client.post("/api/admin/signup-links", json={"note": "活动", "max_uses": 10, "days": 7}).json()
    client.delete(f"/api/admin/signup-links/{link['id']}")
    registration = {
        "mode": "open",
        "email_verification": False,
        "approval_required": True,
        "domains": ["example.com"],
    }
    assert client.put("/api/admin/system/registration", json=registration).status_code == 200
    waiting = {}
    for email in ("wait@example.com", "nope@example.com"):
        signed_up = TestClient(client.app).post(
            "/api/register", json={"email": email, "display_name": "W", "password": "a long password"}
        )
        assert signed_up.json()["pending"] is True, signed_up.text
        waiting[email] = signed_up.json()["user"]["id"]
    client.post(f"/api/admin/users/{waiting['wait@example.com']}/approve")
    client.delete(f"/api/admin/users/{waiting['nope@example.com']}")

    recorded = [
        (e["action"], e["email"], e["actor_name"], e["details"])
        for e in reversed(events(client, group="admin"))
    ]
    assert recorded == [
        ("admin.user_created", "new@example.com", "Owner", {"platform_role": "admin"}),
        ("admin.user_updated", "new@example.com", "Owner", {"platform_role": "user", "status": "disabled"}),
        ("admin.password_reset", "new@example.com", "Owner", {}),
        ("admin.workspace_created", "new@example.com", "Owner", {"workspace_id": space, "name": "项目空间"}),
        ("admin.workspace_plan_changed", "", "Owner", {"workspace_id": space, "name": "项目空间", **plan}),
        ("admin.workspace_defaults_changed", "", "Owner", defaults),
        (
            "admin.signup_link_created",
            "",
            "Owner",
            {"link_id": link["id"], "note": "活动", "max_uses": 10, "days": 7},
        ),
        ("admin.signup_link_revoked", "", "Owner", {"link_id": link["id"], "note": "活动", "used_count": 0}),
        ("admin.registration_changed", "", "Owner", registration),
        ("admin.user_approved", "wait@example.com", "Owner", {}),
        ("admin.user_rejected", "nope@example.com", "Owner", {}),
    ]
    signups = [(e["email"], e["details"]) for e in reversed(events(client, group="auth"))]
    assert ("wait@example.com", {"method": "form", "link_id": None, "pending": True}) in signups
    labels = {e["action"]: e["action_label"] for e in events(client, group="admin")}
    assert labels["admin.workspace_plan_changed"] == "修改工作区功能与上限"


def test_pending_and_disabled_sign_ins_say_so_only_with_the_right_password(
    client: TestClient, app: FastAPI, owner: dict
) -> None:
    created = client.post(
        "/api/admin/users",
        json={"email": "off@example.com", "display_name": "Off", "password": "a long password"},
    ).json()
    client.patch(f"/api/admin/users/{created['id']}", json={"status": "disabled"})
    open_with_approval = {
        "mode": "open",
        "email_verification": False,
        "approval_required": True,
        "domains": [],
    }
    assert client.put("/api/admin/system/registration", json=open_with_approval).status_code == 200
    signed_up = TestClient(app).post(
        "/api/register",
        json={"email": "wait@example.com", "display_name": "W", "password": "a long password"},
    )
    assert signed_up.json()["pending"] is True, signed_up.text

    visitor = TestClient(app)
    for email, code in (("off@example.com", "account_disabled"), ("wait@example.com", "account_pending")):
        assert attempt(visitor, email, "wrong password")["error"]["code"] == "invalid_credentials"
        refused = attempt(visitor, email, "a long password")
        assert (refused["status"], refused["error"]["code"]) == (403, code)
    # No second step and no session for them.
    assert "tp_session" not in visitor.cookies
    assert "tp_mfa" not in visitor.cookies
    reasons = [e["details"]["reason"] for e in reversed(events(client, failures=True))]
    assert reasons == ["wrong_password", "disabled", "wrong_password", "pending"]


def test_a_locked_address_is_refused_before_its_status_is_told(
    client: TestClient, app: FastAPI, owner: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Limits come first: once an address is locked, even the right password tells nothing about
    # the account.
    monkeypatch.setattr(identity, "LOGIN_FAILURES_PER_EMAIL", 2)
    created = client.post(
        "/api/admin/users",
        json={"email": "off@example.com", "display_name": "Off", "password": "a long password"},
    ).json()
    client.patch(f"/api/admin/users/{created['id']}", json={"status": "disabled"})
    visitor = TestClient(app)
    for _ in range(2):
        attempt(visitor, "off@example.com", "wrong password")

    locked = attempt(visitor, "off@example.com", "a long password")

    assert (locked["status"], locked["error"]["code"]) == (429, "login_locked")


def test_only_super_admins_read_the_log_and_people_see_their_own(
    client: TestClient, app: FastAPI, workspace_id: str
) -> None:
    add_member(app, workspace_id, MEMBER, "admin")
    member = TestClient(app)
    login_as(member, MEMBER)

    refused = member.get("/api/admin/security-events")
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "superadmin_required"
    mine = member.get("/api/auth/activity").json()
    assert [(e["action"], e["email"]) for e in mine["items"]] == [("auth.login", MEMBER)]
    assert mine["total"] == 1
    assert client.get("/api/auth/activity").json()["items"][0]["email"] == OWNER["email"]
    assert client.get("/api/admin/security-events", params={"group": "nope"}).status_code == 422


def test_filters(client: TestClient, app: FastAPI, owner: dict) -> None:
    attempt(TestClient(app), OWNER["email"], "wrong password")
    owner_id = owner["id"]

    assert {e["action"] for e in events(client, group="system")} == {"system.setup"}
    assert [e["action"] for e in events(client, failures=True)] == ["auth.login_failed"]
    assert len(events(client, user_id=owner_id)) == 3
    assert len(events(client, ip="testclient")) == 3
    assert events(client, ip="10.0.0.1") == []
    page = client.get("/api/admin/security-events", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


# ---------------------------------------------------------------- devices


def test_devices_can_be_listed_and_signed_out(client: TestClient, app: FastAPI, owner: dict) -> None:
    phone = TestClient(app, headers={"user-agent": "Phone/1.0"})
    assert attempt(phone, OWNER["email"], OWNER["password"])["status"] == 200
    laptop = TestClient(app)
    attempt(laptop, OWNER["email"], OWNER["password"])

    devices = client.get("/api/auth/sessions").json()
    assert len(devices) == 3
    assert devices[0]["current"] is True
    assert devices[0]["method"] == "setup"
    assert [d["current"] for d in devices[1:]] == [False, False]
    phone_session = next(d for d in devices if d["user_agent"] == "Phone/1.0")
    assert (phone_session["method"], phone_session["mfa"], phone_session["ip"]) == (
        "password",
        False,
        "testclient",
    )
    assert phone_session["last_seen_at"] is not None

    assert client.delete(f"/api/auth/sessions/{phone_session['id']}").status_code == 204
    assert phone.get("/api/auth/me").status_code == 401
    assert laptop.get("/api/auth/me").status_code == 200
    again = client.delete(f"/api/auth/sessions/{phone_session['id']}")
    assert again.status_code == 404

    assert client.post("/api/auth/sessions/sign-out-others").status_code == 204
    assert laptop.get("/api/auth/me").status_code == 401
    assert [d["current"] for d in client.get("/api/auth/sessions").json()] == [True]
    revoked = [e["details"] for e in events(client, group="auth") if e["action"] == "auth.session_revoked"]
    assert revoked[0] == {"others": True, "count": 1}
    assert revoked[1]["user_agent"] == "Phone/1.0"


def test_nobody_signs_out_someone_elses_device(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "member")
    member = TestClient(app)
    login_as(member, MEMBER)
    owner_session = client.get("/api/auth/sessions").json()[0]["id"]

    assert member.delete(f"/api/auth/sessions/{owner_session}").status_code == 404
    assert client.get("/api/auth/me").status_code == 200


def test_existing_sessions_keep_working_without_details(client: TestClient, owner: dict) -> None:
    with client.app.state.engine.begin() as conn:  # type: ignore[attr-defined]
        conn.exec_driver_sql("update auth_sessions set last_seen_at = null, ip = null, user_agent = ''")

    assert client.get("/api/auth/me").status_code == 200
    device = client.get("/api/auth/sessions").json()[0]
    assert device["ip"] is None
    assert device["last_seen_at"] is not None  # refreshed by the request


# ---------------------------------------------------------------- headers and the client


def test_responses_carry_security_headers(client: TestClient, owner: dict) -> None:
    response = client.get("/api/auth/me")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert response.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" not in response.headers
    assert client.get("/api/nothing-here").headers["x-frame-options"] == "DENY"


def test_pages_get_a_content_security_policy() -> None:
    app = FastAPI()

    @app.get("/")
    def page() -> HTMLResponse:
        return HTMLResponse("<p>hi</p>")

    @app.get("/api/docs")
    def docs() -> HTMLResponse:
        return HTMLResponse("<p>swagger</p>")

    @app.get("/own")
    def own() -> HTMLResponse:
        return HTMLResponse(
            "<p>own</p>", headers={"Content-Security-Policy": "sandbox", "X-Frame-Options": "SAMEORIGIN"}
        )

    @app.get("/who")
    def who() -> JSONResponse:
        client = current_client()
        return JSONResponse({"ip": client.ip, "user_agent": client.user_agent})

    app.add_middleware(ClientMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    with TestClient(app) as test:
        policy = test.get("/").headers["content-security-policy"]
        assert "script-src 'self'" in policy
        assert "frame-ancestors 'none'" in policy
        assert "connect-src 'self';" in policy and "ipc" in IN_THE_APP
        assert "content-security-policy" not in test.get("/api/docs").headers
        own_headers = test.get("/own").headers
        assert own_headers["content-security-policy"] == "sandbox"
        assert own_headers["x-frame-options"] == "SAMEORIGIN"
        assert test.get("/who", headers={"user-agent": "x" * 300}).json() == {
            "ip": "testclient",
            "user_agent": "x" * 200,
        }
    assert current_client().ip is None  # nothing leaks outside a request
