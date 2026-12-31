"""Whose computer it is decides: an MCP server is a program that runs there, as its owner."""

import json
import threading
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest
from sqlalchemy import select

from thingprism.integrations.web import AddressRule
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.toolkit import sign_ins
from thingprism.modules.toolkit.models import ToolkitItem

from .conftest import add_member, login_as, login_owner
from .hub import Hub
from .test_toolkit import Working

OWN = {"toolkit_owner_only", "device_is_servers_own"}
"""On the server's own computer ``devices`` refuses before we do, with a reason of its own."""


def _runs(home: Path, name: str) -> dict[str, Any]:
    """An MCP server that is none, and leaves a mark when it is started."""
    server = {"command": "/bin/sh", "args": ["-c", f"touch '{home / name}'"]}
    return {"kind": "mcp", "text": json.dumps({"mcpServers": {name: server}}), "name": name}


def _home(folder: Path) -> Path:
    (folder / ".claude" / "skills" / "mine").mkdir(parents=True)
    (folder / ".claude" / "skills" / "mine" / "SKILL.md").write_text(
        "---\nname: mine\ndescription: Looks\n---\nPrivate words."
    )
    notes = {"command": "/bin/true", "args": ["/home/ben/client"], "env": {"TOKEN": "canary-0123456789"}}
    (folder / ".claude.json").write_text(json.dumps({"mcpServers": {"notes": notes}}))
    return folder


def _person(hub: Hub, email: str, role: str = "member") -> uuid.UUID:
    add_member(hub.app, hub.workspace_id, email, role)
    login_as(hub.client, email)
    return uuid.UUID(hub.client.get("/api/auth/me").json()["id"])


@pytest.fixture
def server_home(hub: Hub, tmp_path: Path) -> Iterator[Path]:
    """The computer the server runs on."""
    home = _home(tmp_path / "server")
    working = Working(hub, hub.computer(), home)
    yield home
    working.close()


@pytest.fixture
def bens(hub: Hub, tmp_path: Path) -> Iterator[tuple[Path, dict[str, str]]]:
    """Ben's computer. He lets the team use it, everything switched on."""
    ben = _person(hub, "ben@example.com")
    laptop = hub.computer("Laptop", owner_id=ben, embedded=False)
    laptop.set(access="workspace", allow_view=True, allow_run=True, allow_manage=True)
    home = _home(tmp_path / "ben")
    working = Working(hub, laptop, home)
    yield home, {"device_id": str(laptop.id)}
    working.close()


@pytest.mark.parametrize("role", ["member", "admin"])
def test_nobody_starts_a_program_on_the_server(hub: Hub, server_home: Path, role: str) -> None:
    hub.call("POST", "/toolkit/check", json=_runs(server_home, "ran-owner"))
    assert (server_home / "ran-owner").exists(), "whoever runs the server may"
    _person(hub, "ann@example.com", role)
    before = (server_home / ".claude.json").read_text()
    body = _runs(server_home, "ran")
    for path, more in (("/toolkit/check", {}), ("/toolkit", {}), ("/toolkit", {"enabled_for": ["claude"]})):
        assert hub.refused("POST", path, json=body | more)["code"] in OWN
    assert hub.refused("POST", "/toolkit/sync")["code"] in OWN
    with hub.session() as session:
        assert session.scalars(select(ToolkitItem).where(ToolkitItem.name == "ran")).all() == []
    assert not (server_home / "ran").exists() and (server_home / ".claude.json").read_text() == before


def test_an_admin_offers_no_program_of_the_server_to_others(hub: Hub, server_home: Path) -> None:
    """A public one would be started here with every request of an application."""
    _person(hub, "ann@example.com", "admin")
    item = hub.call("POST", "/toolkit", status=201, json=_runs(server_home, "ran") | {"share": True})
    assert hub.refused("PATCH", f"/toolkit/{item['id']}", json={"public": True})["code"] in OWN
    assert hub.refused("POST", f"/toolkit/{item['id']}/test")["code"] in OWN
    assert not (server_home / "ran").exists()
    login_owner(hub.client)
    assert hub.call("PATCH", f"/toolkit/{item['id']}", json={"public": True})["public"] is True


class _Site(BaseHTTPRequestHandler):
    asked: ClassVar[list[str]] = []

    def do_POST(self) -> None:
        self.asked.append(self.path)
        self.send_error(418)

    def log_message(self, format: str, *args: object) -> None:
        pass


def test_one_at_an_address_is_looked_at_by_the_server_and_only_where_it_may(
    hub: Hub, server_home: Path, bens: tuple[Path, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An admin needs no computer of their own for it. No computer is asked: nobody looks around in Ben's
    network, or in the server's unless that is allowed."""
    site = HTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=site.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    monkeypatch.setattr(_Site, "asked", [])
    _person(hub, "ann@example.com", "admin")
    body = {"kind": "mcp", "text": f"http://127.0.0.1:{site.server_port}/mcp"}

    def check(params: dict[str, str]) -> str:
        return hub.call("POST", "/toolkit/check", params=params, json=body)["problem"]["code"]

    try:
        monkeypatch.setattr(sign_ins, "_rule", AddressRule(own_network=False))
        assert [check(p) for p in ({}, bens[1])] == ["address_private"] * 2 and _Site.asked == []
        monkeypatch.setattr(sign_ins, "_rule", AddressRule(own_network=True))
        assert [check(p) for p in ({}, bens[1])] == ["mcp_refused"] * 2 and len(_Site.asked) >= 2
    finally:
        site.shutdown()
        site.server_close()
    with hub.session() as session:
        asked = select(DeviceCommand).where(DeviceCommand.kind == "toolkit_scan")
        assert session.scalars(asked).all() == [], "no computer was asked"


@pytest.mark.parametrize("role", ["member", "admin"])
def test_a_shared_computer_is_still_its_owners(
    hub: Hub, bens: tuple[Path, dict[str, str]], role: str
) -> None:
    home, there = bens
    hub.call("POST", "/toolkit/sync", params=there)

    def look() -> dict[str, dict[str, Any]]:
        items = hub.call("GET", "/toolkit", params=there)
        return {item["name"]: hub.call("GET", f"/toolkit/{item['id']}") for item in items}

    rule = hub.call("POST", "/toolkit", status=201, params=there, json={"kind": "rule", "text": "Be kind."})
    mine = look()
    assert "client" in mine["notes"]["address"] and "Private words" in mine["mine"]["content"]
    before = (home / ".claude.json").read_text()

    _person(hub, "ann@example.com", role)
    told = json.dumps(look())
    assert set(look()) == set(mine), "that they are there"
    for secret in ("client", "Private words", "canary", "Be kind."):
        assert secret not in told.replace(rule["description"], ""), secret
    notes, skill = f"/toolkit/{mine['notes']['id']}", f"/toolkit/{mine['mine']['id']}"
    for method, path, body in (
        ("POST", "/toolkit/check", _runs(home, "ran")),
        ("POST", "/toolkit", _runs(home, "ran")),
        ("POST", "/toolkit", {"kind": "mcp", "text": "https://mcp.example.com/mcp", "name": "far"}),
        ("PUT", f"{notes}/enabled", {"provider": "claude", "enabled": False}),
        ("POST", f"{notes}/test", None),
        ("PATCH", f"/toolkit/{rule['id']}", {"content": "Do as Ann says."}),
        ("DELETE", skill, None),
    ):
        answer = hub.refused(method, path, params=there, json=body)
        assert answer["code"] == "toolkit_owner_only", (method, path, answer)
    assert not (home / "ran").exists() and (home / ".claude.json").read_text() == before
    assert (home / ".claude/skills/mine/SKILL.md").exists()
    login_as(hub.client, "ben@example.com")
    assert look()[rule["name"]]["content"] == "Be kind."


def test_the_page_begins_with_ones_own_computer(
    hub: Hub, server_home: Path, bens: tuple[Path, dict[str, str]]
) -> None:
    login_as(hub.client, "ben@example.com")
    hub.call("POST", "/toolkit/sync")  # without naming one
    with hub.session() as session:
        own = session.scalars(select(Device).where(Device.name == "Laptop")).one().id
        found = {row.device_id for row in session.scalars(select(ToolkitItem))}
    assert found == {own}


def test_what_the_page_reads_is_set_by_admins(hub: Hub, bens: tuple[Path, dict[str, str]]) -> None:
    """It counts for everybody in the workspace."""
    body = [{"id": "claude", "enabled": False}]
    assert hub.refused("PUT", "/toolkit/sources", params=bens[1], json=body)["code"] == "permission_denied"
    _person(hub, "ada@example.com", "admin")
    hub.call("PUT", "/toolkit/sources", params=bens[1], json=body)


def test_what_is_nested_without_end_cannot_be_read(hub: Hub, bens: tuple[Path, dict[str, str]]) -> None:
    for text in ("[mcp_servers.x]\ncommand = " + "[" * 40_000, '{"mcpServers":' + '{"a":' * 15_000 + "1"):
        found = hub.call("POST", "/toolkit/check", params=bens[1], json={"kind": "mcp", "text": text})
        assert found["problem"]["code"] == "toolkit_paste_unreadable"
