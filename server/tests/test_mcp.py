"""ThingPrism as an MCP server: personal access tokens and the JSON-RPC methods a client uses."""

import json
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.integrations.toolkit.client import Link
from thingprism.integrations.web import AddressRule
from thingprism.modules.accounts.models import Account
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Instance
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.mcp import public
from thingprism.modules.mcp.models import AccessToken
from thingprism.modules.mcp.public import PublicServers
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.toolkit import merging
from thingprism.modules.toolkit.models import ToolkitItem
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport
from thingprism.modules.workspace import permissions
from thingprism.modules.workspace.models import Membership
from thingprism.modules.workspace.schemas import Role

from .conftest import add_member, login_as, login_owner
from .hub import OTHER_TOOL, TOOL, Computer, Hub


def _token(client: TestClient, workspace_id: str, access: str = "read", **extra: Any) -> dict[str, Any]:
    response = client.post(
        f"/api/workspaces/{workspace_id}/mcp/tokens",
        json={"name": "Claude Desktop", "access": access, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


LOOKING = {"list_accounts", "get_recommended_account", "get_usage", "list_proxies", "list_windows"}
CHANGING = {"start_window", "switch_account"}
HERE = "127.0.0.1"
FAKE = str(Path(__file__).with_name("fake_mcp.py"))
CANARY = "canary-secret-value"


class Client:
    """An MCP client: no cookies, only the bearer token. Without ``workspace_id`` it uses the gateway's
    address, where the key decides."""

    def __init__(self, app: FastAPI, workspace_id: str | None, token: str, ip: str = HERE) -> None:
        self.http = TestClient(app, client=(ip, 50000))
        self.url = f"/api/workspaces/{workspace_id}/mcp" if workspace_id else "/mcp"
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

    def use(self, name: str, **arguments: Any) -> dict[str, Any]:
        """The structured answer of a tool that worked."""
        result = self.call("tools/call", {"name": name, "arguments": arguments})["result"]
        assert not result.get("isError"), result
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        return result["structuredContent"]

    def refusal(self, name: str, **arguments: Any) -> str:
        """The code of a tool that did not work."""
        result = self.call("tools/call", {"name": name, "arguments": arguments})["result"]
        assert result["isError"] is True, result
        return result["structuredContent"]["error"]["code"]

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

    assert mcp.tools() == LOOKING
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


# ------------------------------------------------------------------ our own tools


def _mcp(hub: Hub, access: str = "read", *, ip: str = HERE, root: bool = False) -> Client:
    token = _token(hub.client, hub.workspace_id, access)["token"]
    return Client(hub.app, None if root else hub.workspace_id, token, ip)


def _app_key(hub: Hub, **values: Any) -> str:
    body = {"name": "Cherry Studio", "mcp": True, **values}
    return hub.call("POST", "/gateway/apps", status=201, json=body)["key"]


def test_changing_things_is_offered_only_here_and_only_on_purpose(hub: Hub) -> None:
    assert _mcp(hub).tools() == LOOKING
    assert _mcp(hub, "write").tools() == LOOKING | CHANGING
    away = _mcp(hub, "write", ip="192.168.1.9")
    assert away.tools() == LOOKING
    id = str(uuid.uuid4())
    assert away.refusal("start_window", window_id=id) == "mcp_only_here"
    assert _mcp(hub).refusal("start_window", window_id=id) == "mcp_read_only"
    app = Client(hub.app, None, _app_key(hub))
    assert app.tools() == LOOKING and app.refusal("start_window", window_id=id) == "mcp_only_here"


def test_tools_describe_themselves(hub: Hub) -> None:
    listed = _mcp(hub, "write").call("tools/list")["result"]["tools"]
    for tool in listed:
        assert tool["description"].isascii() and tool["inputSchema"]["type"] == "object"
        assert tool["annotations"]["readOnlyHint"] is (tool["name"] in LOOKING)
    from thingprism.modules.mcp.tools import TOOLS

    assert all(tool.feature is permissions.BY_KEY[tool.permission].feature for tool in TOOLS)


def test_a_viewer_does_not_get_what_the_role_does_not_allow(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "viewer@example.com", "viewer")
    login_as(hub.client, "viewer@example.com")
    viewer = _mcp(hub, "write")
    assert viewer.tools() == LOOKING
    assert viewer.refusal("start_window", window_id=str(uuid.uuid4())) == "permission_denied"


def test_accounts_quota_and_which_one_is_next(hub: Hub) -> None:
    full, low = hub.account("Full", email="full@example.com"), hub.account("Low")
    unknown = hub.account("Unknown", provider=OTHER_TOOL)
    hub.quota(full, five=80, week=60)
    hub.quota(low, five=90, week=10)
    mcp = _mcp(hub)
    found = {a["name"]: a for a in mcp.use("list_accounts")["accounts"]}
    assert set(found) == {"Full", "Low", "Unknown"} and "full@example.com" not in json.dumps(found)
    windows = {w["window"]: w["remaining_percent"] for w in found["Full"]["quota"]["windows"]}
    assert windows == {"five_hour": 80, "week": 60}
    assert found["Unknown"]["quota"] is None  # unknown is never shown as 0
    assert [a["name"] for a in mcp.use("list_accounts", provider=OTHER_TOOL)["accounts"]] == ["Unknown"]

    # Without a pool the tightest window decides, and an account nobody knows about is better than none.
    assert mcp.use("get_recommended_account", provider=TOOL)["account"]["id"] == str(full)
    assert mcp.use("get_recommended_account", provider=OTHER_TOOL)["account"]["id"] == str(unknown)
    assert mcp.refusal("get_recommended_account", provider="nope") == "provider_not_found"
    body = {"name": "Work", "use": "launch", "provider": TOOL, "account_ids": [str(low)]}
    hub.call("POST", "/pools", status=201, json=body)
    chosen = mcp.use("get_recommended_account", provider=TOOL)
    assert chosen["pool"] == "Work" and (chosen["account"] or {}).get("id") in (None, str(low))
    hub.call("PATCH", f"/accounts/{low}", json={"paused": True})
    nobody = mcp.use("get_recommended_account", provider=TOOL)
    assert nobody["account"] is None and nobody["reason"]["code"]


def test_what_belongs_to_another_member_is_not_there(hub: Hub) -> None:
    """The same as on the pages: a sign-in belongs to who made it, admins included."""
    with hub.session() as session:
        owner = session.scalars(select(User.id)).one()
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    with hub.session() as session:
        member = session.scalars(select(User.id).where(User.id != owner)).one()
    here = hub.computer()
    theirs, mine = hub.account("Canary", computer=here), hub.account("Mine", computer=here)
    hub.account("Team key", provider="openai")
    with hub.session() as session:
        session.get_one(Account, theirs).owner_id = owner
        session.get_one(Account, mine).owner_id = member
        for account, tokens in ((theirs, 1000), (mine, 7)):
            count = TokenCount.of(input=tokens)
            report = UsageReport(
                source="tool",
                provider=TOOL,
                external_id=str(account),
                account_id=account,
                at=utcnow(),
                tokens=count,
            )
            usage.record(session, hub.ws, [report])
    login_as(hub.client, "member@example.com")
    for mcp in (_mcp(hub, "write"), _mcp(hub, root=True)):
        assert {a["name"] for a in mcp.use("list_accounts")["accounts"]} == {"Mine", "Team key"}
        chosen = mcp.use("get_recommended_account", provider=TOOL)["account"]
        assert chosen is None or chosen["name"] == "Mine"
        used = mcp.use("get_usage", days=1)
        assert used["total"]["total"] == 7
        answers = [mcp.use(tool) for tool in ("list_accounts", "get_usage", "list_windows")]
        assert "Canary" not in json.dumps(answers) and str(theirs) not in json.dumps(answers)
    login_owner(hub.client)
    assert "Mine" not in {a["name"] for a in _mcp(hub).use("list_accounts")["accounts"]}


def test_a_token_does_not_come_back_with_its_member(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    login_as(hub.client, "member@example.com")
    mcp = _mcp(hub)
    assert mcp.tools()
    member = hub.client.get("/api/auth/me").json()["id"]
    login_owner(hub.client)
    hub.call("DELETE", f"/members/{member}")
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert mcp.post(ping).status_code == 401
    with hub.session() as session:
        assert session.scalars(select(AccessToken)).one().revoked_at is not None
        session.add(Membership(workspace_id=hub.ws, user_id=uuid.UUID(member), role=Role.MEMBER))
    assert mcp.post(ping).status_code == 401  # they are back, the old token is not


def test_usage_and_proxies(hub: Hub) -> None:
    with hub.session() as session:
        row = Proxy(
            workspace_id=hub.ws, name="Tokyo", kind="socks5", host="p.secret.example", port=1, state="ok"
        )
        session.add(row)
    mcp = _mcp(hub)
    (proxy,) = mcp.use("list_proxies")["proxies"]
    assert proxy["name"] == "Tokyo" and proxy["state"] == "ok" and "secret" not in json.dumps(proxy)
    usage = mcp.use("get_usage", days=30, timezone="Asia/Shanghai")
    assert usage["requests"] == 0 and usage["updated_at"] is None and usage["by_account"] == []
    wrong = mcp.call("tools/call", {"name": "get_usage", "arguments": {"days": 5, "x": CANARY}})["error"]
    assert wrong["code"] == -32602 and "days" in wrong["message"] and CANARY not in wrong["message"]


@pytest.fixture
def window(hub: Hub) -> tuple[Computer, str, uuid.UUID]:
    """A computer, a window on it, and the account it runs with."""
    here = hub.computer()
    account = hub.account(computer=here)
    body = {
        "name": "Site", "provider": TOOL, "device_id": str(here.id), "working_dir": "/home/someone/site",
        "account_id": str(account), "start": False,
    }  # fmt: skip
    return here, hub.call("POST", "/instances", status=201, json=body)["id"], account


def test_a_window_is_started_from_this_computer(hub: Hub, window: tuple[Computer, str, uuid.UUID]) -> None:
    here, id, account = window
    mcp = _mcp(hub, "write")
    (listed,) = mcp.use("list_windows")["windows"]
    assert (listed["id"], listed["project"], listed["account_id"]) == (id, "site", str(account))
    here.commands()
    assert mcp.use("start_window", window_id=id)["window"]["state"] == "launching"
    assert here.command("launch").payload
    assert mcp.refusal("start_window", window_id=id) == "window_already_open"
    events = hub.call("GET", "/audit")["items"]
    started = next(e for e in events if e["action"] == "instance.started")
    assert "Claude Desktop" in json.dumps(started, ensure_ascii=False)  # who it was made through


def test_a_closed_window_gets_another_account(hub: Hub, window: tuple[Computer, str, uuid.UUID]) -> None:
    here, id, _ = window
    other = hub.account("Other", computer=here)
    moved = _mcp(hub, "write").use("switch_account", window_id=id, account_id=str(other))
    assert moved["window"]["account"] == "Other" and here.commands() == []
    gone = _mcp(hub, "write").refusal("switch_account", window_id=id, account_id=str(uuid.uuid4()))
    assert gone == "account_not_found"
    assert hub.call("GET", f"/instances/{id}")["account_id"] == str(other)


def test_windows_of_other_computers_are_left_alone(hub: Hub) -> None:
    hub.computer()
    laptop = hub.computer("Laptop", embedded=False)
    laptop.set(access="workspace")
    account = hub.account(computer=laptop)
    body = {
        "name": "Far", "provider": TOOL, "device_id": str(laptop.id), "working_dir": "/srv/x",
        "account_id": str(account), "start": False,
    }  # fmt: skip
    id = hub.call("POST", "/instances", status=201, json=body)["id"]
    laptop.commands()
    assert _mcp(hub, "write").refusal("start_window", window_id=id) == "mcp_only_here"
    assert laptop.commands() == []
    with hub.session() as session:
        assert session.get_one(Instance, uuid.UUID(id)).state != "launching"


# ------------------------------------------------------------------ the gateway's address


def test_the_door_beside_the_gateway(hub: Hub) -> None:
    app = Client(hub.app, None, _app_key(hub))
    assert app.call("initialize", {"protocolVersion": "2025-06-18"})["result"]["serverInfo"]["name"]
    assert _mcp(hub, root=True).tools() == LOOKING  # a member's own token works here as well
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    without = Client(hub.app, None, _app_key(hub, mcp=False)).post(ping)
    assert without.status_code == 403 and without.json()["error"]["code"] == "gateway_no_mcp"
    for key in ("", "tpg_wrong", "tpk_wrong", "sk-x"):
        refused = Client(hub.app, None, key).post(ping)
        assert refused.status_code == 401 and refused.headers["www-authenticate"] == "Bearer"
    assert app.http.get("/mcp").status_code == 405 and app.http.delete("/mcp").status_code == 405
    assert app.post(ping, origin="https://evil.example").status_code == 403
    broken = app.http.post("/mcp", content=b"{", headers={"authorization": f"Bearer {app.token}"})
    assert broken.status_code == 400


def test_behind_a_reverse_proxy_nobody_is_here(hub: Hub) -> None:
    """A proxy on this machine makes everybody look like this machine."""
    token = _token(hub.client, hub.workspace_id, "write")["token"]
    here = Client(hub.app, hub.workspace_id, token)
    listed = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    def tools(**headers: str) -> set[str]:
        given = {name.replace("_", "-"): value for name, value in headers.items()}
        return {t["name"] for t in here.post(listed, **given).json()["result"]["tools"]}

    assert tools() == LOOKING | CHANGING
    for headers in (
        {"x_forwarded_for": "203.0.113.5"},
        {"x_forwarded_for": "127.0.0.1"},  # passed on as a stranger has sent it
        {"x_real_ip": "127.0.0.1"},
        {"forwarded": "for=203.0.113.5"},
        {"x_forwarded_proto": "https"},
        {"via": "1.1 proxy"},
    ):
        assert tools(**headers) == LOOKING, headers


def test_the_door_obeys_the_gateways_settings(hub: Hub) -> None:
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    keys = [_app_key(hub), _token(hub.client, hub.workspace_id)["token"]]
    far = [Client(hub.app, None, key, "203.0.113.5") for key in keys]
    assert [c.post(ping).status_code for c in far] == [403, 403]
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "server"})
    assert [c.post(ping).status_code for c in far] == [200, 200]
    hub.call("PUT", "/gateway", json={"enabled": False, "scope": "server"})
    assert [c.post(ping).status_code for c in far] == [503, 503]


def test_guessing_tokens_is_slowed_down_too(hub: Hub) -> None:
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    guesser = Client(hub.app, None, "tpk_guess", "192.0.2.44")
    statuses = [guesser.post(ping).status_code for _ in range(22)]
    assert statuses[0] == 401 and statuses[-1] == 429


def test_an_application_ends_with_the_person_who_connected_it(hub: Hub) -> None:
    from thingprism.modules.gateway.models import GatewayApp

    app = Client(hub.app, None, _app_key(hub))
    with hub.session() as session:
        session.execute(update(GatewayApp).values(created_by=None))
    refused = app.post({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "mcp_app_owner_gone"


# ------------------------------------------------------------------ servers offered to others


@pytest.fixture
def servers(hub: Hub) -> Iterator[PublicServers]:
    found: PublicServers = hub.app.state.public_mcp
    yield found
    found.close()
    found._closed = False


def _publish(hub: Hub, name: str = "notes", mode: str = "", **more: Any) -> str:
    """A server that somebody has added and made public."""
    server = {
        "transport": "stdio", "command": sys.executable, "args": [FAKE, mode], "env": {"KEY": CANARY},
        **more,
    }  # fmt: skip
    from thingprism.integrations.toolkit.servers import Server

    known = Server.from_dict(server)
    with hub.session() as session:
        row = ToolkitItem(
            workspace_id=hub.ws, kind="mcp", name=name, source="team", spec=known.without_secrets(),
            digest=known.digest,
        )  # fmt: skip
        session.add(row)
        session.flush()
        row.complete_sealed = merging.seal(row.id, known.as_dict())
        id = str(row.id)
    return hub.call("PATCH", f"/toolkit/{id}", json={"public": True})["id"]


def _said(client: Client, name: str, **arguments: Any) -> str:
    result = client.call("tools/call", {"name": name, "arguments": arguments})["result"]
    assert not result.get("isError"), result
    return result["content"][0]["text"]


def test_public_servers_are_joined_into_one(hub: Hub, servers: PublicServers) -> None:
    hub.computer()
    _publish(hub)
    app = Client(hub.app, None, _app_key(hub))
    assert app.tools() == LOOKING | {"notes__read", "notes__write"}
    first = _said(app, "notes__read", page="a")
    assert first.startswith("read a pid=")
    assert _said(app, "notes__write", page="b").split("pid=")[1] == first.split("pid=")[1]  # one process
    # A token that only looks gets only what its server calls looking.
    assert _mcp(hub).tools() == LOOKING | {"notes__read"}
    assert _mcp(hub).refusal("notes__write", page="b") == "mcp_read_only"
    assert _mcp(hub, "write").tools() >= {"notes__read", "notes__write"}
    own_words = app.call("tools/call", {"name": "notes__read", "arguments": {"page": "none"}})["error"]
    assert own_words["message"] == "There is no such page"
    assert app.call("tools/call", {"name": "notes__no", "arguments": {}})["error"]["code"] == -32602
    assert app.call("tools/call", {"name": "other__read", "arguments": {}})["error"]["code"] == -32602


def test_several_questions_at_once(hub: Hub, servers: PublicServers) -> None:
    """Asking the other servers gives the database back in between; the next question needs it again."""
    hub.computer()
    _publish(hub)
    ask = [
        ("tools/list", {}),
        ("tools/call", {"name": "list_proxies"}),
        ("tools/call", {"name": "notes__read"}),
    ]
    batch = [{"jsonrpc": "2.0", "id": i, "method": m, "params": p} for i, (m, p) in enumerate(ask * 2)]
    for client in (Client(hub.app, None, _app_key(hub)), _mcp(hub, "write"), _mcp(hub, "write", root=True)):
        response = client.post(batch)
        assert response.status_code == 200, response.text
        assert all("result" in a and not a["result"].get("isError") for a in response.json()), response.text
    assert Client(hub.app, None, _app_key(hub)).post(batch * 10).json()["error"]["code"] == -32600


def test_what_is_switched_off_or_not_public_is_not_there(hub: Hub, servers: PublicServers) -> None:
    hub.computer()
    id = _publish(hub)
    app = Client(hub.app, None, _app_key(hub))
    with hub.session() as session:
        session.get_one(ToolkitItem, uuid.UUID(id)).tools = [{"name": "write", "enabled": False}]
    assert app.tools() == LOOKING | {"notes__read"}
    assert app.call("tools/call", {"name": "notes__write", "arguments": {}})["error"]["code"] == -32602
    hub.call("PATCH", f"/toolkit/{id}", json={"public": False})
    assert app.tools() == LOOKING


def test_a_server_that_fails_does_not_take_the_others_with_it(hub: Hub, servers: PublicServers) -> None:
    hub.computer()
    _publish(hub, "dead", "dies")
    _publish(hub)
    app = Client(hub.app, None, _app_key(hub))
    assert app.tools() == LOOKING | {"notes__read", "notes__write"}
    hub.app.state.log_keeper.flush()
    with hub.session() as session:
        rows = session.scalars(select(LogEventRow).where(LogEventRow.code == "toolkit.public_failed")).all()
        assert len(rows) == 1 and CANARY not in str([vars(row) for row in rows])
    # One that ends in the middle says so, and is started again when it has rested.
    before = _said(app, "notes__read", page="a")
    assert app.refusal("notes__read", page="crash") == "mcp_server_failed"
    assert app.tools() == LOOKING
    for held in servers._open.values():
        held.failed_at = None
    assert _said(app, "notes__read", page="a") != before


def test_nobody_waits_for_ever(hub: Hub, servers: PublicServers, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(public, "GREET_SECONDS", 0.5)
    hub.computer()
    _publish(hub, "slow", "silent")
    app = Client(hub.app, None, _app_key(hub))
    began = time.monotonic()
    assert app.tools() == LOOKING and app.tools() == LOOKING
    assert time.monotonic() - began < 5


def test_a_replaced_key_is_not_used_any_more(hub: Hub, servers: PublicServers) -> None:
    """Somebody changes only the secret, for example because it leaked: what was opened with the old one
    must not answer the next question."""
    hub.computer()
    id = uuid.UUID(_publish(hub))
    app = Client(hub.app, None, _app_key(hub))
    before = _said(app, "notes__read", page="key")
    (held,) = servers._open.values()
    old = held.link
    assert CANARY in before and isinstance(old, Link)
    with hub.session() as session:
        row = session.get_one(ToolkitItem, id)
        known = merging.unseal(row)
        assert known is not None
        digest = row.digest
        row.complete_sealed = merging.seal(id, known | {"env": {"KEY": "another-secret"}})
    after = _said(app, "notes__read", page="key")
    assert "another-secret" in after and CANARY not in after
    deadline = time.monotonic() + 10
    while old.is_open:
        assert time.monotonic() < deadline, "the old one still runs"
        time.sleep(0.05)
    assert len(servers._open) == 1
    assert not any(CANARY.encode() in key[1] or b"another-secret" in key[1] for key in servers._open)
    with hub.session() as session:
        assert session.get_one(ToolkitItem, id).digest == digest  # the fingerprint cannot tell, on purpose


def test_an_answer_without_end_is_cut_off(
    hub: Hub, servers: PublicServers, monkeypatch: pytest.MonkeyPatch
) -> None:
    from thingprism.integrations.toolkit import client as mcp_client

    # Before it starts: who reads its output waits with the limit of that moment.
    monkeypatch.setattr(mcp_client, "MAX_ANSWER", 100_000)
    hub.computer()
    _publish(hub)
    app = Client(hub.app, None, _app_key(hub))
    _said(app, "notes__read", page="a")
    began = time.monotonic()
    assert app.refusal("notes__read", page="flood") == "mcp_server_failed"
    assert time.monotonic() - began < 20  # because it is too long, not because its time is over
    for held in servers._open.values():
        held.failed_at = None
    assert _said(app, "notes__read", page="a")  # started again, and in order


def test_idle_servers_are_let_go(hub: Hub, servers: PublicServers) -> None:
    hub.computer()
    _publish(hub)
    app = Client(hub.app, None, _app_key(hub))
    _said(app, "notes__read", page="a")
    (held,) = servers._open.values()
    link = held.link
    assert isinstance(link, Link) and link.is_open
    servers.sweep(time.monotonic() + 60)
    assert link.is_open
    servers.sweep(time.monotonic() + 3600)
    assert not link.is_open and not servers._open
    assert _said(app, "notes__read", page="a")


def test_names_stay_short_and_different(hub: Hub, servers: PublicServers) -> None:
    hub.computer()
    for name in ("my.notes", "my_notes", "n" * 63):
        _publish(hub, name)
    names = Client(hub.app, None, _app_key(hub)).tools() - LOOKING
    assert len(names) == 6 and all(len(n) <= 64 for n in names)
    assert all(n.replace("_", "").replace("-", "").isalnum() for n in names)


def test_programs_run_only_on_this_computer(hub: Hub, servers: PublicServers) -> None:
    """Without a computer of its own the server starts nothing: anybody's admin could run programs."""
    with pytest.raises(AssertionError, match="toolkit_public_docker"):
        _publish(hub)
    here = hub.computer()
    here.set(allow_run=False)
    with pytest.raises(AssertionError, match="device_not_allowed"):
        _publish(hub, "second")
    here.set(allow_run=True)
    _publish(hub, "third")
    app = Client(hub.app, None, _app_key(hub))
    assert "third__read" in app.tools()
    here.set(kind="runner")  # it is not this server's own any more
    assert app.tools() == LOOKING


def test_a_server_at_an_address_needs_no_computer(
    hub: Hub, servers: PublicServers, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        message = json.loads(request.content or b"{}")
        results: dict[str, Any] = {
            "initialize": {"capabilities": {"tools": {}}},
            "tools/list": {"tools": [{"name": "ask", "inputSchema": {"type": "object"}}]},
            "tools/call": {"content": [{"type": "text", "text": "far"}]},
        }
        if "id" not in message:
            return httpx2.Response(202)
        return httpx2.Response(200, json={"id": message["id"], "result": results[message["method"]]})

    transport = httpx2.MockTransport(handle)
    monkeypatch.setattr(AddressRule, "client", lambda _, **kw: httpx2.Client(transport=transport, **kw))
    remote = {"transport": "http", "url": "https://mcp.example/x", "headers": {"Authorization": CANARY}}
    _publish(hub, "far", command="", args=[], env={}, **remote)
    app = Client(hub.app, None, _app_key(hub))
    assert _said(app, "far__ask") == "far"
    assert asked[0].headers["authorization"] == CANARY and app.token not in str(asked[0].headers)
