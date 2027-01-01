"""``thingprism open``: the windows of a connected computer, opened by its owner in a terminal there."""

import asyncio
import os
import string
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism import cli
from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.core.security import token_digest
from thingprism.modules.accounts.models import Account
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.devices import runner_api
from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Instance
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.workspace.models import Membership, Workspace
from thingprism.modules.workspace.schemas import Feature
from thingprism.runner import at_terminal
from thingprism.runner.connections import WORKS, Connections, open_link
from thingprism.runner.instances import process as processes
from thingprism.runner.instances.locks import held
from thingprism.runner.link import HttpLink, LinkError
from thingprism.runner.protocol import WindowHere
from thingprism.runner.screens import attach, known
from thingprism.runner.words import WORDS, language, said, say

from .computer import Computer, wait_until
from .conftest import add_member, login_as, login_owner
from .hub import OTHER_TOOL, TOOL, Hub
from .test_connecting import begin
from .test_runner_remote import Remote, server  # noqa: F401 - a fixture
from .test_runner_screens import see

# ruff: noqa: F811 - the fixture is used by its name


@pytest.fixture(autouse=True)
def fresh_limits() -> Iterator[None]:
    runner_api.LOOKS.reset()
    runner_api.OPENS.reset()
    yield
    runner_api.LOOKS.reset()
    runner_api.OPENS.reset()


def connect(hub: Hub, server: str, root: Path, name: str = "nas") -> tuple[HttpLink, uuid.UUID]:
    connections = Connections(root)
    made = connections.join(begin(hub, server)["real"].page, name)
    return open_link(made), made.device_id


def window(
    hub: Hub, device: uuid.UUID, name: str, *, provider: str = TOOL, owner: uuid.UUID | None = None
) -> uuid.UUID:
    """One with an account that is signed in on that computer."""
    account = hub.account(name, provider=provider, owner_id=owner)
    with hub.session() as session:
        session.get_one(Account, account).device_id = device
    body = {
        "name": name,
        "provider": provider,
        "account_id": str(account),
        "working_dir": "/",
        "start": False,
    }
    made = hub.call("POST", "/instances", status=201, json={**body, "device_id": str(device)})
    return uuid.UUID(made["id"])


def person(hub: Hub, email: str) -> uuid.UUID:
    add_member(hub.app, hub.workspace_id, email, "member")
    with hub.session() as session:
        return session.scalars(select(User.id).where(User.email == email)).one()


def awake(hub: Hub, *devices: uuid.UUID) -> None:
    with hub.session() as session:
        for device in devices:
            session.get_one(Device, device).last_seen_at = utcnow()


def refused(work: Any) -> str:
    with pytest.raises(LinkError) as caught:
        work()
    return caught.value.code


# ------------------------------------------------------------------ what the computer may


def test_it_sees_and_opens_only_its_own_windows(hub: Hub, server: str, tmp_path: Path) -> None:
    nas, nas_id = connect(hub, server, tmp_path / "nas")
    _, laptop_id = connect(hub, server, tmp_path / "laptop", "laptop")
    awake(hub, nas_id, laptop_id)
    here, there = window(hub, nas_id, "公司"), window(hub, laptop_id, "家里")
    seen = nas.windows()
    assert [(w.id, w.name, w.state) for w in seen.windows] == [(here, "公司", "stopped")]
    assert refused(lambda: nas.open_window(there)) == "instance_gone"
    assert refused(lambda: nas.open_window(uuid.uuid4())) == "instance_gone", "the same as for none at all"

    opened = nas.open_window(here)
    assert (opened.state, opened.run_id is not None) == ("launching", True)
    assert nas.open_window(here).run_id == opened.run_id, "it is on its way already"
    with hub.session() as session:
        [line] = session.scalars(select(AuditEvent).where(AuditEvent.action == "instance.started"))
        assert (line.via, line.via_label) == (f"terminal:{nas_id}", "终端 · nas")
        assert session.get_one(Instance, there).state == "stopped"


def test_what_stops_the_button_stops_it_here_too(hub: Hub, server: str, tmp_path: Path) -> None:
    nas, nas_id = connect(hub, server, tmp_path)
    number = window(hub, nas_id, "公司")
    with hub.session() as session:
        session.get_one(Device, nas_id).last_seen_at = None
    assert refused(lambda: nas.open_window(number)) == "device_offline"
    awake(hub, nas_id)
    way = hub.call(
        "POST", "/proxies", status=201, json={"name": "x", "kind": "socks5", "host": "p.test", "port": 1}
    )
    with hub.session() as session:
        session.get_one(Proxy, uuid.UUID(way["id"])).state = "down"
        for row in session.scalars(select(Account)):
            row.proxy_id = uuid.UUID(way["id"])
    on_the_page = hub.refused("POST", f"/instances/{number}/start")["code"]
    assert refused(lambda: nas.open_window(number)) == on_the_page == "proxy_down"
    with hub.session() as session:
        session.get_one(Instance, number).open_mode = "desktop"
    assert refused(lambda: nas.open_window(number)) == "window_no_terminal"


def test_the_rights_are_those_its_owner_has_now(hub: Hub, server: str, tmp_path: Path) -> None:
    ann = person(hub, "ann@example.com")
    login_as(hub.client, "ann@example.com")
    nas, nas_id = connect(hub, server, tmp_path)
    awake(hub, nas_id)
    number = window(hub, nas_id, "公司", owner=ann)
    assert [w.id for w in nas.windows().windows] == [number]
    login_owner(hub.client)

    with hub.session() as session:
        membership = session.scalars(select(Membership).where(Membership.user_id == ann)).one()
        membership.role = "viewer"
    assert refused(nas.windows) == refused(lambda: nas.open_window(number)) == "permission_denied"
    with hub.session() as session:
        session.scalars(select(Membership).where(Membership.user_id == ann)).one().role = "member"
        session.get_one(User, ann).status = "disabled"
    assert refused(nas.windows) == "computer_without_owner"
    with hub.session() as session:
        session.get_one(User, ann).status = "active"
        session.delete(session.scalars(select(Membership).where(Membership.user_id == ann)).one())
    assert refused(nas.windows) in ("computer_without_owner", "invalid_runner_token")


def test_nothing_where_the_workspace_has_no_accounts(hub: Hub, server: str, tmp_path: Path) -> None:
    """What an administrator has switched off for a workspace is off here as well."""
    nas, nas_id = connect(hub, server, tmp_path)
    awake(hub, nas_id)
    number = window(hub, nas_id, "公司")
    with hub.session() as session:
        row = session.get_one(Workspace, hub.ws)
        row.features = [f.value for f in Feature if f is not Feature.ACCOUNTS]
    assert refused(nas.windows) == refused(lambda: nas.open_window(number)) == "feature_disabled"


def test_somebody_elses_window_on_a_shared_computer(hub: Hub, server: str, tmp_path: Path) -> None:
    ann = person(hub, "ann@example.com")
    nas, nas_id = connect(hub, server, tmp_path)
    awake(hub, nas_id)
    hub.call(
        "PATCH",
        f"/devices/{nas_id}",
        json={"access": "workspace", "allow": {"view": True, "run": True, "manage": True}},
    )
    login_as(hub.client, "ann@example.com")
    hers = window(hub, nas_id, "安", owner=ann, provider=OTHER_TOOL)
    login_owner(hub.client)
    assert nas.windows().windows == [], "the subscription in it is hers"
    assert refused(lambda: nas.open_window(hers)) == "window_private"


def test_the_token_of_a_computer_opens_nothing_else(hub: Hub, server: str, tmp_path: Path) -> None:
    connections = Connections(tmp_path)
    made = connections.join(begin(hub, server)["real"].page, "nas")
    headers = {"authorization": f"Bearer {made.token}"}
    stranger = TestClient(hub.app)
    for path in ("accounts", "instances", "devices", "gateway/models"):
        assert stranger.get(f"/api/workspaces/{hub.workspace_id}/{path}", headers=headers).status_code == 401
    assert stranger.post("/api/runner/windows").status_code == 401


def test_it_cannot_ask_all_the_time(hub: Hub, server: str, tmp_path: Path) -> None:
    nas, _ = connect(hub, server, tmp_path)
    for _ in range(runner_api.OPENS.limit):
        assert refused(lambda: nas.open_window(uuid.uuid4())) == "instance_gone"
    assert refused(lambda: nas.open_window(uuid.uuid4())) == "too_often_from_here"


# ------------------------------------------------------------------ in the terminal


def test_open_in_a_real_terminal(hub: Hub, server: str, tmp_path: Path) -> None:
    """Opened by the server, done by the runner, shown where it was typed, and still there after leaving."""
    computer, outer, number = Computer(tmp_path / "pc"), tmp_path / "outer", uuid.uuid4()
    outer.mkdir()
    root = tmp_path / "tp"
    _, nas_id = connect(hub, server, root)
    [connection] = Connections(root).all()
    account = computer.account(OTHER_TOOL)
    computer.sign_in(account, "a@example.com")
    with hub.session() as session:
        about: dict[str, Any] = {
            "workspace_id": hub.ws,
            "kind": "tool",
            "provider": OTHER_TOOL,
            "status": "ok",
        }
        about |= {"name": "a", "email": "a@example.com", "login_method": "link", "tags": [], "options": {}}
        session.add(Account(id=account.id, identity_id=account.id, device_id=nas_id, **about))
        session.get_one(Device, nas_id).token_digest = token_digest("token-nas")  # as ``Remote`` signs in
    run = Connections(root).folder(connection.id) / "run"
    for each in run.iterdir():
        each.unlink()
    run.rmdir()
    run.symlink_to(computer.profiles.run)
    body = {
        "name": "公司",
        "provider": OTHER_TOOL,
        "account_id": str(account.id),
        "working_dir": str(computer.project),
        "start": False,
    }
    try:
        with Remote(server, "nas", computer), held(computer.profiles.run, WORKS):
            wait_until(lambda: hub.call("GET", "/devices")[0]["online"])
            hub.call(
                "POST", "/instances", status=201, json={**body, "device_id": str(nas_id), "terminal": None}
            )
            command = [sys.executable, "-m", "thingprism.cli", "open", "公司", "--folder", str(root)]
            around = known.start(command, tmp_path, outer, number)

            async def use() -> None:
                async with known.connect(around) as terminal:
                    await see(terminal, lambda s: b"fake claude is here" in s)
                    await terminal.type(b"\x1d")
                    await see(terminal, lambda s: b"<ended>" in s)

            asyncio.run(use())
            wait_until(lambda: computer.supervisor.records.all())  # it was shown while it was still starting
            [record] = computer.supervisor.records.all()
            assert processes.state(record.process) is processes.Known.RUNNING, "leaving ends nothing"
            assert isinstance(attach.find([root / "run", *root.glob("s/*/run")], "公司"), tuple), (
                "attach finds it too"
            )
    finally:
        known.stop(outer, number)
        computer.close()


def test_it_says_at_once_when_nobody_here_would_open_it(
    hub: Hub, server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """After a restart without the line for it. The server still takes the computer for there, and would keep
    somebody waiting for a minute and a half."""
    _, nas_id = connect(hub, server, tmp_path)
    awake(hub, nas_id)
    number = window(hub, nas_id, "公司")
    monkeypatch.setattr(attach, "problem_here", lambda: None)
    started = time.monotonic()
    assert at_terminal.open_window(tmp_path, "公司") == 1
    told = capsys.readouterr()
    assert time.monotonic() - started < 10 and "thingprism connect" in told.err and not told.out
    with hub.session() as session:
        assert session.get_one(Instance, number).state == "stopped", "the server was not asked to open it"

    [connection] = Connections(tmp_path).all()
    monkeypatch.setattr(at_terminal, "ASK_SECONDS", 0.5)
    with held(Connections(tmp_path).folder(connection.id) / "run", WORKS):
        ends = threading.Timer(
            1.5, lambda: monkeypatch.setattr(Connections, "is_worked_for", lambda *_: False)
        )
        ends.start()
        assert at_terminal.open_window(tmp_path, "公司") == 1, "it ends while somebody waits"
        ends.join()
    told = capsys.readouterr()
    assert "正在打开" in told.out and "thingprism connect" in told.err
    assert time.monotonic() - started < 20


def test_windows_of_one_name_are_told_apart(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def found(name: str, number: int) -> at_terminal.Found:
        shown = WindowHere(id=uuid.UUID(int=number), name=name, tool="Codex", state="stopped")
        return at_terminal.Found(SimpleNamespace(workspace="家", id="a1"), shown)  # type: ignore[arg-type]

    there = [found("公司", 0xAAAA1111), found("公司", 0xAAAA2222), found("家里", 0xAAAA3333)]
    answers = iter(["2", "9", ""])
    monkeypatch.setattr("builtins.input", lambda _question: next(answers))
    assert at_terminal._choose(there, "公司") is there[1]
    assert at_terminal._choose(there, "公司") is at_terminal._choose(there, "公司") is None
    assert at_terminal._choose(there, "aaaa3333") is there[2], "by the end of its number, as it is shown"
    capsys.readouterr()
    assert at_terminal._choose(there, "没有") is None
    told = capsys.readouterr().err
    assert "没有" in told and told.count("公司") == 2


def test_without_a_name_the_windows_are_shown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def found(name: str, state: str) -> at_terminal.Found:
        shown = WindowHere(id=uuid.uuid4(), name=name, tool="Codex", state=state)
        return at_terminal.Found(SimpleNamespace(workspace="家", id="a1"), shown)  # type: ignore[arg-type]

    there = [found("公司", "stopped"), found("家里", "running")]
    answers = iter(["2", "", "1"])
    monkeypatch.setattr("builtins.input", lambda _question: next(answers))
    assert at_terminal._choose(there, None) is there[1]
    first, second = capsys.readouterr().out.splitlines()[1:]
    assert "公司" in first and "开着" not in first and second.endswith("开着")
    assert at_terminal._choose(there, None) is None
    assert at_terminal._choose(there[:1], None) is there[0], "nothing starts before somebody has chosen it"


def test_a_window_that_is_open_needs_no_server(
    hub: Hub, server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The connection is down. What runs here can be shown all the same, and what does not is not said to be
    missing."""
    connect(hub, server, tmp_path)
    root = tmp_path
    [connection] = Connections(root).all()

    def nobody(*_: Any, **_more: Any) -> Any:
        raise LinkError("x", answered=False)

    monkeypatch.setattr(HttpLink, "windows", nobody)
    monkeypatch.setattr(attach, "problem_here", lambda: None)
    assert at_terminal.open_window(root, "公司") == 1
    told = capsys.readouterr().err
    assert "连不上" in told and "还没有窗口" not in told

    spec = SimpleNamespace(name="公司")
    record = SimpleNamespace(
        spec=spec, instance_id=uuid.uuid4(), run_id=uuid.uuid4(), provider=TOOL, screen=True
    )
    screen = object()
    monkeypatch.setattr(at_terminal.Records, "all", lambda _self: [record])
    monkeypatch.setattr(known, "find", lambda _folder, run: screen if run == record.run_id else None)
    shown: list[Any] = []
    monkeypatch.setattr(attach, "show", lambda *what: shown.append(what) or 0)
    assert at_terminal.open_window(root, "公司") == 0 and shown == [("公司", screen)]
    assert at_terminal.open_window(root, "家里") == 1
    told = capsys.readouterr().err
    assert "「家里」没有开着" in told and "找不到" not in told, "it may well be there"
    assert "公司" in told, "those that are open are named"
    assert connection.workspace


def test_the_help_has_what_can_be_done_there(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def says(*argv: str) -> tuple[Any, str]:
        with pytest.raises(SystemExit) as ended:
            cli.main(list(argv))
        told = capsys.readouterr()
        return ended.value.code, told.out + told.err

    assert "migrate" in says("--help")[1], "a server's program has all of it"
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setitem(os.environ, "LC_ALL", "zh_CN.UTF-8")
    for argv in ((), ("--help",), ("help",), ("open", "--help")):
        code, told = says(*argv)
        assert code == 0 and "列出这台电脑上的窗口" in told and "migrate" not in told
    code, told = says("opne", "公司")
    assert code == 2 and "没有「opne」这个命令" in told and "thingprism open" in told
    monkeypatch.setitem(os.environ, "LC_ALL", "en_US.UTF-8")
    assert "list the windows of this computer" in says("--help")[1]
    (tmp_path / "web").mkdir()
    assert "migrate" in says("--help")[1], "the desktop app's own program is no such thing"


@pytest.mark.parametrize(
    ("environ", "wanted"),
    [({"LANG": "zh_CN.UTF-8"}, "zh-CN"), ({"LANG": "en_US.UTF-8"}, "en"), ({"LANG": "de_DE"}, "en"),
     ({"LC_ALL": "zh_TW.UTF-8", "LANG": "en_US"}, "zh-CN"), ({}, "zh-CN"), ({"LANG": "C.UTF-8"}, "zh-CN")],
)  # fmt: skip
def test_it_speaks_the_language_of_the_terminal(environ: dict[str, str], wanted: str) -> None:
    assert language(environ) == wanted


def test_a_server_cannot_write_over_what_was_said() -> None:
    """Whose server it is stands above the name of its workspace, which is the server's to choose."""
    evil = "家\x1b[2A\r服务器：https://good.example\u202e\n"
    told = say("about", server="https://evil.example", workspace=evil, person="Mei")
    assert told.count("\n") == WORDS["about"][0].count("\n")
    assert not [c for c in told if c != "\n" and not c.isprintable()]
    why = said(Reason(code="join_old", text="两行\n\x1b]0;x\x07好"))
    assert why == "两行\n]0;x好"


def test_both_languages_say_the_same_things(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, (chinese, english) in WORDS.items():
        names = [{f for _, f, _, _ in string.Formatter().parse(text) if f} for text in (chinese, english)]
        assert names[0] == names[1], key
    monkeypatch.setitem(os.environ, "LC_ALL", "en_US.UTF-8")
    assert say("connected") == "Connected."
