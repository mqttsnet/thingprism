"""Members and invitations, proxies, and the browser viewer (login and takeover sessions)."""

import socket
import threading
import uuid
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.integrations import proxies
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import BrowserSession, Environment, Runner
from thingprism.modules.dispatch import service as dispatch
from thingprism.modules.workspace.models import Invitation, Workspace
from thingprism.runner.protocol import Hello

from .conftest import MEMBER_PASSWORD, add_member, login_as
from .test_publishing import FakeRunner

# ---------------------------------------------------------------- members and invitations


def _invite(client: TestClient, workspace_id: str, **body: Any) -> dict[str, Any]:
    response = client.post(f"/api/workspaces/{workspace_id}/invitations", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_an_invitation_link_creates_the_account_and_joins(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    invitation = _invite(client, workspace_id, role="operator", note="运营小王")
    assert invitation["status"] == "pending" and len(invitation["token"]) > 20
    listed = client.get(f"/api/workspaces/{workspace_id}/invitations").json()
    assert "token" not in listed[0]

    visitor = TestClient(app)
    info = visitor.get(f"/api/invitations/{invitation['token']}").json()
    assert info["role"] == "operator" and info["inviter_name"] == "Owner" and info["status"] == "pending"
    missing = visitor.post(f"/api/invitations/{invitation['token']}/accept", json={})
    assert missing.status_code == 400 and missing.json()["error"]["code"] == "account_required"
    joined = visitor.post(
        f"/api/invitations/{invitation['token']}/accept",
        json={"email": "Wang@Example.com", "display_name": "小王", "password": MEMBER_PASSWORD},
    )
    assert joined.status_code == 200, joined.text
    assert joined.json()["role"] == "operator"
    # The new account is logged in.
    assert visitor.get("/api/auth/me").json()["email"] == "wang@example.com"

    again = TestClient(app).post(
        f"/api/invitations/{invitation['token']}/accept",
        json={"email": "other@example.com", "display_name": "x", "password": MEMBER_PASSWORD},
    )
    assert again.status_code == 410 and again.json()["error"]["details"] == {"status": "accepted"}
    members = {m["email"]: m["role"] for m in client.get(f"/api/workspaces/{workspace_id}/members").json()}
    assert members["wang@example.com"] == "operator"
    actions = [e["action"] for e in client.get(f"/api/workspaces/{workspace_id}/audit").json()["items"]]
    assert actions[:2] == ["member.joined", "member.invited"]


def test_invitations_for_one_email_expire_and_can_be_revoked(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "editor")
    for_bob = _invite(client, workspace_id, role="editor", email="bob@example.com")
    stranger = TestClient(app).post(
        f"/api/invitations/{for_bob['token']}/accept",
        json={"email": "eve@example.com", "display_name": "Eve", "password": MEMBER_PASSWORD},
    )
    assert stranger.status_code == 403 and stranger.json()["error"]["code"] == "invitation_email_mismatch"

    # A logged-in member of the workspace is already in.
    member = TestClient(app)
    login_as(member, "editor@example.com")
    open_invite = _invite(client, workspace_id, role="viewer")
    assert member.post(f"/api/invitations/{open_invite['token']}/accept", json={}).status_code == 409

    revoked = client.delete(f"/api/workspaces/{workspace_id}/invitations/{open_invite['id']}")
    assert revoked.json()["status"] == "revoked"
    assert TestClient(app).get(f"/api/invitations/{open_invite['token']}").json()["status"] == "revoked"

    with app.state.session_factory.begin() as session:
        session.execute(update(Invitation).values(expires_at=utcnow() - timedelta(minutes=1)))
    assert TestClient(app).get(f"/api/invitations/{for_bob['token']}").json()["status"] == "expired"
    assert TestClient(app).get("/api/invitations/not-a-token").status_code == 404


def test_only_owners_hand_out_admin_and_the_last_owner_stays(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "admin@example.com", "admin")
    add_member(app, workspace_id, "op@example.com", "operator")
    ids = {m["email"]: m["user_id"] for m in client.get(f"/api/workspaces/{workspace_id}/members").json()}
    owner_id = ids["owner@example.com"]
    last = client.patch(f"/api/workspaces/{workspace_id}/members/{owner_id}", json={"role": "admin"})
    assert last.status_code == 409 and last.json()["error"]["code"] == "last_owner"

    admin = TestClient(app)
    login_as(admin, "admin@example.com")
    base = f"/api/workspaces/{workspace_id}"
    assert admin.post(f"{base}/invitations", json={"role": "admin"}).status_code == 403
    assert admin.post(f"{base}/invitations", json={"role": "operator"}).status_code == 201
    assert admin.patch(f"{base}/members/{ids['op@example.com']}", json={"role": "editor"}).status_code == 200
    assert admin.delete(f"{base}/members/{owner_id}").status_code == 403

    viewer = TestClient(app)
    login_as(viewer, "op@example.com")
    assert viewer.get(f"{base}/invitations").status_code == 403


def test_removing_a_member_drops_their_account_grants(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    base = f"/api/workspaces/{workspace_id}"
    add_member(app, workspace_id, "op@example.com", "operator")
    op_id = next(m["user_id"] for m in client.get(f"{base}/members").json() if m["email"] == "op@example.com")
    account = client.post(f"{base}/accounts", json={"platform": "douyin", "name": "主号"}).json()
    assert (
        client.put(f"{base}/accounts/{account['id']}/grants", json={"user_ids": [op_id]}).status_code == 200
    )
    assert client.delete(f"{base}/members/{op_id}").status_code == 204
    assert client.get(f"{base}/accounts/{account['id']}").json()["grants"] == []


# ---------------------------------------------------------------- proxies


def test_proxy_passwords_are_sealed_and_kept(
    app: FastAPI, client: TestClient, workspace_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = f"/api/workspaces/{workspace_id}/proxies"
    created = client.post(
        base,
        json={
            "name": "上海 1",
            "host": "proxy.example",
            "port": 8080,
            "username": "u1",
            "password": "secret-pass",
        },
    )
    assert created.status_code == 201, created.text
    proxy = created.json()
    assert proxy["password_hint"] == "••••ss" or "secret" not in str(proxy)
    assert "secret-pass" not in created.text

    seen: list[str | None] = []

    def fake_check(url: str | None, check_url: str = "", **_: Any) -> proxies.ProxyCheckResult:
        seen.append(url)
        return proxies.ProxyCheckResult("203.0.113.7", "中国 上海 · Example ISP", 88, None)

    monkeypatch.setattr(proxies, "check", fake_check)
    checked = client.post(f"{base}/{proxy['id']}/check").json()
    assert seen == ["http://u1:secret-pass@proxy.example:8080"]
    assert checked["check"]["ip"] == "203.0.113.7" and checked["check"]["latency_ms"] == 88

    # Leaving the password out keeps it; an empty one removes it.
    kept = client.put(
        f"{base}/{proxy['id']}",
        json={"name": "上海 1", "host": "proxy.example", "port": 8081, "username": "u1"},
    )
    assert kept.json()["password_hint"] == proxy["password_hint"]
    assert kept.json()["check"]["ip"] is None  # a changed address needs a new check
    client.post(f"{base}/{proxy['id']}/check")
    assert seen[-1] == "http://u1:secret-pass@proxy.example:8081"
    removed = client.put(
        f"{base}/{proxy['id']}",
        json={"name": "上海 1", "host": "proxy.example", "port": 8081, "username": "u1", "password": ""},
    )
    assert removed.json()["password_hint"] is None

    socks = client.post(
        base,
        json={
            "name": "s5",
            "kind": "socks5",
            "host": "10.1.1.1",
            "port": 1080,
            "username": "a",
            "password": "b",
        },
    )
    # Chromium has no SOCKS5 login; the runner relays such a proxy and signs in for it.
    assert socks.status_code == 201 and socks.json()["password_hint"]
    plain_socks = client.post(base, json={"name": "s5", "kind": "socks5", "host": "10.1.1.1", "port": 1080})
    assert plain_socks.status_code == 201

    add_member(app, workspace_id, "op@example.com", "operator")
    login_as(client, "op@example.com")
    assert client.get(base).status_code == 403


def test_proxy_check_reads_the_exit_address() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "ip": "198.51.100.4",
                "city": "Hangzhou",
                "region": "Zhejiang",
                "country": "CN",
                "org": "AS1 Net",
            },
        )

    result = proxies.check(None, "https://ipinfo.test/json", transport=httpx2.MockTransport(handler))
    assert result.ok and result.ip == "198.51.100.4"
    assert result.location is not None and "Hangzhou" in result.location and "AS1 Net" in result.location

    def auth(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(407)

    denied = proxies.check(None, "https://ipinfo.test/json", transport=httpx2.MockTransport(auth))
    assert not denied.ok and denied.error is not None and "认证" in denied.error

    def garbage(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="<html>")

    assert (
        proxies.check(None, "https://ipinfo.test/json", transport=httpx2.MockTransport(garbage)).error
        == "检测服务的回复看不懂"
    )

    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    failed = proxies.check(None, "https://ipinfo.test/json", transport=httpx2.MockTransport(down))
    assert failed.error is not None and failed.error.startswith("连接失败")


def test_a_proxy_that_does_not_speak_socks_is_a_failed_check() -> None:
    """Something listening on the SOCKS port that answers like a web server: the SOCKS library
    raises its own error, which the check reports instead of letting it escape."""
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]

    def answer() -> None:
        connection, _ = server.accept()
        with connection:
            connection.recv(64)
            connection.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    try:
        result = proxies.check(f"socks5://127.0.0.1:{port}", "http://ipinfo.test/json", timeout=5)
    finally:
        thread.join(5)
        server.close()
    assert result.error == "代理连接失败：代理的回应和所选类型对不上，检查类型（HTTP、HTTPS、SOCKS5）是否选对"


def test_proxy_check_errors_are_explained_in_chinese() -> None:
    def fails(error: Exception) -> str | None:
        def handler(request: httpx2.Request) -> httpx2.Response:
            raise error

        return proxies.check(None, "https://ipinfo.test/json", transport=httpx2.MockTransport(handler)).error

    assert (
        fails(httpx2.ConnectError("[Errno -2] Name or service not known"))
        == "连接失败：找不到这个主机，检查地址是否写对"
    )
    assert (
        fails(httpx2.ConnectError("[Errno 111] Connection refused"))
        == "连接失败：对方拒绝连接，检查端口是否正确、代理是否在运行"
    )
    assert (
        fails(httpx2.ProxyError("407 Proxy Authentication Required"))
        == "代理连接失败：代理要求认证：用户名或密码不正确"
    )
    assert (
        fails(httpx2.ProxyError("Proxy Server could not connect: Host unreachable."))
        == "代理连接失败：代理连不上外网"
    )
    # Anything else keeps the library's words, so a report still says what happened.
    assert fails(httpx2.ConnectError("something new")) == "连接失败：something new"


# ---------------------------------------------------------------- browser viewer


class Viewer:
    def __init__(self, app: FastAPI, client: TestClient, workspace_id: str) -> None:
        self.client = client
        self.base = f"/api/workspaces/{workspace_id}"
        created = client.post(f"{self.base}/runners", json={"name": "工作室电脑"}).json()
        self.runner_id = created["id"]
        self.runner = FakeRunner(app, created["token"])
        self.runner.hello()
        self.account = client.post(
            f"{self.base}/accounts", json={"platform": "douyin", "name": "主号", "runner_id": self.runner_id}
        ).json()

    def start(self, kind: str = "login") -> Any:
        return self.client.post(f"{self.base}/accounts/{self.account['id']}/sessions", json={"kind": kind})


@pytest.fixture
def viewer(app: FastAPI, client: TestClient, workspace_id: str) -> Viewer:
    return Viewer(app, client, workspace_id)


def test_login_streams_the_page_and_passes_input_back(viewer: Viewer) -> None:
    client, base = viewer.client, viewer.base
    started = viewer.start()
    assert started.status_code == 201, started.text
    sid = started.json()["id"]
    assert started.json()["status"] == "requested"
    # Opening it again returns the same session.
    assert viewer.start().json()["id"] == sid
    assert client.get(f"{base}/browser-sessions/{sid}/frame").status_code == 204

    task = viewer.runner.next()
    assert task is not None and task["kind"] == "session" and task["session_kind"] == "login"
    assert task["platform"] == "douyin" and task["environment"]["id"] == viewer.account["environment"]["id"]

    # The viewer has been asking for frames: the runner sends them quickly.
    ack = viewer.runner.frame(sid, logged_in=False)
    assert ack == {"actions": [], "closed": False, "watching": True}
    frame = client.get(f"{base}/browser-sessions/{sid}/frame")
    assert frame.status_code == 200 and frame.headers["content-type"] == "image/jpeg"
    seq = int(frame.headers["x-frame-seq"])
    assert client.get(f"{base}/browser-sessions/{sid}/frame", params={"after": seq}).status_code == 204
    state = client.get(f"{base}/browser-sessions/{sid}").json()
    assert state["status"] == "open" and state["page_title"] == "creator" and state["frame_seq"] == seq

    actions = [
        {"type": "click", "x": 0.5, "y": 0.25},
        {"type": "text", "text": "13800000000"},
        {"type": "key", "key": "Enter"},
    ]
    assert client.post(f"{base}/browser-sessions/{sid}/input", json={"actions": actions}).status_code == 204
    bad_key = client.post(
        f"{base}/browser-sessions/{sid}/input", json={"actions": [{"type": "key", "key": "Meta+Q"}]}
    )
    assert bad_key.status_code == 400 and bad_key.json()["error"]["code"] == "key_not_allowed"
    no_position = client.post(f"{base}/browser-sessions/{sid}/input", json={"actions": [{"type": "click"}]})
    assert no_position.status_code == 400

    ack = viewer.runner.frame(sid, logged_in=True)
    assert [a["type"] for a in ack["actions"]] == ["click", "text", "key"] and ack["watching"] is True
    account = client.get(f"{base}/accounts/{viewer.account['id']}").json()
    assert account["status"] == "active" and account["last_login_at"] is not None
    assert account["lease"]["holder_kind"] == "login"

    closed = client.post(f"{base}/browser-sessions/{sid}/close").json()
    assert closed["status"] == "closed"
    assert viewer.runner.frame(sid)["closed"] is True
    viewer.runner.end(sid, reason="done", logged_in=True)
    assert client.get(f"{base}/accounts/{viewer.account['id']}").json()["lease"] is None
    gone = client.post(f"{base}/browser-sessions/{sid}/input", json={"actions": [{"type": "reload"}]})
    assert gone.status_code == 400 and gone.json()["error"]["code"] == "session_closed"


def test_a_session_needs_an_online_runner_and_access(app: FastAPI, viewer: Viewer) -> None:
    client, base = viewer.client, viewer.base
    sid = viewer.start().json()["id"]
    add_member(app, base.rsplit("/", 1)[-1], "op@example.com", "operator")
    other = TestClient(app)
    login_as(other, "op@example.com")
    assert other.get(f"{base}/browser-sessions/{sid}/frame").status_code == 403
    assert (
        other.post(f"{base}/accounts/{viewer.account['id']}/sessions", json={"kind": "login"}).status_code
        == 403
    )

    # A runner that stopped answering: the session ends and the account is free again.
    with app.state.session_factory.begin() as session:
        session.execute(
            update(BrowserSession)
            .where(BrowserSession.id == uuid.UUID(sid))
            .values(heartbeat_at=utcnow() - timedelta(minutes=5))
        )
    with app.state.session_factory.begin() as session:
        dispatch.sweep(session, app.state.session_hub)
    ended = client.get(f"{base}/browser-sessions/{sid}").json()
    assert ended["status"] == "failed" and "没有响应" in (ended["end_reason"] or "")
    assert client.get(f"{base}/accounts/{viewer.account['id']}").json()["lease"] is None

    offline = client.post(
        f"{base}/accounts", json={"platform": "douyin", "name": "无节点", "runner_id": None}
    ).json()
    refused = client.post(f"{base}/accounts/{offline['id']}/sessions", json={"kind": "login"})
    assert refused.status_code == 409 and refused.json()["error"]["code"] in {"no_runner", "runner_offline"}


def test_the_runner_only_touches_its_own_sessions(app: FastAPI, viewer: Viewer) -> None:
    sid = viewer.start().json()["id"]
    assert viewer.runner.next() is not None
    viewer.runner.frame(sid)
    stranger = viewer.client.post(f"{viewer.base}/runners", json={"name": "别的节点"}).json()
    other = FakeRunner(app, stranger["token"])
    pushed = other.http.post(
        f"/api/runner/sessions/{sid}/frame", content=b"\xff\xd8", headers={"Content-Type": "image/jpeg"}
    )
    assert pushed.status_code == 200 and pushed.json()["closed"] is True
    other.end(sid, reason="hijack")
    # The real session carries on, with its frame.
    state = viewer.client.get(f"{viewer.base}/browser-sessions/{sid}").json()
    assert state["status"] == "open" and state["frame_seq"] == 1
    assert viewer.runner.frame(sid)["closed"] is False
    assert other.next() is None


def test_editing_the_environment(viewer: Viewer, client: TestClient) -> None:
    base = viewer.base
    second = client.post(f"{base}/runners", json={"name": "备用"}).json()
    env = client.put(
        f"{base}/accounts/{viewer.account['id']}/environment",
        json={
            "runner_id": second["id"],
            "locale": "zh-CN",
            "timezone": "Asia/Shanghai",
            "viewport_width": 1440,
            "viewport_height": 900,
        },
    )
    assert env.status_code == 200, env.text
    account = client.get(f"{base}/accounts/{viewer.account['id']}").json()
    assert (
        account["environment"]["runner_name"] == "备用" and account["environment"]["viewport_width"] == 1440
    )
    # The profile stays on the old machine: log in again on the new one.
    assert account["status"] == "logged_out"
    assert (
        client.patch(f"{base}/accounts/{viewer.account['id']}", json={"disabled": True}).json()["status"]
        == "disabled"
    )


def test_every_workspace_gets_one_embedded_runner(app: FastAPI, workspace_id: str) -> None:
    """The watcher makes the runner before the first account, and a racing request reuses it."""
    factory = app.state.session_factory
    with factory.begin() as session:
        first = accounts.ensure_embedded_runners(session)
    assert len(first) == 1
    with factory.begin() as session:
        assert accounts.ensure_embedded_runners(session) == first
        runner = session.get(Runner, first[0])
        assert runner is not None and str(runner.workspace_id) == workspace_id

    # A request whose lookup ran before the runner existed tries to insert another one: the
    # index refuses it, the request uses the existing runner and its transaction stays usable.
    with factory.begin() as session:
        session.scalar = lambda *args, **kwargs: None  # type: ignore[method-assign]
        assert accounts.embedded_runner(session, uuid.UUID(workspace_id)).id == first[0]
        assert session.scalars(select(Runner.id)).all() == first


def test_embedded_runners_keep_each_others_profiles(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    """Every workspace's embedded runner keeps browser profiles in the server's one data directory.
    One that reports another workspace's profile must not be told to delete it, or that workspace's
    accounts are signed out. A remote runner still forgets profiles that are not its own."""
    base = f"/api/workspaces/{workspace_id}"
    account = client.post(f"{base}/accounts", json={"platform": "xiaohongshu", "name": "主号"}).json()
    env_id = uuid.UUID(account["environment"]["id"])
    factory = app.state.session_factory
    with factory.begin() as session:
        session.add(Workspace(name="另一个工作区"))
        session.flush()
        accounts.ensure_embedded_runners(session)
        ours = accounts.embedded_runner(session, uuid.UUID(workspace_id)).id
        session.execute(update(Environment).where(Environment.id == env_id).values(runner_id=ours))
        theirs = session.scalars(select(Runner.id).where(Runner.kind == "embedded", Runner.id != ours)).one()

    def forget(runner_id: uuid.UUID) -> list[uuid.UUID]:
        with factory.begin() as session:
            hello = Hello(version="test", platforms=[], browser=None, environments=[env_id])
            return dispatch.hello(session, runner_id, hello, check_url="").forget

    assert forget(theirs) == []
    assert forget(ours) == []
    remote = client.post(f"{base}/runners", json={"name": "机房 A"}).json()
    assert FakeRunner(app, remote["token"]).hello(environments=[str(env_id)])["forget"] == [str(env_id)]

    assert client.delete(f"{base}/accounts/{account['id']}").status_code == 204
    assert forget(theirs) == [env_id]
