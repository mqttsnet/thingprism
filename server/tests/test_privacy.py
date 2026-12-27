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
from thingprism.modules.accounts import service as accounts
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Conversation
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport

from .conftest import OWNER, add_member, login_as
from .hub import TOOL, Hub
from .test_live import _stream, short
from .test_mcp import _mcp

__all__ = ["short"]
WORKSPACE = "/api/workspaces/{workspace_id}"
ENDLESS = {"/live", "/logs/stream"}
"""Streams. They say which list has changed and repeat log lines, which ``/logs`` is looked at for."""


SECRET = "陈伟的私人账号"


class Things:
    """Somebody's own account and what there is because of it."""

    def __init__(self, hub: Hub) -> None:
        with hub.session() as session:
            self.owner = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
        self.computer = hub.computer()
        self.account = hub.account(
            SECRET, owner_id=self.owner, email="chen.private@example.com", computer=self.computer
        )
        hub.quota(self.account, 3, 3)
        ids = [str(self.account)]
        body: dict[str, Any] = {"name": f"{SECRET}的号池", "provider": TOOL, "account_ids": ids}
        self.pool = hub.call("POST", "/pools", status=201, json=body)["id"]
        hub.call("PATCH", f"/accounts/{self.account}", json={"note": f"{SECRET}的备注"})
        window = {"name": f"{SECRET}的窗口", "provider": TOOL, "account_id": ids[0], "start": False}
        window["working_dir"] = f"~/{SECRET}"
        self.window = hub.call("POST", "/instances", status=201, json=window)["id"]
        report = UsageReport(
            source="tool",
            provider=TOOL,
            external_id="a",
            at=utcnow(),
            tokens=TokenCount.of(input=77, output=0),
            project=f"~/{SECRET}",
            account_id=self.account,
        )
        with hub.session() as session:
            usage.record(session, hub.ws, [report])
            talk = Conversation(
                workspace_id=hub.ws,
                device_id=self.computer.id,
                instance_id=uuid.UUID(self.window),
                account_id=self.account,
                provider=TOOL,
                external_id="talk-of-somebody",
                title=f"{SECRET}的会话",
                project=f"~/{SECRET}",
                updated_at=utcnow(),
            )
            session.add(talk)
            session.flush()
            self.talk = str(talk.id)

    @property
    def words(self) -> tuple[str, ...]:
        return (SECRET, "chen.private", str(self.account), self.pool, self.talk, "talk-of-somebody")


def test_an_administrator_finds_nothing_of_somebodys_own_account(hub: Hub) -> None:
    things = Things(hub)
    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    admin = TestClient(hub.app)
    login_as(admin, "admin@example.com")
    theirs = {
        "account_id": str(things.account),
        "pool_id": things.pool,
        "instance_id": things.window,
        "device_id": str(things.computer.id),
        "provider": TOOL,
        "path": "/work",
        "user_id": str(things.owner),
    }

    seen, silent, told = 0, [], []
    for route in _pages(hub):
        path = route.format(workspace_id=hub.workspace_id, **theirs, **_nobody(route, theirs))
        answer = admin.get(
            path, params={k: v for k, v in theirs.items() if k in ("device_id", "provider", "path")}
        )
        told += [
            f"{route.removeprefix(WORKSPACE)}: {what}" for what in things.words if what in _told(answer.text)
        ]
        seen += answer.status_code == 200
        if answer.status_code not in (200, 403, 404, 502):  # not for them; a computer that does not answer
            silent.append(f"{route}: {answer.status_code}")
    login_as(hub.client, "admin@example.com")
    asked = _mcp(hub)
    for tool in asked.call("tools/list")["result"]["tools"]:
        given = {name: theirs[name] for name in tool["inputSchema"].get("required", []) if name in theirs}
        answer = asked.call("tools/call", {"name": tool["name"], "arguments": given})
        told += [f"MCP {tool['name']}: {what}" for what in things.words if what in _told(json.dumps(answer))]
    assert told == []
    assert seen > 40 and silent == [], "a page that does not answer was not looked at"


def test_an_open_page_hears_nothing_of_it_either(hub: Hub, short: None) -> None:
    """Not a name, not an ID, and not that something happened just now."""
    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    admin = TestClient(hub.app)
    login_as(admin, "admin@example.com")
    _, begin = _stream(admin, hub.workspace_id)
    things = Things(hub)
    hub.with_session(lambda s: accounts.failed(s, things.account, "big", "rate_limited", utcnow()))
    hub.quota(things.account, 80, 80)
    hub.call("PATCH", f"/pools/{things.pool}", json={"name": "x"})
    hub.call("DELETE", f"/pools/{things.pool}", status=204)
    hub.call("DELETE", f"/accounts/{things.account}", status=204)
    heard, _ = _stream(admin, hub.workspace_id, begin)

    told = [
        f"{e['kind']} {e.get('what', '')}: {word}" for e in heard for word in things.words if word in str(e)
    ]
    assert told == []
    assert {"accounts", "pools"} & {e.get("what") for e in heard} == set(), "nor when"
    mine, _ = _stream(hub.client, hub.workspace_id, begin)
    assert {"accounts", "pools"} <= {e.get("what") for e in mine}, "its person does"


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
