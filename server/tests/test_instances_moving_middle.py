"""What can happen while a conversation is on its way. Written by somebody who did not write the move."""

# ruff: noqa: F401, F811

import io
import time
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations.providers.claude.moving import ClaudeMoving, folder_name
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.instances import moving
from thingprism.modules.instances.models import Conversation
from thingprism.modules.workspace.models import Membership, Workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.runner import carrying

from .computer import wait_until
from .conftest import OWNER, add_member, login_as, login_owner
from .test_instances import World, running, world
from .test_instances_moving import ID, files_of, move, talked
from .test_instances_screen import Another, Served, another, served


def state(world: World, study: Another, number: str) -> dict[str, list[str]]:
    return {
        "here": sorted(p.name.replace(number, "ID") for p in files_of(world.computer.home, number)),
        "there": sorted(p.name.replace(number, "ID") for p in files_of(study.computer.home, number)),
    }


def said(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json().get("error", {}).get("code", "ok")


@pytest.fixture
def ready(world: World, served: Served, another: Callable[..., Another]):
    conversation = talked(world, "claude", world.account("claude", "a@example.com"))
    study = another(OWNER["email"])
    there = study.account(world.app, world.workspace_id, "b@example.com")
    return conversation, study, there, world.computer.tools.started[-1]["conversation"]


def in_the_middle(monkeypatch: pytest.MonkeyPatch, do: Callable[[], None]) -> None:
    """After it was packed, before it is written there."""
    seal = carrying.seal

    def sealed(*args: Any) -> bytes:
        do()
        return seal(*args)

    monkeypatch.setattr(carrying, "seal", sealed)


@pytest.mark.parametrize("why", ["account of the other computer", "account of somebody else"])
def test_what_fails_at_the_end_can_be_tried_again(world: World, ready: Any, why: str) -> None:
    conversation, study, there, _ = ready
    if why == "account of somebody else":
        add_member(world.app, world.workspace_id, "ann@example.com", "member")
        wrong = study.account(world.app, world.workspace_id, "ann-sub@example.com")
        with world.app.state.session_factory.begin() as session:
            ann = session.scalars(select(User.id).where(User.email == "ann@example.com")).one()
            session.get_one(Account, uuid.UUID(wrong)).owner_id = ann
    else:
        wrong = world.account("claude", "second@example.com")
    first = move(world, conversation["id"], study.id, study.computer.project, account_id=wrong)
    second = move(world, conversation["id"], study.id, study.computer.project, account_id=there)
    assert first.status_code >= 400 and second.status_code == 200, second.text


def test_the_role_ends_in_the_middle(world: World, ready: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    conversation, study, _, _ = ready

    def demote() -> None:
        with world.app.state.session_factory.begin() as session:
            session.scalars(select(Membership)).one().role = Role.VIEWER

    in_the_middle(monkeypatch, demote)
    answer = move(world, conversation["id"], study.id, study.computer.project)
    assert answer.status_code >= 400


@pytest.mark.parametrize("which", ["source", "target"])
def test_the_permission_of_a_computer_ends_in_the_middle(
    world: World, ready: Any, monkeypatch: pytest.MonkeyPatch, which: str
) -> None:
    conversation, study, _, number = ready

    def switch_off() -> None:
        with world.app.state.session_factory.begin() as session:
            id = study.id if which == "target" else uuid.UUID(conversation["device_id"])
            session.get_one(Device, id).allow_run = False

    in_the_middle(monkeypatch, switch_off)
    answer = move(world, conversation["id"], study.id, study.computer.project)
    import time

    time.sleep(3)
    assert answer.status_code >= 400 and state(world, study, number)["there"] == []


def test_another_workspace(world: World, ready: Any) -> None:
    conversation, study, _, number = ready
    with world.app.state.session_factory.begin() as session:
        other = Workspace(name="Other")
        session.add(other)
        session.flush()
        me = session.scalars(select(User.id)).first()
        session.add(Membership(workspace_id=other.id, user_id=me, role=Role.OWNER))
        session.add(
            Device(
                workspace_id=other.id, name="x", kind="runner", owner_id=me, access="owner", token_digest="t"
            )
        )
        session.flush()
        other_id = str(other.id)
        theirs = session.scalars(select(Device.id).where(Device.workspace_id == other.id)).one()
    body = {"device_id": str(study.id), "working_dir": str(study.computer.project)}
    out = world.client.post(f"/api/workspaces/{other_id}/conversations/{conversation['id']}/move", json=body)
    into = move(world, conversation["id"], theirs, study.computer.project)
    assert out.status_code == into.status_code == 404 and state(world, study, number)["there"] == []


def test_gone_on_with_here_in_the_middle(
    world: World, served: Served, ready: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    conversation, study, _, number = ready
    browser, answers = served.browser(), []

    def try_both() -> None:
        url = f"{world.url}/conversations/{conversation['id']}"
        answers.append(browser.post(f"{url}/resume", json={}))
        again = {"device_id": str(study.id), "working_dir": str(study.computer.project)}
        answers.append(browser.post(f"{url}/move", json=again))

    in_the_middle(monkeypatch, try_both)
    assert move(world, conversation["id"], study.id, study.computer.project).status_code == 200
    assert [said(answer) for answer in answers] == [(409, "conversation_moving")] * 2
    assert state(world, study, number) == {"here": ["ID.jsonl.moved"], "there": ["ID.jsonl"]}


def test_opened_there_without_us_in_the_middle(
    world: World, ready: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The computer finds it open only when it is to put it away. Then the other one does."""
    conversation, study, _, number = ready
    there = world.computer.supervisor
    in_the_middle(monkeypatch, lambda: monkeypatch.setattr(there, "has_open", lambda _conversation: True))
    answer = move(world, conversation["id"], study.id, study.computer.project)
    assert said(answer)[1] == "conversation_open"
    wait_until(lambda: state(world, study, number)["there"] == ["ID.jsonl.moved"])
    assert state(world, study, number)["here"] == ["ID.jsonl"]
    (listed,) = world.client.get(f"{world.url}/conversations").json()
    assert (listed["id"], listed["device_id"]) == (conversation["id"], conversation["device_id"])


def test_the_list_of_that_computer_is_quicker(
    world: World, ready: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It has the conversation as soon as it is written there, and tells so in its next list."""
    conversation, study, _, number = ready
    place = ClaudeMoving.place

    def placed(*args: Any) -> None:
        place(*args)
        with world.app.state.session_factory.begin() as session:
            row = Conversation(
                workspace_id=uuid.UUID(world.workspace_id),
                device_id=study.id,
                provider="claude",
                external_id=number,
                title="t",
                project="/x",
                updated_at=utcnow(),
            )
            session.add(row)

    monkeypatch.setattr(ClaudeMoving, "place", placed)
    try:
        answer = said(move(world, conversation["id"], study.id, study.computer.project))
    except Exception as exc:
        answer = (500, type(exc).__name__)
    assert answer[0] == 200


def test_a_link_in_the_folder(tmp_path: Path) -> None:
    work, elsewhere, home = tmp_path / "work", tmp_path / "elsewhere", tmp_path / "home"
    for folder in (work, elsewhere, home / "projects"):
        folder.mkdir(parents=True)
    (home / "projects" / folder_name(work)).symlink_to(elsewhere)
    ClaudeMoving().place(home, ID, {"conversation.jsonl": b"x"}, work)


def _zip(change: Callable[[zipfile.ZipFile], Any]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        change(archive)
    return out.getvalue()


def test_packages_that_lie() -> None:
    honest = _zip(lambda z: z.writestr("conversation.jsonl", b"0" * 5_000_000))
    central = honest.rfind(b"PK\x01\x02")
    small = bytearray(honest)
    small[central + 24 : central + 28] = (10).to_bytes(4, "little")  # says: ten bytes
    locked = bytearray(honest)
    locked[6] |= 1
    locked[central + 8] |= 1
    method = bytearray(honest)
    method[8:10] = method[central + 10 : central + 12] = (99).to_bytes(2, "little")
    many = _zip(lambda z: [z.writestr(f"beside/{i}", b"") for i in range(5001)])
    cases = {"says ten bytes": bytes(small), "locked": bytes(locked), "unknown method": bytes(method),
             "cut": honest[: len(honest) // 2], "many": many, "nothing": b""}  # fmt: skip
    wrong = []
    for name, packed in cases.items():
        try:
            found = {n: len(c) for n, c in carrying._unpacked(packed).items()}
            if found.get("conversation.jsonl", 0) > 10:
                wrong.append(name)
        except Exception as exc:
            if not isinstance(exc, (ValueError, zipfile.BadZipFile)):
                wrong.append(name)  # it would be told as a mistake of this computer
    assert wrong == []


def test_there_and_back(world: World, ready: Any) -> None:
    conversation, study, _, number = ready
    first = move(world, conversation["id"], study.id, study.computer.project)
    assert first.status_code == 200, first.text
    world.until(first.json()["id"], running)
    world.post(first.json()["id"], "stop")
    world.until(first.json()["id"], lambda r: r["state"] == "stopped")
    wait_until(lambda: all(n.endswith(".moved") for n in state(world, study, number)["here"]))
    back = move(world, conversation["id"], conversation["device_id"], world.computer.project)
    assert back.status_code == 200, back.text


def test_the_second_computer_is_silent_while_it_writes(
    world: World, ready: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody waits any longer, and then it arrives after all. It must not stay in two places."""
    conversation, study, _, number = ready
    unpacked = carrying._unpacked

    def slowly(packed: bytes) -> dict[str, bytes]:
        time.sleep(3)
        return unpacked(packed)

    monkeypatch.setattr(carrying, "_unpacked", slowly)
    monkeypatch.setattr(moving, "CARRY_SECONDS", 1.0)
    answer = move(world, conversation["id"], study.id, study.computer.project)
    assert said(answer) == (502, "device_silent")
    time.sleep(5)  # by now it has been unpacked there
    assert state(world, study, number) == {"here": ["ID.jsonl"], "there": []}
    monkeypatch.setattr(carrying, "_unpacked", unpacked)
    monkeypatch.setattr(moving, "CARRY_SECONDS", 30.0)
    assert move(world, conversation["id"], study.id, study.computer.project).status_code == 200
