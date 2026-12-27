"""What is somebody's own stays theirs (AGENTS.md: a sign-in belongs to whoever made it). An administrator
of the workspace looks at everything the server can show, page by page and tool by tool, and finds nothing
of it. The pages are taken from the server itself, so one that is added is looked at too."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Conversation
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport

from .conftest import add_member, login_as
from .hub import TOOL, Hub
from .test_mcp import _mcp

WORKSPACE = "/api/workspaces/{workspace_id}"
ENDLESS = {"/live", "/logs/stream"}
"""Streams. They say which list has changed and repeat log lines, which ``/logs`` is looked at for."""


def test_an_administrator_finds_nothing_of_somebodys_own_account(hub: Hub) -> None:
    secret = "陈伟的私人账号"
    with hub.session() as session:
        owner = session.scalars(select(User.id)).one()
    computer = hub.computer()
    mine = hub.account(secret, owner_id=owner, email="chen.private@example.com", computer=computer)
    hub.quota(mine, 3, 3)
    body: dict[str, Any] = {"name": f"{secret}的号池", "provider": TOOL, "account_ids": [str(mine)]}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    hub.call("PATCH", f"/accounts/{mine}", json={"note": f"{secret}的备注"})
    window = {"name": f"{secret}的窗口", "provider": TOOL, "account_id": str(mine), "start": False}
    opened = hub.call("POST", "/instances", status=201, json={**window, "working_dir": f"~/{secret}"})["id"]
    count = TokenCount.of(input=77, output=0)
    report = UsageReport(source="tool", provider=TOOL, external_id="a", at=utcnow(), tokens=count)
    with hub.session() as session:
        found = report.model_copy(update={"project": f"~/{secret}", "account_id": mine})
        usage.record(session, hub.ws, [found])
        talk = Conversation(
            workspace_id=hub.ws,
            device_id=computer.id,
            instance_id=uuid.UUID(opened),
            account_id=mine,
            provider=TOOL,
            external_id="talk-of-somebody",
            title=f"{secret}的会话",
            project=f"~/{secret}",
            updated_at=utcnow(),
        )
        session.add(talk)
        session.flush()
        talk_id = str(talk.id)

    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    admin = TestClient(hub.app)
    login_as(admin, "admin@example.com")
    theirs = {
        "account_id": str(mine),
        "pool_id": pool,
        "instance_id": opened,
        "device_id": str(computer.id),
        "provider": TOOL,
        "path": "/work",
        "user_id": str(owner),
    }
    words = (secret, "chen.private", str(mine), pool, talk_id, "talk-of-somebody")

    seen, silent, told = 0, [], []
    for route in _pages(hub):
        path = route.format(workspace_id=hub.workspace_id, **theirs, **_nobody(route, theirs))
        answer = admin.get(
            path, params={k: v for k, v in theirs.items() if k in ("device_id", "provider", "path")}
        )
        told += [f"{route.removeprefix(WORKSPACE)}: {what}" for what in words if what in _told(answer.text)]
        seen += answer.status_code == 200
        if answer.status_code not in (200, 403, 404, 502):  # not for them; a computer that does not answer
            silent.append(f"{route}: {answer.status_code}")
    login_as(hub.client, "admin@example.com")
    asked = _mcp(hub)
    for tool in asked.call("tools/list")["result"]["tools"]:
        given = {name: theirs[name] for name in tool["inputSchema"].get("required", []) if name in theirs}
        answer = asked.call("tools/call", {"name": tool["name"], "arguments": given})
        told += [f"MCP {tool['name']}: {what}" for what in words if what in _told(json.dumps(answer))]
    assert told == []
    assert seen > 40 and silent == [], "a page that does not answer was not looked at"


def _pages(hub: Hub) -> Iterator[str]:
    for route in iter_route_contexts(hub.app.routes):
        path = route.path or ""
        if not isinstance(route.original_route, APIRoute) or not path.startswith(WORKSPACE):
            continue
        if "GET" in (route.methods or ()) and path.removeprefix(WORKSPACE) not in ENDLESS:
            yield path


def _nobody(route: str, known: dict[str, str]) -> dict[str, str]:
    """An ID nothing has, for the pages of other things."""
    names = {part[1:-1] for part in route.split("/") if part.startswith("{")}
    return {name: str(uuid.uuid4()) for name in names - known.keys() - {"workspace_id"}}


def _told(text: str) -> str:
    """As it is read: JSON may write 陈 as an escape."""
    try:
        return json.dumps(json.loads(text), ensure_ascii=False)
    except ValueError:
        return text
