"""ThingPrism as an MCP server: personal access tokens and the JSON-RPC methods a client uses."""

import uuid
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.modules.mcp.models import AccessToken

from .conftest import add_member, login_as, login_owner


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


def test_a_client_initializes_and_lists_tools(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    mcp = Client(app, workspace_id, _token(client, workspace_id, "read")["token"])

    init = mcp.call(
        "initialize",
        {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
    )["result"]
    assert init["protocolVersion"] == "2025-06-18" and init["serverInfo"]["name"] == "thingprism"
    assert init["capabilities"] == {"tools": {"listChanged": False}}
    old = mcp.call("initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert old["protocolVersion"] == "2025-06-18"
    assert mcp.post({"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202

    assert mcp.tools() == set()
    assert mcp.call("tools/call", {"name": "nope", "arguments": {}})["error"]["code"] == -32602
    assert mcp.call("resources/list")["error"]["code"] == -32601

    batch = mcp.post(
        [
            {"jsonrpc": "2.0", "id": "a", "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/cancelled"},
        ]
    ).json()
    assert batch == [{"jsonrpc": "2.0", "id": "a", "result": {}}]
    assert mcp.post({"id": 5, "method": "ping"}).json()["error"]["code"] == -32600
