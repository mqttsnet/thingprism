"""Newer versions of the official tools: who is asked and how often, what the page is told, and whose copy the
fixed command upgrades."""

import os
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations.providers.base import CliProgram, DesktopProgram, Machine, OpenMode, System
from thingprism.integrations.providers.common import npm
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web.packages import NotAsked, newest_version
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import NewestTool
from thingprism.modules.devices.newest import NewestTools, packages
from thingprism.modules.identity.models import User
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.models import UpdateState
from thingprism.runner.host import Host
from thingprism.runner.instances import tools
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.instances.shellpath import find_command
from thingprism.runner.protocol import Command, CommandResult, Hello, Kind

from .computer import wait_until
from .conftest import OWNER
from .hub import OTHER_TOOL, TOOL, Computer, Hub

REGISTRY = "https://registry.example"
NEW, OLD = "2.10.0", "2.9.1"

# ------------------------------------------------------------------ asking the registry


class Npm:
    """The registry. ``says``: what is newest; a status instead of a version is an error."""

    def __init__(self, says: str | int | Exception = NEW) -> None:
        self.says: str | int | Exception = says
        self.asked: list[httpx2.Request] = []
        self.transport = httpx2.MockTransport(self._answer)

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        if isinstance(self.says, Exception):
            raise self.says
        if isinstance(self.says, int):
            return httpx2.Response(self.says, json={"error": "no"})
        return httpx2.Response(200, json={"next": "9.9.9-beta.1", "latest": self.says})


def test_the_request_says_nothing_about_who_asks() -> None:
    there = Npm()
    assert newest_version(REGISTRY + "/", "@a/b", user_agent="ThingPrism/1", transport=there.transport) == NEW
    [request] = there.asked
    assert str(request.url) == f"{REGISTRY}/-/package/@a%2Fb/dist-tags"
    ours = {k: v for k, v in request.headers.items() if k not in ("host", "accept-encoding", "connection")}
    assert ours == {"accept": "application/json", "user-agent": "ThingPrism/1"} and not request.content


@pytest.mark.parametrize(
    ("answer", "reached"),
    [
        (httpx2.Response(404), True),
        (httpx2.Response(429), False),
        (httpx2.Response(302, headers={"location": "https://elsewhere.example"}), True),
        (httpx2.Response(200, text="<html>"), True),
        (httpx2.Response(200, json=["latest"]), True),
        (httpx2.Response(200, json={"next": "1"}), True),
        (httpx2.Response(200, json={"latest": "9" * 81}), True),
        (httpx2.Response(200, json={"latest": {"v": 1}}), True),
        (httpx2.Response(200, content=b"x" * 600_000), True),
        (httpx2.ConnectError("no"), False),
        (httpx2.ReadTimeout("slow"), False),
    ],
)
def test_an_answer_that_is_none(answer: httpx2.Response | Exception, reached: bool) -> None:
    def handle(_request: httpx2.Request) -> httpx2.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    with pytest.raises(NotAsked) as caught:
        newest_version(REGISTRY, "x", user_agent="t", transport=httpx2.MockTransport(handle))
    assert caught.value.reached is reached


def test_every_fixed_command_names_one_package() -> None:
    """Installing and upgrading are the same package on every system, and that is what is asked for."""
    for provider in registry.all():
        cli = provider.cli
        commands = [*cli.install.values(), *cli.upgrade.values()] if cli is not None else []
        if not commands:
            assert npm.package(cli) is None
            continue
        assert cli is not None
        names = {npm.package(CliProgram(command="x", install={"linux": argv})) for argv in commands}
        assert len(names) == 1 and names == {npm.package(cli)} and None not in names, provider.id
        assert all(argv[-1].endswith("@latest") for argv in cli.upgrade.values()), provider.id
        assert provider.cli is not None and provider.cli.homepage.startswith("https://")


# ------------------------------------------------------------------ how often


def tool(provider: str = TOOL, version: str | None = OLD, **more: Any) -> dict[str, Any]:
    return {"provider": provider, "mode": "cli", "version": version, "path": "/x", **more}


@pytest.fixture
def laptop(hub: Hub) -> Computer:
    with hub.session() as session:
        owner = session.scalars(select(User.id).where(User.email == OWNER["email"])).one()
    made = hub.computer("Laptop", embedded=False, owner_id=owner)
    made.set(tools=[tool(installed_by="command")])
    return made


@pytest.fixture
def there() -> Npm:
    return Npm()


@pytest.fixture
def looks(hub: Hub, there: Npm) -> NewestTools:
    return worker(hub, there)


def worker(hub: Hub, there: Npm, *, enabled: bool = True, **more: Any) -> NewestTools:
    ctx = updates.Context(
        version="1.2.3", deployment="docker", database="sqlite", enabled=enabled, url="https://x.invalid",
        transport=there.transport,
    )  # fmt: skip
    return NewestTools(hub.app.state.session_factory, ctx, REGISTRY, **more)


def shown(hub: Hub) -> list[dict[str, Any]]:
    [device] = hub.call("GET", "/devices")
    return device["tools"]


def test_once_a_day_and_about_all_of_them(hub: Hub, laptop: Computer, there: Npm, looks: NewestTools) -> None:
    now = utcnow()
    looks.round(now)
    assert len(there.asked) == len(packages()) > 1, "which of them are here is nobody's business"
    assert all(request.headers["user-agent"].startswith("ThingPrism/1.2.3 ") for request in there.asked)
    looks.round(now + timedelta(hours=23))
    assert len(there.asked) == len(packages())
    looks.round(now + timedelta(hours=24))
    assert len(there.asked) == 2 * len(packages())


def test_without_such_a_tool_nobody_is_asked(
    hub: Hub, laptop: Computer, there: Npm, looks: NewestTools
) -> None:
    laptop.set(tools=[tool("custom:1")])
    looks.round(utcnow())
    assert there.asked == []


@pytest.mark.parametrize(
    ("interval", "days", "asks"),
    [("daily", 1, True), ("weekly", 1, False), ("weekly", 7, True), ("off", 30, False)],
)
def test_it_follows_the_setting(
    hub: Hub, laptop: Computer, there: Npm, looks: NewestTools, interval: str, days: int, asks: bool
) -> None:
    now = utcnow()
    looks.round(now)
    before = len(there.asked)
    with hub.session() as session:
        updates.status(session, hub.app.state.update_context)
        session.get_one(UpdateState, 1).interval = interval
    looks.round(now + timedelta(days=days))
    assert (len(there.asked) > before) is asks


@pytest.mark.parametrize("by_hand", [False, True])
def test_switched_off_for_the_whole_server(hub: Hub, laptop: Computer, there: Npm, by_hand: bool) -> None:
    worker(hub, there, enabled=False).round(utcnow(), by_hand=by_hand)
    assert there.asked == []


def test_asked_for_by_hand(hub: Hub, laptop: Computer, there: Npm, looks: NewestTools) -> None:
    """Also when it does not look by itself. Pressed twice it asks once."""
    now = utcnow()
    with hub.session() as session:
        updates.status(session, hub.app.state.update_context)
        session.get_one(UpdateState, 1).interval = "off"
    looks.round(now, by_hand=True)
    once = len(there.asked)
    assert once == len(packages())
    looks.round(now + timedelta(seconds=20), by_hand=True)
    assert len(there.asked) == once
    looks.round(now + timedelta(minutes=2), by_hand=True)
    assert len(there.asked) == 2 * once


def test_the_button_of_a_computer_asks_as_well(hub: Hub, laptop: Computer, there: Npm) -> None:
    before = hub.app.state.newest_tools
    hub.app.state.newest_tools = looks = worker(hub, there, start_delay=3600.0)
    looks.start()
    try:
        hub.call("POST", f"/devices/{laptop.id}/scan", status=202)
        wait_until(lambda: len(there.asked) == len(packages()))
        wait_until(lambda: shown(hub)[0]["newer_version"] == NEW)
    finally:
        looks.stop()
        hub.app.state.newest_tools = before
    assert laptop.commands()[0].kind == Kind.DETECT


@pytest.mark.parametrize("trouble", [httpx2.ConnectError("no way out"), 404])
def test_a_registry_that_does_not_answer(
    hub: Hub, laptop: Computer, there: Npm, looks: NewestTools, trouble: Exception | int
) -> None:
    """What was known stays, and it is not asked again and again."""
    now = utcnow()
    looks.round(now)
    asked, there.says = len(there.asked), trouble
    looks.round(now + timedelta(days=1))
    again = len(there.asked) - asked
    assert again == (len(packages()) if trouble == 404 else 1), "one try says it for all"
    looks.round(now + timedelta(days=1, hours=1))
    assert len(there.asked) == asked + again and shown(hub)[0]["newer_version"] == NEW


# ------------------------------------------------------------------ what the page is told


@pytest.mark.parametrize(
    ("found", "newer"),
    [
        (tool(installed_by="command"), NEW),
        (tool(installed_by="other"), NEW),
        (tool(), NEW),
        (tool(installed_by="app"), None),
        (tool(version=NEW, installed_by="command"), None),
        (tool(version="2.11.0", installed_by="command"), None),
        (tool(version="2.10.0-rc.1", installed_by="command"), NEW),
        (tool(version="2.11.0-alpha.3", installed_by="command"), None),
        (tool(version="2.9", installed_by="command"), None),
        (tool(version="2025.10.02-0a1b2c3", installed_by="command"), None),
        (tool(version=None, installed_by="command"), None),
        (tool("custom:1"), None),
        (tool() | {"mode": "desktop"}, None),
    ],
    ids=lambda value: str(value.get("version")) if isinstance(value, dict) else str(value),
)
def test_a_verdict_only_where_there_is_one(
    hub: Hub, laptop: Computer, looks: NewestTools, found: dict[str, Any], newer: str | None
) -> None:
    laptop.set(tools=[tool(OTHER_TOOL, NEW), found])
    looks.round(utcnow())
    assert [t["newer_version"] for t in shown(hub)] == [None, newer]
    assert shown(hub)[1]["installed_by"] == found.get("installed_by")


def test_a_version_nobody_can_read(hub: Hub, laptop: Computer, there: Npm, looks: NewestTools) -> None:
    there.says = "newest"
    looks.round(utcnow())
    assert shown(hub)[0]["newer_version"] is None


def test_before_it_is_said_the_computer_looks_again(hub: Hub, laptop: Computer, looks: NewestTools) -> None:
    """They may have upgraded it by hand. One that is behind nothing, or away, is left alone."""
    now = utcnow()
    looks.round(now)
    [look] = laptop.commands()
    assert look.kind == Kind.DETECT
    laptop.answer(look, tools=[tool(version=NEW, installed_by="command")])
    assert shown(hub)[0]["newer_version"] is None
    looks.round(now + timedelta(days=1))
    assert laptop.commands() == []
    laptop.set(tools=[tool()], last_seen_at=now - timedelta(days=2))
    looks.round(now + timedelta(days=2))
    assert laptop.commands() == []


def test_after_an_update_of_thingprism_each_computer_looks_again(hub: Hub, laptop: Computer) -> None:
    """The version before did not say how a tool was installed."""

    def hello(version: str) -> list[str]:
        with hub.session() as session:
            devices.greet(
                session, laptop.id, Hello(version=version, name="x", os="Linux", session_id=uuid.uuid4())
            )
        return [str(c.kind) for c in laptop.commands()]

    assert hello("0.1.1") == [], "a new one is looked at when it is connected"
    assert hello("0.1.1") == []
    assert hello("0.2.0") == ["detect"]


@pytest.mark.parametrize("way", ["other", "app"])
def test_the_fixed_command_does_not_touch_another_copy(hub: Hub, laptop: Computer, way: str) -> None:
    laptop.set(tools=[tool(installed_by=way)], os="macOS 15.2")
    refused = hub.refused("POST", f"/devices/{laptop.id}/tools/{TOOL}/upgrade")
    assert (refused["status"], refused["code"]) == (409, "tool_upgrade_another_way")
    assert refused["params"]["command"] == "npm" and laptop.commands() == []


def upgraded(hub: Hub, laptop: Computer, version: str | None) -> dict[str, Any]:
    """The button is pressed, npm ends without an error, and this version is there then."""
    hub.call("POST", f"/devices/{laptop.id}/tools/{TOOL}/upgrade", status=202)
    there = tool(version=version, installed_by="command")
    result = {"ok": True, "tools": [there], "tool": there, "output": "changed 1 package"}
    command = laptop.command("tool_upgrade")
    with hub.session() as session:
        devices.answer(session, laptop.id, CommandResult(id=command.id, result=result))
    [device] = hub.call("GET", "/devices")
    [ended] = device["packages"]
    return ended


def recorded(hub: Hub) -> list[str | None]:
    with hub.session() as session:
        rows = session.scalars(select(AuditEvent).where(AuditEvent.action == "device.tool_upgraded"))
        return [row.details["version"] for row in rows]


@pytest.mark.parametrize("then", [OLD, "2.9.0"])
def test_npm_ends_well_and_the_newer_version_is_not_there(
    hub: Hub, laptop: Computer, looks: NewestTools, then: str
) -> None:
    """A mirror that is behind, a minimum age of a release, or one that was withdrawn."""
    looks.round(utcnow())
    laptop.commands()
    ended = upgraded(hub, laptop, then)
    assert (ended["state"], ended["version"]) == ("failed", then)
    assert ended["reason"]["code"] == "tool_upgrade_not_there"
    assert ended["reason"]["params"] == {"tool": "Codex", "command": "npm", "newest": NEW, "version": then}
    assert ended["output"] == "changed 1 package" and recorded(hub) == []
    assert shown(hub)[0]["newer_version"] == NEW, "it is still to be had"


@pytest.mark.parametrize("then", [NEW, "2.9.5", "2.11.0", None])
def test_a_version_that_moved_on_is_an_upgrade(
    hub: Hub, laptop: Computer, looks: NewestTools, then: str | None
) -> None:
    """Also where it is not the newest: the page goes on to say that there is a newer one."""
    looks.round(utcnow())
    laptop.commands()
    ended = upgraded(hub, laptop, then)
    assert (ended["state"], ended["version"], ended["reason"]) == ("done", then, None)
    assert recorded(hub) == [then]


@pytest.mark.parametrize("then", [OLD, "2.9.0"])
@pytest.mark.parametrize("known", [None, "2.9.0"])
def test_nothing_newer_was_to_be_had(hub: Hub, laptop: Computer, known: str | None, then: str) -> None:
    """Nobody promised anything, so nothing went wrong; but nothing was upgraded either."""
    if known is not None:
        worker(hub, Npm(known)).round(utcnow())
    ended = upgraded(hub, laptop, then)
    assert (ended["state"], ended["version"]) == ("done", then)
    assert ended["reason"]["code"] == "tool_upgrade_nothing_newer"
    assert ended["reason"]["params"] == {"tool": "Codex", "command": "npm", "version": then}
    assert recorded(hub) == [then], "npm was run there all the same"


def test_what_is_known_belongs_to_no_workspace(hub: Hub, laptop: Computer, looks: NewestTools) -> None:
    looks.round(utcnow())
    with hub.session() as session:
        rows = session.scalars(select(NewestTool)).all()
        assert {row.provider: row.version for row in rows} == dict.fromkeys(packages(), NEW)


# ------------------------------------------------------------------ whose copy it is, on the computer

PACKAGE = str(npm.package(registry.get(TOOL).cli))  # type: ignore[union-attr]
PROGRAM = registry.get(TOOL).cli.command  # type: ignore[union-attr]


def file(path: Path, text: str = "#!/bin/sh\necho 1.2.3\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def link(path: Path, to: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(to)
    return path


def by_npm(prefix: Path) -> Path:
    """As ``npm install -g`` leaves it."""
    folder = prefix / "lib" / "node_modules" / PACKAGE
    file(folder / "package.json", "{}")
    return link(prefix / "bin" / PROGRAM, file(folder / "bin" / f"{PROGRAM}.js"))


def by_homebrew(prefix: Path) -> Path:
    return link(prefix / "bin" / PROGRAM, file(prefix / "Caskroom" / PROGRAM / "1.2.3" / PROGRAM))


def by_its_own_installer(prefix: Path) -> Path:
    return link(prefix / "bin" / PROGRAM, file(prefix / "share" / PROGRAM / "versions" / "1.2.3"))


def by_another_package_manager(prefix: Path) -> Path:
    folder = prefix / "install" / "global" / "node_modules" / PACKAGE
    file(folder / "package.json", "{}")
    return link(prefix / "bin" / PROGRAM, file(folder / "bin" / f"{PROGRAM}.js"))


def by_the_npm_of_another_node(prefix: Path) -> Path:
    return by_npm(prefix / "another")


def linked_from_a_checkout(prefix: Path) -> Path:
    checkout = file(prefix / "checkout" / "bin" / f"{PROGRAM}.js").parents[1]
    file(checkout / "package.json", "{}")
    link(prefix / "lib" / "node_modules" / PACKAGE, checkout)
    return link(prefix / "bin" / PROGRAM, checkout / "bin" / f"{PROGRAM}.js")


def machine(home: Path, *programs: Path, system: System = "linux") -> Machine:
    """With these programs on the path, and no others."""
    path = ":".join(dict.fromkeys(str(program.parent) for program in programs))
    here = Machine(system=system, home=home, environ={"PATH": f"{path}:/usr/bin:/bin"})
    return replace(here, find_command=lambda name: find_command(name, here))


def npm_in(prefix: Path) -> Path:
    """It writes a warning first, as npm does with an old setting."""
    says = f"""#!/bin/sh
echo 'npm warn old setting' >&2
if [ "$1 $2" = "prefix -g" ]; then echo '{prefix}'; else echo "$@" >> '{prefix}/ran'; fi
"""
    return file(prefix / "bin" / "npm", says)


@pytest.mark.parametrize(
    ("installed", "way"),
    [
        (by_npm, "command"),
        (by_homebrew, "other"),
        (by_its_own_installer, "other"),
        (by_another_package_manager, "other"),
        (by_the_npm_of_another_node, "other"),
        (linked_from_a_checkout, "other"),
    ],
)
def test_only_its_own_copy_is_upgraded_with_npm(
    tmp_path: Path, installed: Callable[[Path], Path], way: str
) -> None:
    prefix = tmp_path / "opt homebrew"
    program, manager = installed(prefix), npm_in(prefix)
    here = machine(tmp_path, program, manager)
    [found] = [t for t in tools.scan([registry.get(TOOL)], here, {}) if t.mode is OpenMode.CLI]  # type: ignore[list-item]
    assert (found.path, found.version, found.installed_by) == (str(program), "1.2.3", way)

    host = Host(Profiles(tmp_path / "tp"), machine=lambda: here)
    answers: list[Any] = []
    host.handle(
        Command(id=uuid.uuid4(), kind=Kind.TOOL_UPGRADE, payload={"provider": TOOL}),
        lambda result, **more: answers.append((result, more.get("reason"))),
    )
    [(result, why)] = answers
    ran = prefix / "ran"
    if way == "command":
        assert why is None and result["tool"]["installed_by"] == "command"
        assert ran.read_text() == f"install -g {PACKAGE}@latest\n"
    else:
        assert why.code == "tool_upgrade_another_way" and not ran.exists()


def test_without_npm_there_is_nothing_to_upgrade_with(tmp_path: Path) -> None:
    program = by_npm(tmp_path / "usr")
    provider = registry.get(TOOL)
    assert provider is not None
    assert tools.Installers(machine(tmp_path)).of(provider, program) == "other"


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write everywhere")
def test_a_copy_of_the_administrator_is_theirs(tmp_path: Path) -> None:
    prefix = tmp_path / "usr"
    program = by_npm(prefix)
    folder = prefix / "lib" / "node_modules"
    folder.chmod(0o555)
    try:
        assert not npm.puts_there(program, PACKAGE, prefix, "linux")
    finally:
        folder.chmod(0o755)


def test_as_npm_leaves_it_on_windows(tmp_path: Path) -> None:
    prefix = tmp_path / "npm"
    file(prefix / "node_modules" / PACKAGE / "package.json", "{}")
    beside, elsewhere = file(prefix / f"{PROGRAM}.cmd"), file(tmp_path / "links" / f"{PROGRAM}.exe")
    assert npm.puts_there(beside, PACKAGE, prefix, "windows")
    assert not npm.puts_there(elsewhere, PACKAGE, prefix, "windows")


def test_one_that_came_with_the_desktop_app(tmp_path: Path) -> None:
    """It is renewed with the app. Its version says nothing about what npm has."""
    plain = registry.get(TOOL)
    assert plain is not None
    app = tmp_path / "Applications" / "Tool.app"
    inside = file(app / "Contents" / "Resources" / PROGRAM)
    provider = replace(
        plain,
        desktop=DesktopProgram(macos=("Tool.app",), bundled_cli={"macos": f"Contents/Resources/{PROGRAM}"}),
    )
    here = replace(machine(tmp_path, system="macos"), app_dirs=(tmp_path / "Applications",))
    assert tools.Installers(here).of(provider, inside) == "app"


def test_npm_is_asked_once(tmp_path: Path) -> None:
    prefix = tmp_path / "usr"
    program, asked = by_npm(prefix), []

    def ask(path: Path, args: Any, _env: Any) -> str:
        asked.append((path.name, *args))
        return f"{prefix}\n"

    installers = tools.Installers(machine(tmp_path, npm_in(prefix)), ask)
    provider = registry.get(TOOL)
    assert provider is not None
    assert [installers.of(provider, program) for _ in range(3)] == ["command"] * 3
    assert asked == [("npm", "prefix", "-g")]
