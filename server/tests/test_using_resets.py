"""Using a reset of an account's quota (modules/accounts/using_resets.py, runner/resets.py): what cannot be
undone is done once, for the right person, and nobody claims to know what they do not."""

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow, Resets
from thingprism.modules.accounts import service, using_resets
from thingprism.modules.accounts.models import Account, QuotaState, ResetUse
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.identity.models import User
from thingprism.modules.mcp import tools as mcp_tools
from thingprism.modules.notifications.models import Notification
from thingprism.modules.sharing.models import SeatPlan, Share
from thingprism.runner.host import Host
from thingprism.runner.protocol import AccountSpec, Ask, Command, Kind, ToolSpec

from .computer import Computer
from .conftest import add_member, login_as, login_owner
from .hub import OTHER_TOOL, Hub
from .hub import Computer as Desk

# ---------------------------------------------------------------- on the computer


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    yield made
    made.close()


def workspace(number: int) -> dict[str, str]:
    return {"id": f"workspace-{number}", "name": "公司", "kind": "workspace"}


def signed_in(computer: Computer, number: int | None = 1) -> AccountSpec:
    """As the server knows it after the sign-in."""
    computer.tools.set(workspace=workspace(number) if number else None)
    account = computer.account("codex")
    identity = computer.sign_in(account, "a@example.com").identity
    assert identity is not None
    return account.model_copy(update={"email": identity.email, "identity": identity.key})


def use(computer: Computer, account: AccountSpec, attempt: str = "try-1") -> dict[str, Any]:
    host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)
    answers: list[dict[str, Any]] = []
    payload = ToolSpec(account=account).model_dump(mode="json") | {"reset": attempt}
    host.handle(
        Command(id=uuid.uuid4(), kind=Kind.QUOTA, payload=payload), lambda result, **_: answers.append(result)
    )
    assert len(answers) == 1, answers
    return answers[0]


def test_a_reset_is_used_and_what_is_left_comes_along(computer: Computer) -> None:
    account = signed_in(computer)
    computer.tools.set(used=0, resets={"availableCount": 1, "credits": None})
    answer = use(computer, account)
    assert answer["reset"] == {"state": "done", "reason": None}
    assert computer.tools.resets_used == ["try-1"]
    assert answer["reading"]["windows"][0]["remaining"] == 100 and answer["reading"]["resets"]["count"] == 1
    assert use(computer, account)["reset"]["state"] == "before"
    assert computer.tools.resets_used == ["try-1"], "the same attempt takes no second one"


@pytest.mark.parametrize(
    ("says", "state", "code"),
    [
        ("nothingToReset", "nothing", None),
        ("noCredit", "none_left", None),
        ("unknown_method", "not_used", "reset_tool_too_old"),
        ("signed_out", "not_used", "sign_in_needed"),
        ("lost", "unsure", "reset_unsure"),
        ("somethingNew", "unsure", "reset_unsure"),
    ],
)
def test_every_answer_says_what_is_known(computer: Computer, says: str, state: str, code: str | None) -> None:
    account = signed_in(computer)
    computer.tools.set(consume=says)
    said = use(computer, account)["reset"]
    assert (said["state"], (said["reason"] or {}).get("code")) == (state, code)


def test_a_lost_answer_is_found_with_the_same_number(computer: Computer) -> None:
    account = signed_in(computer)
    computer.tools.set(consume="lost")
    assert use(computer, account)["reset"]["state"] == "unsure"
    computer.tools.set(consume="reset")
    assert use(computer, account)["reset"]["state"] == "before"
    assert computer.tools.resets_used == ["try-1"]


def test_nothing_is_asked_for_unless_it_is_the_right_one(computer: Computer) -> None:
    def refused(account: AccountSpec) -> str:
        said = use(computer, account)["reset"]
        assert said["state"] == "not_used" and computer.tools.resets_used == []
        assert "account/rateLimitResetCredit/consume" not in computer.tools.asked
        return said["reason"]["code"]

    account = signed_in(computer)
    assert refused(account.model_copy(update={"identity": None})) == "reset_not_sure_who"
    computer.tools.set(no_workspaces=True)
    assert refused(account) == "reset_workspace_untold", "before a start this passes, here it does not"
    computer.tools.set(no_workspaces=False, workspace=workspace(2))
    computer.sign_in(account, "a@example.com")
    assert refused(account) == "wrong_workspace"
    computer.sign_in(account, "b@example.com")
    assert refused(account) == "wrong_account"
    computer.tools.set(signed_out=True)
    assert refused(account) == "sign_in_missing"
    other = computer.account("claude")
    assert refused(other) == "reset_not_offered"


def test_a_codex_that_knows_no_workspaces_can_use_one_too(computer: Computer) -> None:
    account = signed_in(computer, None)
    assert use(computer, account)["reset"]["state"] == "done"


# ---------------------------------------------------------------- on the server


TOOL = "codex"


@pytest.fixture
def desk(hub: Hub) -> Desk:
    return hub.computer()


def with_reset(hub: Hub, desk: Desk, left: int = 0, **more: Any) -> uuid.UUID:
    with hub.session() as session:
        owner = session.scalars(select(User.id)).first()
    values = {"owner_id": owner, "identity_key": "p1.w1", "email": "a@example.com", **more}
    account = hub.account("公司", provider=TOOL, computer=desk, **values)
    read(hub, account, left, count=2)
    return account


def read(hub: Hub, account: uuid.UUID, left: int, count: int = 2) -> None:
    hub.with_session(lambda s: service.record_quota(s, account, reading(left, count)))


def reading(left: int, count: int = 1) -> QuotaReading:
    now = utcnow()
    window = QuotaWindow(kind="week", remaining=left, resets_at=now + timedelta(days=2))
    resets = Resets(count=count, until=[now + timedelta(days=9)] * count)
    return QuotaReading(windows=[window], source="codex", observed_at=now, resets=resets, workspace="w1")


def press(hub: Hub, account: uuid.UUID) -> dict[str, Any]:
    return hub.call("POST", f"/accounts/{account}/use-reset")


def shown(hub: Hub, account: uuid.UUID) -> dict[str, Any]:
    return hub.call("GET", f"/accounts/{account}")


def sent(desk: Desk) -> Command:
    return next(c for c in desk.commands() if "reset" in c.payload)


def says(desk: Desk, command: Command, state: str, why: str | None = None, left: int | None = None) -> None:
    told = reason(why).model_dump() if why else None
    now = reading(left).model_dump(mode="json") if left is not None else None
    desk.answer(command, ok=why is None, reset={"state": state, "reason": told}, reading=now)


def test_it_is_written_down_sent_once_and_shown_when_it_is_done(hub: Hub, desk: Desk) -> None:
    account = with_reset(hub, desk)
    assert press(hub, account)["state"] == "running"
    with hub.session() as session:
        use = session.get_one(ResetUse, account)
        attempt = use.attempt
    assert press(hub, account)["state"] == "running", "a second press is the same one"
    command = sent(desk)
    assert command.payload["reset"] == attempt and command.payload["account"]["identity"] == "p1.w1"
    assert not [c for c in desk.commands() if "reset" in c.payload]
    assert shown(hub, account)["reset_use"]["state"] == "running"

    says(desk, command, "done", left=100)

    out = shown(hub, account)
    assert (out["reset_use"]["state"], out["reset_use"]["message"]["code"]) == ("done", "reset_done")
    assert out["quota"]["windows"][0]["remaining"] == 100, "believed at once: somebody has just done that"
    assert out["quota"]["resets"]["count"] == 1
    with hub.session() as session:
        assert session.get_one(QuotaState, account).next_at <= utcnow(), "and looked at once more"
        codes = [n.title_reason.code for n in session.scalars(select(Notification)) if n.title_reason]
        assert "note_quota_back" not in codes, "whoever did it knows"
        [noted] = session.scalars(select(AuditEvent).where(AuditEvent.action == "account.reset_used")).all()
        assert noted.details["attempt"] == attempt and noted.private_to is not None
    press(hub, account)
    with hub.session() as session:
        assert session.get_one(ResetUse, account).attempt != attempt, "the next one is another one"


def test_without_a_reset_the_quota_that_is_back_is_still_told(hub: Hub, desk: Desk) -> None:
    account = with_reset(hub, desk)
    for _ in range(2):
        read(hub, account, 100)
    with hub.session() as session:
        codes = [n.title_reason.code for n in session.scalars(select(Notification)) if n.title_reason]
    assert "note_quota_back" in codes


def test_not_knowing_keeps_the_number(hub: Hub, desk: Desk) -> None:
    account = with_reset(hub, desk)
    press(hub, account)
    first = sent(desk)
    says(desk, first, "unsure", "reset_unsure")
    assert shown(hub, account)["reset_use"]["state"] == "unsure"
    read(hub, account, 100, count=0)  # it looks as if it had worked, and there is no reset left
    read(hub, account, 100, count=0)
    press(hub, account)
    second = sent(desk)
    assert second.payload["reset"] == first.payload["reset"]
    says(desk, second, "before", left=100)
    assert shown(hub, account)["reset_use"]["message"]["code"] == "reset_done_before"
    says(desk, second, "unsure", "reset_unsure")
    assert shown(hub, account)["reset_use"]["state"] == "done", "what comes late changes nothing"
    read(hub, account, 100, count=0)
    assert hub.refused("POST", f"/accounts/{account}/use-reset")["code"] == "reset_none"


def expire(hub: Hub) -> None:
    hub.with_session(lambda s: devices.sweep(s, utcnow() + timedelta(minutes=4)))


def test_a_computer_that_went_away(hub: Hub, desk: Desk) -> None:
    """Before it was given the command nothing can have happened; afterwards nobody knows."""
    account = with_reset(hub, desk)
    press(hub, account)
    expire(hub)
    out = shown(hub, account)["reset_use"]
    assert (out["state"], out["message"]["code"]) == ("failed", "device_silent")
    press(hub, account)
    sent(desk)
    expire(hub)
    assert shown(hub, account)["reset_use"]["state"] == "unsure"
    with hub.session() as session:
        session.get_one(ResetUse, account).state = "running"
        session.get_one(ResetUse, account).asked_at = utcnow() - timedelta(minutes=6)
    assert shown(hub, account)["reset_use"]["state"] == "unsure", "the command is gone with its computer"


@pytest.mark.parametrize("lost", ["the answer to us", "the answer of the vendor"])
def test_a_command_that_is_given_twice_uses_one(hub: Hub, desk: Desk, computer: Computer, lost: str) -> None:
    """The computer has done it, and nobody here hears of that: its answer got lost on the way, or it was
    restarted. It is given the command again and does it again, with the same number."""
    account = with_reset(hub, desk)
    theirs = signed_in(computer).model_copy(update={"id": account})
    hub.with_session(lambda s: setattr(s.get_one(Account, account), "identity_key", theirs.identity))
    home = computer.homes(theirs).used
    computer.tools.set(workspace=workspace(1))
    computer.sign_in(theirs, "a@example.com")
    assert home.exists()
    press(hub, account)

    def given(working: list[uuid.UUID]) -> Command:
        with hub.session() as session:
            work = devices.next_commands(session, desk.id, Ask(working=working))
        return next(c for c in work.commands if "reset" in c.payload)

    def done(command: Command) -> dict[str, Any]:
        """By a computer that was just started and remembers nothing."""
        host = Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor)
        answers: list[dict[str, Any]] = []
        host.handle(command, lambda result, **_: answers.append(result))
        return answers[-1]

    computer.tools.set(consume="lost" if lost == "the answer of the vendor" else "reset", used=0)
    first = given([])
    told = done(first)
    assert told["reset"]["state"] == ("unsure" if lost == "the answer of the vendor" else "done")
    assert len(computer.tools.resets_used) == 1 and shown(hub, account)["reset_use"]["state"] == "running"

    computer.tools.set(consume="reset")
    again = given([])
    assert again.id == first.id and again.payload["reset"] == first.payload["reset"]
    desk.answer(again, **done(again))

    out = shown(hub, account)
    assert (out["reset_use"]["state"], out["reset_use"]["message"]["code"]) == ("done", "reset_done_before")
    assert out["quota"]["windows"][0]["remaining"] == 100
    assert computer.tools.resets_used == [first.payload["reset"]], "one, not two"


def test_a_command_nobody_waits_for_is_not_begun_later(hub: Hub, desk: Desk) -> None:
    account = with_reset(hub, desk)
    press(hub, account)
    with hub.session() as session:
        for command in session.scalars(select(devices.DeviceCommand)):
            command.expires_at = utcnow() - timedelta(seconds=1)
    with hub.session() as session:
        assert devices.next_commands(session, desk.id, Ask(working=[])).commands == []


def test_an_older_computer_only_reads(hub: Hub, desk: Desk) -> None:
    account = with_reset(hub, desk)
    press(hub, account)
    desk.answer(sent(desk), **reading(0, 2).model_dump(mode="json"))
    out = shown(hub, account)["reset_use"]
    assert (out["state"], out["message"]["code"]) == ("failed", "reset_computer_old")


@pytest.mark.parametrize(
    ("state", "why", "code"),
    [
        ("nothing", None, "reset_nothing"),
        ("none_left", None, "reset_none_left"),
        ("not_used", "reset_not_sure_who", "reset_not_sure_who"),
    ],
)
def test_what_was_not_used_says_so(hub: Hub, desk: Desk, state: str, why: str | None, code: str) -> None:
    account = with_reset(hub, desk)
    press(hub, account)
    says(desk, sent(desk), state, why)
    out = shown(hub, account)["reset_use"]
    assert (out["state"], out["message"]["code"]) == ("failed", code)
    with hub.session() as session:
        session.get_one(ResetUse, account).ended_at = utcnow() - timedelta(hours=2)
    assert shown(hub, account)["reset_use"] is None


def test_who_may_and_when(hub: Hub, desk: Desk, client: TestClient) -> None:
    account = with_reset(hub, desk)
    path = f"/accounts/{account}/use-reset"
    without = with_reset(hub, desk, identity_key="p2.w1")
    read(hub, without, 0, count=0)
    assert hub.refused("POST", f"/accounts/{without}/use-reset")["code"] == "reset_none"
    other = hub.account(provider=OTHER_TOOL, computer=desk, owner_id=hub.row(account).owner_id)
    assert hub.refused("POST", f"/accounts/{other}/use-reset")["code"] == "reset_not_offered"
    desk.set(last_seen_at=utcnow() - timedelta(hours=1))
    assert hub.refused("POST", path)["code"] == "device_offline"
    desk.set(last_seen_at=utcnow())
    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    login_as(client, "admin@example.com")
    assert hub.refused("POST", path)["status"] == 404, "nobody else even sees it"
    login_owner(client)
    with hub.session() as session:
        plan = SeatPlan(workspace_id=hub.ws, provider=TOOL, name="x", places=1)
        session.add(plan)
        session.flush()
        owner = session.get_one(Account, account).owner_id
        session.add(
            Share(workspace_id=hub.ws, user_id=owner, kind="seat", seat_plan_id=plan.id, account_id=account)
        )
    assert hub.refused("POST", path)["code"] == "reset_seat"
    with hub.session() as session:
        assert session.scalars(select(ResetUse)).all() == [], "nothing was begun by any of them"
    assert not [c for c in desk.commands() if "reset" in c.payload]


def test_no_tool_of_an_ai_can_do_it() -> None:
    assert not [t.name for t in mcp_tools.TOOLS if "reset" in json.dumps(t.describe()).lower()]
    assert using_resets.start.__module__ not in {getattr(t.run, "__module__", "") for t in mcp_tools.TOOLS}
