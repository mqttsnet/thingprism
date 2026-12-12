"""Platform users: sign-up links, approval, sign-up without email, platform admins, workspace
features and limits, the permission catalogue, and the recovery command line."""

import io
import itertools
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism import cli
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine, create_session_factory
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import NewUser, PlatformRole, UserOut, UserStatus
from thingprism.modules.workspace import permissions
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature, Role

from .conftest import MEMBER_PASSWORD, OWNER, SETUP_TOKEN, add_member, use_csrf
from .fakes import FakeMailer

NEW = {"email": "new.person@example.com", "display_name": "New Person", "password": "new person password"}
ALL = ["content", "ai", "accounts", "publishing"]


def registration(
    client: TestClient, mode: str = "open", *, verify: bool = False, approval: bool = False
) -> None:
    body = {"mode": mode, "email_verification": verify, "approval_required": approval, "domains": []}
    response = client.put("/api/admin/system/registration", json=body)
    assert response.status_code == 200, response.text


def visitor(app: FastAPI) -> TestClient:
    return TestClient(app)


def signed_in(app: FastAPI, email: str, password: str = MEMBER_PASSWORD) -> TestClient:
    browser = TestClient(app)
    response = browser.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    use_csrf(browser)
    return browser


def new_link(client: TestClient, **body: object) -> dict:
    response = client.post("/api/admin/signup-links", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def user_row(client: TestClient, email: str) -> dict:
    return next(
        u for u in client.get("/api/admin/users", params={"q": email}).json()["items"] if u["email"] == email
    )


# ---------------------------------------------------------------- sign-up


def test_open_sign_up_without_email(client: TestClient, app: FastAPI, owner: dict) -> None:
    registration(client)
    guest = visitor(app)

    response = guest.post("/api/register", json=NEW)

    assert response.status_code == 200, response.text
    assert response.json()["pending"] is False
    spaces = guest.get("/api/workspaces").json()
    assert [(w["name"], w["role"], w["features"]) for w in spaces] == [("New Person 的工作区", "owner", ALL)]


def test_email_verification_still_needs_a_code(
    client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer
) -> None:
    registration(client, verify=True)

    response = visitor(app).post("/api/register", json=NEW)

    assert (response.status_code, response.json()["error"]["code"]) == (400, "code_required")


def test_sign_up_by_link(client: TestClient, app: FastAPI, owner: dict) -> None:
    registration(client, "invite")
    link = new_link(client, note="公众号", max_uses=2, days=7)
    assert (link["status"], link["used_count"], link["note"]) == ("active", 0, "公众号")
    code = link["code"]
    assert len(code) == 11 and code[5] == "-"
    guest = visitor(app)

    assert guest.get("/api/register").json()["available"] is False
    refused = guest.post("/api/register", json=NEW)
    assert refused.json()["error"]["code"] == "invite_required"
    typed = code.lower().replace("-", " ")  # people type codes however they like
    assert guest.get("/api/register", params={"invite": typed}).json()["invite"] is True
    assert guest.get("/api/register", params={"invite": "WRONG-CODE1"}).json() == {
        "mode": "invite",
        "available": False,
        "invite": False,
        "email_verification": False,
        "approval": False,
        "domains": [],
    }
    assert (
        guest.post("/api/register", json={**NEW, "invite": "WRONG-CODE1"}).json()["error"]["code"]
        == "invite_invalid"
    )

    response = guest.post("/api/register", json={**NEW, "invite": typed})

    assert response.status_code == 200, response.text
    assert user_row(client, NEW["email"])["signup_link_id"] == link["id"]
    second = {**NEW, "email": "second@example.com"}
    assert visitor(app).post("/api/register", json={**second, "invite": code}).status_code == 200
    links = client.get("/api/admin/signup-links").json()
    assert [(item["used_count"], item["status"], item["code"]) for item in links] == [(2, "used_up", code)]
    third = visitor(app).post("/api/register", json={**NEW, "email": "third@example.com", "invite": code})
    assert third.json()["error"]["code"] == "invite_invalid"
    came = client.get("/api/admin/users", params={"link": link["id"]}).json()
    assert {u["email"] for u in came["items"]} == {NEW["email"], "second@example.com"}


def test_revoked_links_stop_working(client: TestClient, app: FastAPI, owner: dict) -> None:
    registration(client, "invite")
    link = new_link(client)

    revoked = client.delete(f"/api/admin/signup-links/{link['id']}")

    assert revoked.json()["status"] == "revoked"
    response = visitor(app).post("/api/register", json={**NEW, "invite": link["code"]})
    assert response.json()["error"]["code"] == "invite_invalid"


def test_closed_registration_ignores_links(client: TestClient, app: FastAPI, owner: dict) -> None:
    link = new_link(client)

    response = visitor(app).post("/api/register", json={**NEW, "invite": link["code"]})

    assert response.json()["error"]["code"] == "registration_closed"


def test_approval(client: TestClient, app: FastAPI, owner: dict, mailer: FakeMailer) -> None:
    registration(client, approval=True)
    guest = visitor(app)
    assert guest.get("/api/register").json()["approval"] is True

    response = guest.post("/api/register", json=NEW)

    assert response.json()["pending"] is True
    assert guest.get("/api/auth/me").status_code == 401  # no session while waiting
    login = guest.post("/api/auth/login", json={"email": NEW["email"], "password": NEW["password"]})
    assert (login.status_code, login.json()["error"]["code"]) == (403, "account_pending")
    page = client.get("/api/admin/users").json()
    assert page["pending"] == 1 and page["items"][0]["email"] == NEW["email"]  # waiting ones first
    waiting = page["items"][0]
    assert (waiting["status"], waiting["workspaces"]) == ("pending", [])
    assert client.patch(f"/api/admin/users/{waiting['id']}", json={"status": "active"}).json()["error"][
        "code"
    ] == ("user_pending")

    approved = client.post(f"/api/admin/users/{waiting['id']}/approve")

    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "active"
    assert [w["role"] for w in approved.json()["workspaces"]] == ["owner"]
    assert [m.to for m in mailer.sent] == [NEW["email"]]
    signed_in(app, NEW["email"], NEW["password"])
    assert (
        client.post(f"/api/admin/users/{waiting['id']}/approve").json()["error"]["code"] == "user_not_pending"
    )


def test_rejecting_deletes_the_sign_up(client: TestClient, app: FastAPI, owner: dict) -> None:
    registration(client, approval=True)
    visitor(app).post("/api/register", json=NEW)
    waiting = user_row(client, NEW["email"])

    assert client.delete(f"/api/admin/users/{waiting['id']}").status_code == 204

    assert client.get("/api/admin/users").json()["total"] == 1
    assert visitor(app).post("/api/register", json=NEW).json()["pending"] is True  # may sign up again
    assert client.delete(f"/api/admin/users/{owner['id']}").json()["error"]["code"] == "cannot_change_self"


def test_a_link_skips_approval(client: TestClient, app: FastAPI, owner: dict) -> None:
    registration(client, approval=True)
    link = new_link(client)
    guest = visitor(app)
    assert guest.get("/api/register", params={"invite": link["code"]}).json()["approval"] is False

    response = guest.post("/api/register", json={**NEW, "invite": link["code"]})

    assert response.json()["pending"] is False
    assert guest.get("/api/auth/me").status_code == 200


def test_sign_ups_per_network_are_limited(client: TestClient, app: FastAPI, owner: dict) -> None:
    registration(client)
    for i in range(10):
        response = visitor(app).post("/api/register", json={**NEW, "email": f"user{i}@example.com"})
        assert response.status_code == 200, response.text

    response = visitor(app).post("/api/register", json=NEW)

    assert (response.status_code, response.json()["error"]["code"]) == (429, "signup_limit")
    assert response.json()["error"]["details"]["retry_after"] > 0


def test_setup_chooses_who_may_sign_up(client: TestClient) -> None:
    response = client.post("/api/setup", json={**OWNER, "setup_token": SETUP_TOKEN, "registration": "open"})
    assert response.status_code == 200, response.text
    use_csrf(client)

    assert client.get("/api/admin/system").json()["registration"] == {
        "mode": "open",
        "email_verification": False,  # no mail server in this deployment
        "approval_required": True,
        "domains": [],
    }
    assert client.get("/api/workspaces").json()[0]["features"] == ALL


# ---------------------------------------------------------------- platform admins


def test_platform_admins_manage_users_not_admins(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, "ops@example.com", "viewer")
    add_member(app, workspace_id, "user@example.com", "editor")
    client.patch(
        f"/api/admin/users/{user_row(client, 'ops@example.com')['id']}", json={"platform_role": "admin"}
    )
    ops = signed_in(app, "ops@example.com")
    target = user_row(client, "user@example.com")["id"]

    assert ops.patch(f"/api/admin/users/{target}", json={"status": "disabled"}).status_code == 200
    assert (
        ops.put(f"/api/admin/users/{target}/password", json={"password": "set by ops 1"}).status_code == 204
    )
    for body in ({"platform_role": "admin"}, {"display_name": "x"}):
        refused = ops.patch(f"/api/admin/users/{owner_id(client)}", json=body)
        assert refused.json()["error"]["code"] == "superadmin_required", body
    promote = ops.patch(f"/api/admin/users/{target}", json={"platform_role": "admin"})
    assert promote.json()["error"]["code"] == "superadmin_required"
    made = ops.post(
        "/api/admin/users",
        json={
            "email": "a@example.com",
            "display_name": "A",
            "password": "a long password",
            "platform_role": "admin",
        },
    )
    assert made.json()["error"]["code"] == "superadmin_required"
    assert new_link(ops)["created_by_name"] == "ops"
    plan = ops.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ["content"]})
    assert plan.status_code == 200
    assert ops.put("/api/admin/workspace-defaults", json={"features": ALL}).json()["error"]["code"] == (
        "superadmin_required"
    )
    assert ops.get("/api/admin/workspaces").status_code == 200


def owner_id(client: TestClient) -> str:
    return client.get("/api/auth/me").json()["id"]


# ---------------------------------------------------------------- workspace features and limits


def test_features_gate_routes(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    assert client.get(f"{base}/ai/status").status_code == 200

    response = client.put(
        f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ["content", "accounts"]}
    )

    assert response.status_code == 200, response.text
    assert response.json()["features"] == ["content", "accounts"]
    for path in ("/ai/status", "/agent/tasks", "/publish/jobs", "/insights", "/mcp/tokens"):
        refused = client.get(f"{base}{path}")
        assert (refused.status_code, refused.json()["error"]["code"]) == (403, "feature_disabled"), path
    assert "AI 助手与任务" in client.get(f"{base}/ai/status").json()["error"]["message"]
    assert client.get(f"{base}/works").status_code == 200
    assert client.get(f"{base}/accounts").status_code == 200
    assert client.get(f"{base}/members").status_code == 200  # every workspace has members
    mine = client.get("/api/workspaces").json()[0]
    assert mine["features"] == ["content", "accounts"]
    assert "content.write" in mine["permissions"] and "ai.use" not in mine["permissions"]

    add_member(app, workspace_id, "viewer@example.com", "viewer")
    stranger = signed_in(app, "viewer@example.com")
    client.delete(f"{base}/members/{user_row(client, 'viewer@example.com')['id']}")
    assert stranger.get(f"{base}/ai/status").status_code == 404  # not a member: no hint it exists


def test_a_plan_must_be_complete(client: TestClient, workspace_id: str) -> None:
    response = client.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ["publishing"]})

    assert response.status_code == 422
    assert "账号与环境" in response.text


def test_ai_tools_follow_features(client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    client.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ["content", "ai"]})

    names = {t["name"] for t in client.get(f"{base}/agent/tools").json()}

    assert {"list_works", "propose_text", "workspace_overview"} <= names
    assert not names & {"publish", "list_accounts", "list_publish_jobs"}


def test_mcp_needs_the_ai_feature(client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    token = client.post(f"{base}/mcp/tokens", json={"name": "cli", "access": "publish"}).json()["token"]
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    headers = {"authorization": f"Bearer {token}"}
    tools = TestClient(client.app).post(f"{base}/mcp", json=call, headers=headers).json()["result"]["tools"]  # type: ignore[arg-type]
    assert "publish" in {t["name"] for t in tools}

    client.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ["content", "ai"]})
    tools = TestClient(client.app).post(f"{base}/mcp", json=call, headers=headers).json()["result"]["tools"]  # type: ignore[arg-type]
    assert "publish" not in {t["name"] for t in tools}

    client.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ["content"]})
    refused = TestClient(client.app).post(f"{base}/mcp", json=call, headers=headers)  # type: ignore[arg-type]
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "feature_disabled")


def test_defaults_for_new_workspaces(client: TestClient, app: FastAPI, owner: dict) -> None:
    assert client.get("/api/admin/workspace-defaults").json() == {
        "features": ALL,
        "max_members": None,
        "max_accounts": None,
    }
    plan = {"features": ["ai", "content"], "max_members": 3, "max_accounts": 5}
    saved = client.put("/api/admin/workspace-defaults", json=plan).json()
    assert saved == {**plan, "features": ["content", "ai"]}

    client.post(
        "/api/admin/users",
        json={"email": "made@example.com", "display_name": "Made", "password": "made by admin 1"},
    )

    made = signed_in(app, "made@example.com", "made by admin 1").get("/api/workspaces").json()
    assert made[0]["features"] == ["content", "ai"]
    listed = client.get("/api/admin/workspaces", params={"q": "made@"}).json()
    assert [(w["name"], w["max_members"], w["max_accounts"]) for w in listed["items"]] == [
        ("Made 的工作区", 3, 5)
    ]
    assert client.get("/api/workspaces").json()[0]["features"] == ALL  # existing ones keep theirs


def test_account_limit(client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    client.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ALL, "max_accounts": 1})
    assert client.post(f"{base}/accounts", json={"platform": "xiaohongshu", "name": "a"}).status_code == 201

    response = client.post(f"{base}/accounts", json={"platform": "xiaohongshu", "name": "b"})

    assert (response.status_code, response.json()["error"]["code"]) == (409, "account_limit")
    imported = client.post(
        f"{base}/accounts/import", json={"accounts": [{"platform": "douyin", "name": "c"}]}
    ).json()
    assert imported["created"] == [] and "最多 1 个" in imported["skipped"][0]["reason"]
    listed = client.get("/api/admin/workspaces").json()["items"][0]
    assert (listed["account_count"], listed["member_count"]) == (1, 1)


def test_member_limit(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    client.put(f"/api/admin/workspaces/{workspace_id}/plan", json={"features": ALL, "max_members": 1})
    token = client.post(f"/api/workspaces/{workspace_id}/invitations", json={"role": "editor"}).json()[
        "token"
    ]

    response = visitor(app).post(f"/api/invitations/{token}/accept", json=NEW)

    assert (response.status_code, response.json()["error"]["code"]) == (409, "member_limit")
    assert client.get("/api/admin/users").json()["total"] == 1  # no account was left behind


def test_another_workspace_for_a_user(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, "lead@example.com", "editor")
    lead = user_row(client, "lead@example.com")

    made = client.post(f"/api/admin/users/{lead['id']}/workspaces", json={"name": "项目 A"})

    assert made.status_code == 201, made.text
    assert [o["email"] for o in made.json()["owners"]] == ["lead@example.com"]
    theirs = client.get("/api/admin/workspaces", params={"user": lead["id"]}).json()
    assert sorted(w["name"] for w in theirs["items"]) == ["我的工作区", "项目 A"]
    spaces = signed_in(app, "lead@example.com").get("/api/workspaces").json()
    assert [(w["name"], w["role"]) for w in spaces] == [("我的工作区", "editor"), ("项目 A", "owner")]
    # The super admin who made it is not a member: it shows in the admin list, not in theirs.
    assert made.json()["id"] not in {w["id"] for w in client.get("/api/workspaces").json()}


# ---------------------------------------------------------------- permission catalogue


def test_role_presets_nest() -> None:
    order = [Role.VIEWER, Role.EDITOR, Role.OPERATOR, Role.ADMIN, Role.OWNER]
    for lower, higher in itertools.pairwise(order):
        assert permissions.ROLE_PERMISSIONS[lower] < permissions.ROLE_PERMISSIONS[higher]
    assert permissions.ROLE_PERMISSIONS[Role.OWNER] == {p.key for p in permissions.PERMISSIONS}
    for p in permissions.PERMISSIONS:
        assert p.domain in permissions.FEATURE_OF_DOMAIN, p.key
    assert "publishing.publish" not in permissions.permissions_for(Role.OWNER, frozenset({Feature.CONTENT}))
    assert "workspace.members" in permissions.permissions_for(Role.ADMIN, frozenset())


def test_require_permission() -> None:
    """``require`` checks a key against the role and the workspace's features; ``require_permission``
    is the route dependency, and refuses an unknown key when the route is declared."""
    user = UserOut(id=uuid.uuid4(), email="e@example.com", display_name="E", platform_role=PlatformRole.USER)
    ctx = workspace.WorkspaceContext(
        workspace_id=uuid.uuid4(), user=user, role=Role.EDITOR, features=frozenset({Feature.CONTENT})
    )
    workspace.require(ctx, "variants.write")
    with pytest.raises(workspace.PermissionDenied) as denied:
        workspace.require(ctx, "workspace.members")
    assert denied.value.details == {"permission": "workspace.members"}
    with pytest.raises(workspace.FeatureDisabled):
        workspace.require(ctx, "ai.use")
    with pytest.raises(KeyError):
        workspace.require_permission("nothing.here")
    assert callable(workspace.require_permission("content.write"))

    # What other modules (AI capabilities, MCP) read through the service.
    publish = workspace.permission("publishing.publish")
    assert (publish.risk, publish.domain, publish.feature) == (
        workspace.Risk.PUBLISH,
        "publishing",
        Feature.PUBLISHING,
    )
    assert publish in workspace.PERMISSIONS
    assert workspace.permissions_of(ctx) == permissions.permissions_for(
        Role.EDITOR, frozenset({Feature.CONTENT})
    )


def test_roles_endpoint(client: TestClient, owner: dict) -> None:
    catalogue = {p["key"]: p for p in client.get("/api/roles").json()}

    assert catalogue["publishing.publish"]["roles"] == ["owner", "admin", "operator"]
    assert catalogue["publishing.publish"]["feature"] == "publishing"
    assert catalogue["workspace.owner"]["roles"] == ["owner"]
    assert catalogue["audit.read"]["feature"] is None
    # The keys docs/ai-core.md builds its capabilities on.
    assert {"variants.write", "insights.read", "metrics.write"} <= catalogue.keys()
    assert catalogue["insights.read"]["feature"] == "publishing"


# ---------------------------------------------------------------- command line


def test_recovery_from_the_command_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("THINGPRISM_DATABASE_URL", "THINGPRISM_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("THINGPRISM_DATA_DIR", str(tmp_path))
    cli.main(["users", "list"])  # creates the schema
    engine = create_db_engine(Settings().resolved_database_url)
    with create_session_factory(engine).begin() as session:
        identity.create_user(
            session, NewUser(email="boss@example.com", display_name="Boss", password="x" * 10)
        )

    cli.main(["users", "set-role", "Boss@example.com", "superadmin"])
    monkeypatch.setattr("sys.stdin", io.StringIO("a brand new password\n"))
    cli.main(["users", "reset-password", "boss@example.com", "--stdin"])
    cli.main(["users", "list"])

    out = capsys.readouterr().out
    assert "boss@example.com 现在是超级管理员" in out
    assert "boss@example.com\tBoss\t超级管理员\tactive" in out
    with create_session_factory(engine)() as session:
        assert (
            identity.password_login(session, "boss@example.com", "a brand new password").email
            == "boss@example.com"
        )
    with pytest.raises(SystemExit, match="没有这个用户"):
        cli.main(["users", "set-role", "nobody@example.com", "admin"])

    # A sign-up waiting for approval is approved on the users page, where it also gets its
    # workspace; resetting its password from the command line would let it in without one.
    with create_session_factory(engine).begin() as session:
        identity.create_user(
            session,
            NewUser(email="wait@example.com", display_name="Wait", password="x" * 10),
            status=UserStatus.PENDING,
        )
    monkeypatch.setattr("sys.stdin", io.StringIO("a brand new password\n"))
    capsys.readouterr()
    with pytest.raises(SystemExit, match="等待审核"):
        cli.main(["users", "reset-password", "wait@example.com", "--stdin"])
    cli.main(["users", "list"])
    waiting = [line for line in capsys.readouterr().out.splitlines() if line.startswith("wait@example.com")]
    assert [line.split("\t")[-1] for line in waiting] == ["pending"]
    engine.dispose()
