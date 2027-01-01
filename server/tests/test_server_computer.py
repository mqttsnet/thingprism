"""The server's own computer runs programs only for whoever runs the server (modules/devices/service.py).

What is started there has everything the server has: its key, its database, the sign-ins of everybody. And
every workspace has a row for that same computer, so neither a role in a workspace nor a setting of one may
open it. The rule is tested as a rule: every kind of command, every route of the server that can lead to a
computer, and the ways without a person."""

import json
import re
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.errors import Forbidden
from thingprism.core.schemas import TokenCount
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Instance
from thingprism.modules.instances.schemas import InstanceCreate
from thingprism.modules.toolkit import asking
from thingprism.modules.toolkit import service as toolkit
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport
from thingprism.modules.workspace.models import Membership
from thingprism.runner.protocol import Command, Kind

from .conftest import OWNER, add_member, login_as, login_owner
from .hub import TOOL, Computer, Hub

WORKSPACE = "/api/workspaces/{workspace_id}"
ENDLESS = {"/live", "/logs/stream", "/instances/{instance_id}/screen"}


class Everybody:
    """A workspace whose owner runs the server, with an owner, an admin and a member who do not."""

    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.computer = hub.computer()
        self.computer.set(tools=[{"provider": TOOL, "mode": "cli", "path": "/opt/tool", "version": "1"}])
        self.clients: dict[str, TestClient] = {}
        self.ids: dict[str, uuid.UUID] = {}
        for role in ("owner", "admin", "member"):
            email = f"{role}2@example.com"
            add_member(hub.app, hub.workspace_id, email, role)
            self.clients[role] = TestClient(hub.app)
            login_as(self.clients[role], email)
            with hub.session() as session:
                self.ids[role] = session.scalars(select(User.id).where(User.email == email)).one()

    def commands(self) -> list[Command]:
        """What the server's computer was asked to do since the last look."""
        with self.hub.session() as session:
            query = select(DeviceCommand).where(DeviceCommand.device_id == self.computer.id)
            rows = session.scalars(query.order_by(DeviceCommand.id)).all()
            found = [command for row in rows if (command := devices._open(row)) is not None]
            for row in rows:
                session.delete(row)
        return found


@pytest.fixture
def everybody(hub: Hub) -> Everybody:
    return Everybody(hub)


# ---------------------------------------------------------------- the one place


@pytest.mark.parametrize("kind", sorted(devices.RUNS))
def test_what_runs_something_wants_a_person_who_runs_the_server(everybody: Everybody, kind: str) -> None:
    hub, here = everybody.hub, everybody.computer.id
    with hub.session() as session:
        runs_it = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
        for who in (None, uuid.uuid4(), *everybody.ids.values()):
            with pytest.raises(Forbidden) as refused:
                devices.send(session, here, kind, {}, None, by=who)
            assert refused.value.code == "device_is_servers_own"
        devices.send(session, here, kind, {}, None, by=runs_it)
    # The keeper asks the same computer for its usage every few seconds.
    assert [c.kind for c in everybody.commands() if c.kind not in devices.LOOKS] == [kind]


def test_what_only_looks_or_ends_goes_on_without_anybody(everybody: Everybody) -> None:
    with everybody.hub.session() as session:
        for kind in sorted(devices.LOOKS):
            devices.send(session, everybody.computer.id, kind, {}, None)
        devices.send(session, everybody.computer.id, Kind.PAGE_ACT, {"action": "close"}, None)
    assert {c.kind for c in everybody.commands()} == devices.LOOKS | {Kind.PAGE_ACT}


def test_a_look_that_starts_something_is_no_look(everybody: Everybody) -> None:
    """``toolkit_scan`` can be told to try an MCP server, which is a command of somebody's choice."""
    with everybody.hub.session() as session:
        for check in ({"text": "npx evil"}, {"server": {}}, {"name": "x"}, None):
            with pytest.raises(Forbidden):
                devices.send(session, everybody.computer.id, Kind.TOOLKIT_SCAN, {"check": check}, None)
        with pytest.raises(Forbidden):
            devices.send(session, everybody.computer.id, Kind.PAGE_ACT, {"action": "show"}, None)


def test_somebody_who_no_longer_runs_the_server(everybody: Everybody) -> None:
    """As the database says at that moment, not as it was when they signed in or made a rule."""
    hub = everybody.hub
    with hub.session() as session:
        user = session.scalars(select(User).where(User.email == OWNER["email"])).one()
        user.platform_role = "admin"
        session.flush()
        with pytest.raises(Forbidden):
            devices.send(session, everybody.computer.id, Kind.LAUNCH, {}, None, by=user.id)
        user.platform_role, user.status = "superadmin", "disabled"
        session.flush()
        with pytest.raises(Forbidden):
            devices.send(session, everybody.computer.id, Kind.LAUNCH, {}, None, by=user.id)


# ---------------------------------------------------------------- every route


def test_no_route_leads_there(everybody: Everybody, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every route a workspace has, asked by three people who may do everything their role allows, and by
    whoever runs the server, to see that the way there is really walked. The bodies name the server's
    computer where they can and hold a command wherever text goes. A route that is added is asked as well."""
    for ask in (devices.ask, asking.ask):  # nobody answers here
        monkeypatch.setitem(ask.__kwdefaults__, "seconds", 0.01)  # type: ignore[attr-defined]
    monkeypatch.setattr(toolkit, "ANSWERS_AT_ONCE", 0.01)
    for role, client in everybody.clients.items():
        assert _walk(everybody, client, everybody.ids[role]) == {}, role
    with everybody.hub.session() as session:
        runs_it = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
    client = TestClient(everybody.hub.app, raise_server_exceptions=False)  # a route's own faults are not ours
    login_owner(client)
    reached = _walk(everybody, client, runs_it)
    assert reached.keys() >= {"launch", "sign_in", "candidates", "custom_check", "toolkit_scan"}, reached


def _things(hub: Hub, computer: Computer, who: uuid.UUID) -> dict[str, str]:
    """An account of theirs that is signed in on the server's computer, and a window with it."""
    computer.set(last_seen_at=utcnow())
    account = hub.account("tool", owner_id=who, computer=computer)
    with hub.session() as session:
        row = Instance(
            workspace_id=hub.ws,
            name="window",
            provider=TOOL,
            device_id=computer.id,
            open_mode="cli",
            working_dir="/work",
            account_id=account,
            created_by=who,
            state="stopped",
        )
        session.add(row)
        session.flush()
        window = str(row.id)
    return {
        "device_id": str(computer.id),
        "account_id": str(account),
        "instance_id": window,
        "provider": TOOL,
        "user_id": str(who),
    }


def _walk(everybody: Everybody, client: TestClient, who: uuid.UUID) -> dict[str, str]:
    """Kind of command -> the route by which it reached the server's computer."""
    hub = everybody.hub
    everybody.commands()
    reached: dict[str, str] = {}
    for method, path, route in _routes(hub):
        for whole in (True, False) if route.dependant.body_params else (True,):
            known = _things(hub, everybody.computer, who)  # anew: the route before may have changed them

            def part(found: re.Match[str], known: dict[str, str] = known) -> str:
                return known.get(found[1]) or str(uuid.uuid4())

            url = f"/api/workspaces/{hub.workspace_id}" + re.sub(r"\{(\w+)(:path)?\}", part, path)
            params = {n: known.get(n, "/work") for n in ("device_id", "provider", "path")}
            client.request(method, url, params=params, json=_body(route, known, whole))
            for command in everybody.commands():
                if not devices._only_looks(command.kind, command.payload):
                    reached.setdefault(command.kind, f"{method} {path}")
    return reached


def _routes(hub: Hub) -> Iterator[tuple[str, str, Any]]:
    for route in iter_route_contexts(hub.app.routes):
        path = route.path or ""
        if not isinstance(route.original_route, APIRoute) or not path.startswith(WORKSPACE):
            continue
        short = path.removeprefix(WORKSPACE)
        for method in sorted(route.methods or ()):
            if short not in ENDLESS and short not in ("/leave", "/members/{user_id}"):
                yield method, short, route


def _body(route: Any, known: dict[str, str], whole: bool) -> Any:
    fields = route.dependant.body_params
    model = fields[0].field_info.annotation if fields else None
    if not (isinstance(model, type) and issubclass(model, BaseModel)):
        return None
    schema = model.model_json_schema()
    filled = _filled(schema, schema.get("$defs", {}), known, whole)
    if model is InstanceCreate:  # one account or one pool, one folder or a temporary one: no schema says so
        filled |= {"account_id": known["account_id"], "device_id": known["device_id"], "working_dir": "/work"}
        filled = {
            k: v for k, v in filled.items() if k not in ("pool_id", "temporary", "copy_from", "proxy_id")
        }
    return filled


def _filled(schema: Any, defs: Any, known: dict[str, str], whole: bool, name: str = "") -> Any:
    """Something the schema takes. ``whole``: with everything that may be left out as well."""
    if "$ref" in schema:
        return _filled(defs[schema["$ref"].rsplit("/", 1)[-1]], defs, known, whole, name)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema or "oneOf" in schema:
        some = [s for s in schema.get("anyOf") or schema["oneOf"] if s.get("type") != "null"]
        return _filled(some[0], defs, known, whole, name) if some else None
    kind = schema.get("type")
    if kind == "object":
        needed = schema.get("required", [])
        names = schema.get("properties", {})
        if whole and {"account_id", "pool_id"} <= names.keys():
            names = {n: s for n, s in names.items() if n != "pool_id"}  # one of the two
        return {n: _filled(s, defs, known, whole, n) for n, s in names.items() if whole or n in needed}
    if kind == "array":
        return [_filled(schema.get("items", {"type": "string"}), defs, known, whole, name.removesuffix("s"))]
    if kind == "string":
        if schema.get("format") == "uuid":
            return known.get(name) or known["account_id"]
        if schema.get("format") in ("date", "date-time"):
            return "2030-01-01" + ("T00:00:00Z" if schema["format"] == "date-time" else "")
        if name in ("provider", "tool"):
            return TOOL
        return "touch ran-on-the-server"[: schema.get("maxLength", 100)]
    if kind == "integer" or kind == "number":
        return schema.get("minimum", 1)
    if kind == "boolean":
        return True
    return {}


# ---------------------------------------------------------------- what the page says, and other computers


def test_the_switch_does_not_open_it(everybody: Everybody) -> None:
    hub, page = everybody.hub, f"/devices/{everybody.computer.id}"
    for change in ({"access": "workspace"}, {"allow": {"view": True, "run": True, "manage": True}}):
        assert hub.refused("PATCH", page, json=change)["code"] == "device_is_servers_own"
    hub.call("PATCH", page, json={"name": "The server"})
    with hub.session() as session:  # an installation where it was on
        row = session.get_one(Device, everybody.computer.id)
        row.access, row.allow_run, row.allow_manage = "workspace", True, True
    for role, client in everybody.clients.items():
        [shown] = hub.call("GET", "/devices", client=client)
        assert shown["allow"] == {"view": True, "run": False, "manage": False}, role
    assert hub.call("GET", "/devices")[0]["allow"]["run"] is True, "whoever runs it"


def test_everybody_else_works_on_a_computer_of_their_own(everybody: Everybody) -> None:
    hub, colleague = everybody.hub, everybody.clients["admin"]
    body = {"provider": TOOL, "method": "browser"}
    assert hub.refused("POST", "/sign-ins", json=body, client=colleague)["code"] == "device_required"
    laptop = hub.computer("laptop", owner_id=everybody.ids["admin"], embedded=False)
    begun = hub.call("POST", "/sign-ins", status=201, json=body, client=colleague)
    with hub.session() as session:
        assert session.get_one(Account, uuid.UUID(begun["account_id"])).device_id == laptop.id
    assert everybody.commands() == [] and [c.kind for c in laptop.commands()] == ["sign_in"]


def test_only_its_person_chooses_what_a_computer_runs(everybody: Everybody) -> None:
    """However far they opened it: a program in the place of a tool would run as them, in their windows."""
    hub = everybody.hub
    member = everybody.ids["member"]
    laptop = hub.computer("laptop", owner_id=member, embedded=False)
    laptop.set(access="workspace")
    path = f"/devices/{laptop.id}"
    tried: list[tuple[str, str, Any]] = [
        ("PUT", f"{path}/tools/{TOOL}", {"mode": "cli", "path": "/opt/mine"}),
        ("GET", f"{path}/tools/{TOOL}/candidates", None),
        ("POST", f"{path}/custom-tools", {"name": "x", "command": "/opt/mine"}),
    ]
    for client in (hub.client, everybody.clients["owner"], everybody.clients["admin"]):
        for method, url, body in tried:
            assert hub.refused(method, url, json=body, client=client)["code"] == "device_owner_only"
    assert laptop.commands() == []


@pytest.fixture
def laptop(everybody: Everybody) -> Computer:
    """The member's own, opened to the team as far as it goes, with a sign-in that was there before."""
    made = everybody.hub.computer("laptop", owner_id=everybody.ids["member"], embedded=False)
    there = {"provider": TOOL, "email": "private@example.com", "plan": "Max", "identity_hint": "x"}
    made.set(access="workspace", sign_ins=[there])
    return made


def test_a_sign_in_that_was_there_belongs_to_the_person_of_the_computer(
    everybody: Everybody, laptop: Computer
) -> None:
    """It is their private subscription. Nobody makes an account of it for the workspace, and nobody is told
    whose it is."""
    hub = everybody.hub
    body = {"provider": TOOL, "method": "existing", "device_id": str(laptop.id)}
    for client in (hub.client, everybody.clients["owner"], everybody.clients["admin"]):
        assert hub.refused("POST", "/sign-ins", json=body, client=client)["code"] == "device_owner_only"
        assert hub.call("GET", "/sign-ins/existing", client=client) == []
    assert laptop.commands() == []
    mine = hub.call("GET", "/sign-ins/existing", client=everybody.clients["member"])
    assert [s["email"] for s in mine] == ["private@example.com"]


def test_opened_for_using_is_not_opened_for_accounts(everybody: Everybody) -> None:
    hub, member = everybody.hub, everybody.clients["member"]
    made = hub.computer("laptop", owner_id=everybody.ids["member"], embedded=False)
    page = f"/devices/{made.id}"
    shown = hub.call("PATCH", page, json={"access": "workspace"}, client=member)
    assert shown["allow"] == {"view": True, "run": True, "manage": False}
    body = {"provider": TOOL, "method": "browser", "device_id": str(made.id)}
    admin = everybody.clients["admin"]
    assert hub.refused("POST", "/sign-ins", json=body, client=admin)["code"] == "device_not_allowed"

    yes = {"allow": {"view": True, "run": True, "manage": True}}
    assert hub.call("PATCH", page, json=yes, client=member)["allow"]["manage"] is True
    assert hub.call("PATCH", page, json={"access": "workspace"}, client=member)["allow"]["manage"] is True
    assert hub.call("POST", "/sign-ins", status=201, json=body, client=admin)["state"] == "starting"


def test_folders_of_ones_own_work_are_named_to_nobody_else(everybody: Everybody, laptop: Computer) -> None:
    """The tools' own history also holds what somebody did without ThingPrism; it names no person."""
    hub = everybody.hub
    report = UsageReport(
        source="tool",
        provider=TOOL,
        external_id="a",
        at=utcnow(),
        tokens=TokenCount.of(input=7),
        project="~/divorce-papers",
        device_id=laptop.id,
    )
    hub.with_session(lambda s: usage.record(s, hub.ws, [report]))
    server = report.model_copy(
        update={"external_id": "b", "project": "~/of-the-server", "device_id": everybody.computer.id}
    )
    hub.with_session(lambda s: usage.record(s, hub.ws, [server]))

    def told(client: TestClient) -> str:
        export = hub.call("GET", "/usage/export", client=client).text
        return json.dumps(hub.call("GET", "/usage?days=1", client=client)) + export

    for role in ("owner", "admin"):
        assert "divorce" not in told(everybody.clients[role]) and "of-the-server" not in told(
            everybody.clients[role]
        )
    assert "divorce" in told(everybody.clients["member"]) and "of-the-server" not in told(
        everybody.clients["member"]
    )
    assert "of-the-server" in told(hub.client), "whoever runs the server"
    total = hub.call("GET", "/usage?days=1", client=everybody.clients["admin"])["total"]["total"]
    assert total == 14, "it counts all the same"


def test_a_role_in_the_workspace_is_not_asked(everybody: Everybody) -> None:
    """The person who runs the server may even be a plain member of the workspace."""
    hub = everybody.hub
    with hub.session() as session:
        runs_it = session.scalars(select(User).where(User.email == OWNER["email"])).one()
        row = session.scalars(select(Membership).where(Membership.user_id == runs_it.id)).one()
        row.role = "member"
    assert hub.call("GET", "/devices")[0]["allow"]["run"] is True
