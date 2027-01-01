"""Going on with a conversation on another computer. Two real runners, the second one over the network."""

# ruff: noqa: F401, F811 - fixtures of other files

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import zstandard
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations.providers.base import ToolFailed
from thingprism.integrations.providers.claude.moving import ClaudeMoving, folder_name
from thingprism.integrations.providers.codex.moving import CodexMoving
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import ConversationMove, InstanceRun
from thingprism.runner import carrying

from .computer import wait_until
from .conftest import OWNER, add_member
from .test_instances import World, running, world
from .test_instances_screen import Another, Served, another, served

WORDS = "只有我们两个知道的话"


def talked(world: World, tool: str, account: str) -> dict[str, Any]:
    """A conversation that was led here and is over, as the page lists it."""
    made = world.create(tool, account)
    world.until(made["id"], lambda r: running(r) and r["conversation_id"])
    world.post(made["id"], "stop")
    row = world.until(made["id"], lambda r: r["state"] == "stopped")
    number = row["conversation_id"] or world.computer.tools.started[-1]["conversation"]
    for path in files_of(world.computer.home, number):
        with path.open("a") as out:
            out.write(json.dumps({"type": "note", "words": WORDS}, ensure_ascii=False) + "\n")
    world.keeper._done.clear()
    world.keeper.tick(utcnow())

    def listed() -> dict[str, Any] | None:
        """With its window. The computer is also asked when it has just come, and that answer may be from
        before the window knew its conversation: then the one to wait for is still on its way."""
        rows = world.client.get(f"{world.url}/conversations").json()
        return next((row for row in rows if row["instance_id"] == made["id"]), None)

    wait_until(listed)
    found = listed()
    assert found is not None
    return found


def files_of(home: Path, conversation: str) -> list[Path]:
    folders = (home / ".claude" / "projects", home / ".codex" / "sessions")
    return [path for folder in folders for path in folder.rglob(f"*{conversation}*") if path.is_file()]


def begin(world: World, conversation: str, device: object, folder: object, **more: Any):
    body = {"device_id": str(device), "working_dir": str(folder), **more}
    return world.client.post(f"{world.url}/conversations/{conversation}/move", json=body)


@dataclass
class Ended:
    """How a move ended: refused at once, or later. ``why`` is None when it has arrived and is open there."""

    status_code: int
    why: str | None
    window: str | None = None

    def __bool__(self) -> bool:
        return self.why is None


def move(world: World, conversation: str, device: object, folder: object, **more: Any) -> Ended:
    """Begin it, and follow it to its end."""
    begun = begin(world, conversation, device, folder, **more)
    if begun.status_code != 202:
        return Ended(begun.status_code, begun.json()["error"]["code"])
    assert begun.json()["state"] == "running", "the request waits for no computer"
    return ended(world, begun.json()["id"])


def ended(world: World, number: str) -> Ended:
    def look() -> ConversationMove | None:
        with world.app.state.session_factory() as session:
            row = session.get_one(ConversationMove, uuid.UUID(number))
            return row if row.state != "running" else None

    wait_until(look, 25)
    row = look()
    assert row is not None and row.ended_at is not None
    assert (row.state == "failed") == (row.instance_id is None), row.reason
    return Ended(202, row.reason.code if row.reason else None, str(row.instance_id))


@pytest.mark.parametrize("tool", ["claude", "codex"])
def test_it_goes_on_there_and_no_longer_here(
    world: World, served: Served, another: Callable[..., Another], tool: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = world.account(tool, "a@example.com")
    study = another(OWNER["email"])
    there = study.account(world.app, world.workspace_id, "b@example.com", tool)
    conversation = talked(world, tool, here)
    number = world.computer.tools.started[-1]["conversation"]
    (world.computer.project / "geheim.py").write_text("code")
    moved = move(world, conversation["id"], study.id, study.computer.project)
    assert moved, moved
    window = world.until(str(moved.window), lambda r: running(r) and r["conversation_id"])
    assert (window["device_id"], window["account_id"], window["conversation_id"]) == (
        str(study.id),
        there,
        number,
    )
    assert study.computer.tools.started[-1]["resumed"] == number
    assert window["screen"], "nobody sits in front of that computer"
    (arrived,) = files_of(study.computer.home, number)
    assert WORDS in arrived.read_text() and arrived.stat().st_mode & 0o077 == 0
    assert not list(study.computer.home.rglob("geheim.py")), "the code is not taken along"
    # Here it is set aside: not deleted, and the tool finds it no more.
    wait_until(lambda: [p.name.endswith(".moved") for p in files_of(world.computer.home, number)] == [True])
    assert WORDS in files_of(world.computer.home, number)[0].read_text()
    listed = world.client.get(f"{world.url}/conversations").json()
    assert [(c["id"], c["device_id"]) for c in listed] == [(conversation["id"], str(study.id))]
    # The server passed it on and could not read it. Nothing of it stays behind, sealed or not.
    with world.app.state.session_factory() as session:
        commands = session.scalars(
            select(DeviceCommand).where(DeviceCommand.kind.startswith("conversation_", autoescape=True))
        ).all()
        assert commands and all(not c.payload_sealed and not c.answers for c in commands)


def test_one_that_codex_has_compressed_goes_on_there(
    world: World, served: Served, another: Callable[..., Another]
) -> None:
    here, study = world.account("codex", "a@example.com"), another(OWNER["email"])
    study.account(world.app, world.workspace_id, "b@example.com", "codex")
    conversation = talked(world, "codex", here)
    number = world.computer.tools.started[-1]["conversation"]
    (path,) = files_of(world.computer.home, number)
    content = path.read_bytes()
    path.with_name(path.name + ".zst").write_bytes(zstandard.compress(content))
    path.unlink()

    moved = move(world, conversation["id"], study.id, study.computer.project)

    assert moved, moved
    world.until(str(moved.window), lambda r: running(r) and r["conversation_id"])
    assert study.computer.tools.started[-1]["resumed"] == number
    (arrived,) = files_of(study.computer.home, number)
    assert arrived.name == path.name and arrived.read_bytes().startswith(content)
    wait_until(lambda: [p.name for p in files_of(world.computer.home, number)] == [f"{path.name}.zst.moved"])


def test_what_cannot_be_moved_stays(world: World, served: Served, another: Callable[..., Another]) -> None:
    account = world.account("claude", "a@example.com")
    conversation = talked(world, "claude", account)
    number, study = world.computer.tools.started[-1]["conversation"], another(OWNER["email"])
    project = study.computer.project

    def refused(*where: object, **more: Any) -> str:
        answer = move(world, conversation["id"], *where, **more)
        assert answer.why is not None, answer
        return answer.why

    assert refused(study.id, project) == "no_account_there"
    study.account(world.app, world.workspace_id, "b@example.com")
    assert refused(study.id, "/gibt/es/nicht") == "working_dir_missing"
    assert refused(conversation["device_id"], project) == "conversation_is_there"
    folder = study.computer.home / ".claude" / "projects" / "-x"
    folder.mkdir(parents=True)
    (folder / f"{number}.jsonl").write_text("theirs")
    assert refused(study.id, project) == "conversation_there"
    assert (folder / f"{number}.jsonl").read_text() == "theirs"
    (folder / f"{number}.jsonl").unlink()
    window = world.client.post(f"{world.url}/conversations/{conversation['id']}/resume", json={}).json()
    world.until(window["id"], lambda r: running(r) and r["conversation_id"] == number)
    assert refused(study.id, project) == "conversation_open"
    assert [p.name for p in files_of(world.computer.home, number)] == [f"{number}.jsonl"]
    assert files_of(study.computer.home, number) == []


@pytest.mark.parametrize(
    ("theirs", "why"),
    [
        ("the first computer", "conversation_not_yours"),
        ("the second computer", "conversation_not_your_computer"),
    ],
)
def test_who_may_use_a_colleagues_computer_carries_nothing_off_and_leaves_nothing_there(
    world: World, served: Served, another: Callable[..., Another], theirs: str, why: str
) -> None:
    """Both computers may be used, and the account is the team's. What a colleague led there is theirs."""
    conversation = talked(world, "claude", world.account("claude", "a@example.com"))
    study = another(OWNER["email"])
    study.account(world.app, world.workspace_id, "b@example.com")
    add_member(world.app, world.workspace_id, "ann@example.com", "member")
    first = uuid.UUID(conversation["device_id"])
    with world.app.state.session_factory.begin() as session:
        ann = session.scalars(select(User.id).where(User.email == "ann@example.com")).one()
        session.get_one(Device, first if theirs == "the first computer" else study.id).owner_id = ann
        session.get_one(Device, study.id).access = "workspace"
        for run in session.scalars(select(InstanceRun)) if theirs == "the first computer" else ():
            run.started_by = ann
    number = world.computer.tools.started[-1]["conversation"]
    answer = move(world, conversation["id"], study.id, study.computer.project)
    assert (answer.status_code, answer.why) == (403, why)
    assert [p.name for p in files_of(world.computer.home, number)] == [f"{number}.jsonl"]
    assert files_of(study.computer.home, number) == []


def test_when_writing_fails_half_way_nothing_is_left_and_nothing_is_lost(
    world: World, served: Served, another: Callable[..., Another], monkeypatch: pytest.MonkeyPatch
) -> None:
    account = world.account("claude", "a@example.com")
    conversation = talked(world, "claude", account)
    number, study = world.computer.tools.started[-1]["conversation"], another(OWNER["email"])
    study.account(world.app, world.workspace_id, "b@example.com")
    monkeypatch.setattr(carrying, "seal", lambda _key, data, _about: b"\x01" + data)
    answer = move(world, conversation["id"], study.id, study.computer.project)
    assert answer.why == "conversation_not_opened"
    assert [p.name for p in files_of(world.computer.home, number)] == [f"{number}.jsonl"]
    assert files_of(study.computer.home, number) == []


# ------------------------------------------------------------------ files from another computer

ID = "01a2b7cf-1b5a-744a-8a92-86e64661221f"


def test_helpers_of_claude_code_come_along(tmp_path: Path) -> None:
    source, target, work = tmp_path / "a", tmp_path / "b", tmp_path / "mein projekt & 代码"
    work.mkdir()
    beside = source / "projects" / "-old-place" / ID / "subagents"
    beside.mkdir(parents=True)
    (beside / "agent-1.jsonl").write_text("helper")
    (beside / "link").symlink_to("/etc/hosts")
    (source / "projects" / "-old-place" / f"{ID}.jsonl").write_text("main")
    moving = ClaudeMoving()
    found = moving.find(source, ID)
    assert set(found) == {"conversation.jsonl", "beside/subagents/agent-1.jsonl"}, "a link leads elsewhere"
    moving.place(target, ID, {name: path.read_bytes() for name, path in found.items()}, work)
    folder = target / "projects" / folder_name(work)
    assert (folder / f"{ID}.jsonl").read_text() == "main"
    assert (folder / ID / "subagents" / "agent-1.jsonl").read_text() == "helper"
    moving.put_away(source, ID)
    assert moving.find(source, ID) == {} and (beside.parent.parent / f"{ID}.jsonl.moved").exists()


@pytest.mark.parametrize(
    "name", ["../../x", "/etc/passwd", "beside/../../x", "beside/a b", "other.jsonl", "beside//x", "beside/"]
)
def test_names_that_lead_elsewhere_are_refused(tmp_path: Path, name: str) -> None:
    for moving, main in (
        (ClaudeMoving(), "conversation.jsonl"),
        (CodexMoving(), f"2026/12/27/rollout-1-{ID}.jsonl"),
    ):
        with pytest.raises(ToolFailed):
            moving.place(tmp_path / "home", ID, {main: b"x", name: b"x"}, tmp_path)
    assert not (tmp_path / "home").exists()


def test_a_codex_file_of_another_conversation_is_refused(tmp_path: Path) -> None:
    other = str(uuid.uuid4())
    with pytest.raises(ToolFailed):
        CodexMoving().place(tmp_path, ID, {f"2026/12/27/rollout-1-{other}.jsonl": b"x"}, tmp_path)
