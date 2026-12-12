"""ThingPrism as an MCP server: personal access tokens, the JSON-RPC methods a client uses, and the
same tools as AI tasks limited by role and token access."""

import uuid
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core import hooks
from thingprism.core.invocation import ViaKind
from thingprism.modules.ai.models import Suggestion
from thingprism.modules.mcp.models import AccessToken

from .conftest import add_member, login_as


def _token(client: TestClient, workspace_id: str, access: str = "read", **extra: Any) -> dict[str, Any]:
    response = client.post(
        f"/api/workspaces/{workspace_id}/mcp/tokens",
        json={"name": "Claude Desktop", "access": access, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


class Client:
    """An MCP client: no cookies, only the bearer token."""

    def __init__(self, app: FastAPI, workspace_id: str, token: str) -> None:
        self.http = TestClient(app)
        self.url = f"/api/workspaces/{workspace_id}/mcp"
        self.token = token
        self.next_id = 0

    def post(self, payload: Any, **headers: str) -> Any:
        return self.http.post(
            self.url, json=payload, headers={"authorization": f"Bearer {self.token}", **headers}
        )

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.next_id += 1
        response = self.post({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["id"] == self.next_id
        return body

    def tools(self) -> set[str]:
        return {t["name"] for t in self.call("tools/list")["result"]["tools"]}


def test_tokens_are_shown_once_listed_and_revoked(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    created = _token(client, workspace_id, "write", expires_in_days=30)
    assert created["token"].startswith("tpk_") and created["hint"].startswith("tpk_")
    assert created["access_label"] == "可修改" and created["active"] and created["expires_at"]
    listed = client.get(f"/api/workspaces/{workspace_id}/mcp/tokens").json()
    assert [t["name"] for t in listed] == ["Claude Desktop"] and "token" not in listed[0]
    with app.state.session_factory() as session:
        stored = session.scalars(select(AccessToken)).one()
        assert created["token"] not in (stored.token_digest, stored.hint)

    info = client.get(f"/api/workspaces/{workspace_id}/mcp/info").json()
    assert info["path"] == f"/api/workspaces/{workspace_id}/mcp" and "2025-06-18" in info["protocol_versions"]

    add_member(app, workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    _token(client, workspace_id, "read")
    assert len(client.get(f"/api/workspaces/{workspace_id}/mcp/tokens").json()) == 1  # only their own
    assert client.post(f"/api/workspaces/{workspace_id}/mcp/tokens/{created['id']}/revoke").status_code == 404

    mcp = Client(app, workspace_id, created["token"])
    assert mcp.call("ping")["result"] == {}
    from .test_publishing import login_owner

    login_owner(client)
    assert len(client.get(f"/api/workspaces/{workspace_id}/mcp/tokens").json()) == 2  # admins see all
    revoked = client.post(f"/api/workspaces/{workspace_id}/mcp/tokens/{created['id']}/revoke").json()
    assert revoked["active"] is False
    assert mcp.post({"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code == 401
    actions = [e["action"] for e in client.get(f"/api/workspaces/{workspace_id}/audit").json()["items"]]
    assert "mcp.token_revoked" in actions and "mcp.token_created" in actions


def test_requests_need_a_live_token_for_this_workspace(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    token = _token(client, workspace_id)["token"]
    mcp = Client(app, workspace_id, token)
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert mcp.http.post(mcp.url, json=ping).status_code == 401
    assert mcp.http.post(mcp.url, json=ping, headers={"authorization": "Bearer tpk_wrong"}).status_code == 401
    other = Client(app, str(uuid.uuid4()), token)
    assert other.post(ping).status_code == 401
    assert mcp.post(ping, origin="https://evil.example").status_code == 403
    assert mcp.post(ping, origin="http://testserver").status_code == 200

    with app.state.session_factory.begin() as session:
        session.execute(update(AccessToken).values(expires_at=AccessToken.created_at))
    assert mcp.post(ping).status_code == 401


def test_a_client_session_initialize_list_and_call(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    client.post(f"/api/workspaces/{workspace_id}/works", json={"title": "手作陶杯"})
    mcp = Client(app, workspace_id, _token(client, workspace_id, "read")["token"])

    init = mcp.call(
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
    )["result"]
    assert init["protocolVersion"] == "2025-06-18" and init["serverInfo"]["name"] == "thingprism"
    assert init["capabilities"]["tools"] == {"listChanged": False} and "prompts" in init["capabilities"]
    old = mcp.call("initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert old["protocolVersion"] == "2025-06-18"
    assert mcp.post({"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202

    listed = mcp.call("tools/list")["result"]["tools"]
    names = {t["name"] for t in listed}
    assert {"workspace_overview", "list_works", "get_variant"} <= names
    assert not names & {"create_work", "publish", "propose_text"}  # a read token
    works = next(t for t in listed if t["name"] == "list_works")
    assert works["annotations"]["readOnlyHint"] is True and works["inputSchema"]["type"] == "object"

    result = mcp.call("tools/call", {"name": "list_works", "arguments": {"query": "陶杯"}})["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["works"][0]["title"] == "手作陶杯"
    assert "手作陶杯" in result["content"][0]["text"]
    missing = mcp.call("tools/call", {"name": "get_work", "arguments": {"work_id": str(uuid.uuid4())}})[
        "result"
    ]
    assert missing["isError"] is True and "作品不存在" in missing["content"][0]["text"]
    bad = mcp.call("tools/call", {"name": "get_work", "arguments": {"work_id": "x"}})["result"]
    assert bad["isError"] is True and "参数有误" in bad["content"][0]["text"]
    assert mcp.call("tools/call", {"name": "publish", "arguments": {}})["error"]["code"] == -32602

    prompts = mcp.call("prompts/list")["result"]["prompts"]
    assert {"daily_check", "weekly_review"} <= {p["name"] for p in prompts}
    prompt = mcp.call("prompts/get", {"name": "daily_check"})["result"]
    assert prompt["messages"][0]["role"] == "user" and "巡检" in prompt["messages"][0]["content"]["text"]
    assert mcp.call("prompts/get", {"name": "nope"})["error"]["code"] == -32602
    assert mcp.call("resources/list")["error"]["code"] == -32601

    batch = mcp.post(
        [
            {"jsonrpc": "2.0", "id": "a", "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/cancelled"},
        ]
    ).json()
    assert batch == [{"jsonrpc": "2.0", "id": "a", "result": {}}]
    assert mcp.post({"id": 5, "method": "ping"}).json()["error"]["code"] == -32600


@pytest.mark.parametrize(
    ("role", "access", "has", "lacks"),
    [
        ("viewer", "publish", {"list_works"}, {"create_work", "publish"}),
        ("editor", "publish", {"create_work", "propose_text"}, {"publish", "check_logins"}),
        ("operator", "write", {"check_logins"}, {"publish"}),
        ("operator", "publish", {"publish", "retry_publish", "check_logins"}, {"tag_accounts"}),
    ],
)
def test_tools_follow_the_role_and_the_token(
    app: FastAPI,
    client: TestClient,
    workspace_id: str,
    role: str,
    access: str,
    has: set[str],
    lacks: set[str],
) -> None:
    add_member(app, workspace_id, f"{role}@example.com", role)
    login_as(client, f"{role}@example.com")
    mcp = Client(app, workspace_id, _token(client, workspace_id, access)["token"])
    tools = mcp.tools()
    assert has <= tools and not lacks & tools


def test_writing_over_mcp_leaves_a_suggestion_and_follows_role_changes(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")
    token = _token(client, workspace_id, "write")["token"]
    work = client.post(f"/api/workspaces/{workspace_id}/works", json={"title": "春季上新"}).json()
    mcp = Client(app, workspace_id, token)

    result = mcp.call(
        "tools/call",
        {
            "name": "propose_text",
            "arguments": {"document_id": work["master_document_id"], "text": "青瓷杯到了。"},
        },
    )["result"]
    assert result["isError"] is False and result["structuredContent"]["link"].endswith("/edit")
    with app.state.session_factory() as session:
        suggestion = session.scalars(select(Suggestion)).one()
        assert suggestion.status == "pending" and suggestion.replacement == "青瓷杯到了。"
    conversation = client.get(
        f"/api/workspaces/{workspace_id}/ai/conversations", params={"work_id": work["id"]}
    ).json()[0]
    assert conversation["title"].startswith("MCP · Claude Desktop")

    from thingprism.modules.workspace.models import Membership

    with app.state.session_factory.begin() as session:
        session.execute(update(Membership).where(Membership.role == "editor").values(role="viewer"))
    assert "propose_text" not in mcp.tools()


def test_hooks_see_mcp_calls_deny_them_or_make_them_wait_for_a_member(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    account = client.post(
        f"/api/workspaces/{workspace_id}/accounts", json={"platform": "xiaohongshu", "name": "主号"}
    )
    assert account.status_code == 201, account.text
    mcp = Client(app, workspace_id, _token(client, workspace_id, "write")["token"])
    agent = f"/api/workspaces/{workspace_id}/agent"
    ran: list[tuple[str, bool]] = []

    def rules(use: hooks.ToolUse) -> hooks.Verdict | None:
        assert use.via.kind is ViaKind.MCP and use.via.label == "MCP · Claude Desktop"
        if use.tool == "list_works":
            return hooks.Verdict(hooks.Decision.DENY, "工作区规则：不能列出作品")
        if use.tool in {"workspace_overview", "pause_accounts"}:
            return hooks.Verdict(hooks.Decision.ASK, "先问一下成员")
        return None

    removers = [
        hooks.on(hooks.HookEvent.PRE_TOOL_USE, rules),
        hooks.on(hooks.HookEvent.POST_TOOL_USE, lambda o: ran.append((o.use.tool, o.duration_ms >= 0))),
    ]
    try:
        denied = mcp.call("tools/call", {"name": "list_works", "arguments": {}})["result"]
        assert denied["isError"] and denied["content"][0]["text"] == "工作区规则：不能列出作品"
        assert client.get(f"{agent}/tasks").json()["total"] == 0

        # "ask" waits in ThingPrism like a publishing call, a read as well as a change.
        waiting = [
            mcp.call("tools/call", {"name": name, "arguments": arguments})["result"]
            for name, arguments in [
                ("workspace_overview", {}),
                ("pause_accounts", {"account_ids": [account.json()["id"]], "paused": True}),
            ]
        ]
        for result in waiting:
            assert result["isError"] is False, result
            assert result["structuredContent"]["status"] == "waiting_approval"
            assert "先问一下成员" in result["structuredContent"]["summary"]
        assert ran == []
        record = client.get(f"{agent}/tasks").json()["items"][0]
        assert record["source"] == "mcp" and record["waiting"] == 2

        for result in waiting:
            step_id = result["structuredContent"]["step_id"]
            decided = client.post(
                f"{agent}/tasks/{record['id']}/steps/{step_id}/decision", json={"approve": True}
            )
            assert decided.status_code == 200, decided.text
    finally:
        for remove in removers:
            remove()
    assert ran == [("workspace_overview", True), ("pause_accounts", True)]
    detail = client.get(f"{agent}/tasks/{record['id']}").json()
    assert detail["status"] == "done"
    assert [(s["tool"], s["status"]) for s in detail["steps"]] == [
        ("workspace_overview", "done"),
        ("pause_accounts", "done"),
    ]
    assert all(s["duration_ms"] is not None for s in detail["steps"])
    assert client.get(f"/api/workspaces/{workspace_id}/accounts/{account.json()['id']}").json()["paused"]
