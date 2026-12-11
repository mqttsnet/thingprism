"""One registry and one execution path for AI tasks and MCP clients (docs/ai-core.md §5): every tool is
well formed, MCP offers exactly what AI tasks get, publishing over MCP waits for a member in ThingPrism,
and the audit log says what came through the AI assistant or MCP."""

import re
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.agent.approvals import MCP_TOOLS
from thingprism.modules.agent.schemas import Risk
from thingprism.modules.agent.tools import TOOLS

from .conftest import add_member, login_as
from .fakes import FakeModel, Reply
from .test_agent import _base, _provider, _start, _step, _wait, model  # noqa: F401 (fixture)
from .test_mcp import Client, _token
from .test_publishing import Desk, desk  # noqa: F401 (fixture)

NAME = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
CHINESE = re.compile(r"[一-鿿]")
SECRETS = {"api_key", "password", "cookie", "cookies", "token", "secret", "totp"}


def _fields(schema: Any) -> set[str]:
    """Every property name anywhere in a JSON schema."""
    found: set[str] = set()
    if isinstance(schema, dict):
        found |= set(schema.get("properties", {}))
        for value in schema.values():
            found |= _fields(value)
    elif isinstance(schema, list):
        for value in schema:
            found |= _fields(value)
    return found


def test_every_tool_is_named_explained_and_asks_for_no_secret() -> None:
    tools = [*TOOLS.values(), *MCP_TOOLS.values()]
    assert len({t.name for t in tools}) == len(tools)
    for tool in tools:
        assert NAME.match(tool.name), tool.name
        assert CHINESE.search(tool.title) and CHINESE.search(tool.description), tool.name
        assert tool.risk in Risk, tool.name
        assert not _fields(tool.schema()) & SECRETS, tool.name
        if tool.risk == Risk.PUBLISH:
            assert tool.summarize is not None, f"{tool.name}: the approval card needs a summary"
    assert all(t.risk == Risk.READ for t in MCP_TOOLS.values())


@pytest.mark.parametrize(("role", "access"), [("owner", "publish"), ("editor", "write")])
def test_mcp_offers_what_ai_tasks_get(
    app: FastAPI,
    client: TestClient,
    workspace_id: str,
    model: FakeModel,  # noqa: F811
    role: str,
    access: str,
) -> None:
    _provider(client, workspace_id)
    if role != "owner":
        add_member(app, workspace_id, f"{role}@example.com", role)
        login_as(client, f"{role}@example.com")
    task = _start(client, workspace_id)
    _wait(client, workspace_id, task["id"], "done", "failed")
    in_app = {t["function"]["name"]: t["function"]["parameters"] for t in model.requests[0]["tools"]}

    mcp = Client(app, workspace_id, _token(client, workspace_id, access)["token"])
    listed = {t["name"]: t["inputSchema"] for t in mcp.call("tools/list")["result"]["tools"]}
    assert listed.pop("get_approval")
    assert listed == in_app


def _decide(client: TestClient, ws: str, task_id: str, step_id: str, **body: Any) -> Any:
    return client.post(f"{_base(ws)}/tasks/{task_id}/steps/{step_id}/decision", json=body)


def test_publishing_over_mcp_waits_for_a_member_in_thingprism(desk: Desk) -> None:  # noqa: F811
    client, ws = desk.client, desk.workspace_id
    account = desk.account("主号")
    mcp = Client(desk.app, ws, _token(client, ws, "publish")["token"])
    publish = {"variant_id": desk.variant.document_id, "account_ids": [account["id"]]}

    def call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = mcp.call("tools/call", {"name": name, "arguments": arguments})["result"]
        assert result["isError"] is False, result
        return result["structuredContent"]

    # Looking around leaves no record; the publishing call does, and waits.
    call("list_works", {})
    assert client.get(f"{_base(ws)}/tasks").json()["total"] == 0
    waiting = call("publish", publish)
    assert waiting["status"] == "waiting_approval" and "主号" in waiting["summary"]
    assert waiting["url"].startswith("http") and waiting["url"].endswith(waiting["link"])
    assert client.get(f"{desk.base}/publish/jobs").json()["total"] == 0

    record = client.get(f"{_base(ws)}/tasks").json()["items"][0]
    assert record["source"] == "mcp" and record["title"] == "MCP · Claude Desktop"
    assert record["status"] == "waiting" and record["waiting"] == 1
    assert client.get(f"{_base(ws)}/waiting").json() == 1
    assert waiting["link"] == f"/w/{ws}/agent/{record['id']}"
    step_id = waiting["step_id"]
    assert call("get_approval", {"step_id": step_id})["status"] == "waiting"
    follow_up = client.post(f"{_base(ws)}/tasks/{record['id']}/messages", json={"text": "再发一次"})
    assert follow_up.status_code == 409

    # A member approves in ThingPrism: it runs now, once, as them.
    decided = _decide(client, ws, record["id"], step_id, approve=True)
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "done" and decided.json()["waiting"] == 0
    assert _decide(client, ws, record["id"], step_id, approve=True).status_code == 409
    jobs = client.get(f"{desk.base}/publish/jobs").json()
    assert jobs["total"] == 1
    outcome = call("get_approval", {"step_id": step_id})
    assert outcome["status"] == "done" and outcome["decided_by"]
    assert outcome["result"]["jobs"][0]["account"] == "主号"

    # Declined: nothing is published and the client is told why.
    again = call("publish", publish)
    assert again["status"] == "waiting_approval"
    _decide(client, ws, record["id"], again["step_id"], approve=False, note="今天先不发")
    declined = call("get_approval", {"step_id": again["step_id"]})
    assert declined["status"] == "rejected" and declined["note"] == "今天先不发"
    assert client.get(f"{desk.base}/publish/jobs").json()["total"] == 1
    detail = client.get(f"{_base(ws)}/tasks/{record['id']}").json()
    assert detail["status"] == "done"
    assert [(s["tool"], s["status"]) for s in detail["steps"]] == [
        ("publish", "done"),
        ("publish", "rejected"),
    ]

    # The audit log says the post was queued through MCP, by the member who approved it.
    through_mcp = client.get(f"{desk.base}/audit", params={"source": "mcp"}).json()["items"]
    queued = next(e for e in through_mcp if e["action"] == "publish.enqueued")
    assert queued["via_label"] == "MCP · Claude Desktop" and queued["via"].startswith("mcp:")
    on_pages = client.get(f"{desk.base}/audit", params={"source": "member"}).json()["items"]
    assert on_pages and all(e["via"] is None for e in on_pages)
    assert "publish.enqueued" not in {e["action"] for e in on_pages}

    # Another member's client cannot read this one's approvals.
    add_member(desk.app, ws, "operator@example.com", "operator")
    login_as(client, "operator@example.com")
    other = Client(desk.app, ws, _token(client, ws, "read")["token"])
    refused = other.call("tools/call", {"name": "get_approval", "arguments": {"step_id": step_id}})["result"]
    assert refused["isError"] is True


def test_changes_through_mcp_are_kept_and_reads_are_not(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    mcp = Client(app, workspace_id, _token(client, workspace_id, "write")["token"])
    created = mcp.call("tools/call", {"name": "create_work", "arguments": {"title": "春季上新"}})["result"]
    assert created["isError"] is False, created
    failed = mcp.call("tools/call", {"name": "create_work", "arguments": {}})["result"]
    assert failed["isError"] is True and "参数有误" in failed["content"][0]["text"]
    mcp.call("tools/call", {"name": "list_works", "arguments": {}})

    records = client.get(f"{_base(workspace_id)}/tasks").json()["items"]
    assert len(records) == 1 and records[0]["source"] == "mcp" and records[0]["status"] == "done"
    detail = client.get(f"{_base(workspace_id)}/tasks/{records[0]['id']}").json()
    assert [(s["tool"], s["status"]) for s in detail["steps"]] == [
        ("create_work", "done"),
        ("create_work", "failed"),
    ]


def test_ai_task_changes_are_marked_in_the_audit_log(desk: Desk, model: FakeModel) -> None:  # noqa: F811
    client, ws = desk.client, desk.workspace_id
    _provider(client, ws)
    account = desk.account("主号")
    model.queue(
        Reply(calls=[("publish", {"variant_id": desk.variant.document_id, "account_ids": [account["id"]]})]),
        Reply(text="已发布到主号。"),
    )
    task = _start(client, ws, "把陶杯发到主号")
    waiting = _wait(client, ws, task["id"], "waiting", "done", "failed")
    assert waiting["source"] == "app"
    _decide(client, ws, task["id"], _step(waiting, "publish")["id"], approve=True)
    assert _wait(client, ws, task["id"], "done", "failed")["status"] == "done"

    events = client.get(f"{desk.base}/audit", params={"source": "agent"}).json()["items"]
    queued = next(e for e in events if e["action"] == "publish.enqueued")
    assert queued["via"] == f"agent:{task['id']}" and queued["via_label"] == "AI 助手 · 把陶杯发到主号"
    assert not client.get(f"{desk.base}/audit", params={"source": "mcp"}).json()["items"]
