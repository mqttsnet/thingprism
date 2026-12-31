"""Going on with a conversation on another computer. The steps are in ``runner/carrying.py``.

With a long conversation and a slow line it takes minutes, and a request may not: a proxy in front of the
server cuts it off after one. So it is begun here, every answer of a computer asks for the next step, and
``ConversationMove`` says how far it is. All of it is in the database, so a restart of the server is nothing
to it. Whatever interrupts it, the conversation is in one place afterwards:

    expect, pack   nothing is written anywhere. It is given up, and the conversation is where it was
    place          the other computer has a copy, or may have one: it sets that aside again, now or when it
                   is back (``_take_back``), and the first one has its own still
    away           both have it. The first one sets its own aside, now or when it is back. When it cannot,
                   because somebody has gone on with it there, the other one does

The server passes sealed bytes on from one computer to the other. They are not for it: it has no key to
them, and writes them nowhere but into the command that carries them, sealed once more, until that is done.
It does hand on the key of the computer they go to, so this holds for a server that is honest. Whoever
connects to somebody else's server trusts it with that, and the page says so.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.db import hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.core.schemas import Reason
from thingprism.core.trace import LogState, describe, event, trace
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import actions, history, starting
from .models import Conversation, ConversationMove, Instance
from .reasons import reason
from .schemas import ConversationMoveOut, MoveIn, ResumeIn

log = logging.getLogger("thingprism.instances")
KEPT = devices.LONG
"""As long as a computer may still be asked to set something aside that came with it."""
NOT_KNOWN = ("device_silent", "device_restarted", "computer_error")
"""The answer to ``place`` says nothing about whether the conversation has been written."""
UNDO = "undo:"
"""Before the number of the move, in the command that takes back what it has put there."""

_texts: dict[str, str] = {}


def step(name: str, text: str) -> str:
    """The log is told when a step begins, and with the same words when it has ended."""
    _texts[name] = text
    return name


EXPECT = step("expect", "看看那台电脑能不能接着做")
PACK = step("pack", "把对话加密打包")
PLACE = step("place", "传到那台电脑")
AWAY = step("away", "原来的电脑上收起这个对话")

PATIENCE = {
    EXPECT: devices.SHORT + timedelta(minutes=1),
    PACK: devices.WAITS[Kind.CONVERSATION_PACK] + timedelta(minutes=1),
    PLACE: devices.WAITS[Kind.CONVERSATION_PLACE] + timedelta(minutes=1),
    AWAY: timedelta(seconds=devices.ASK_SECONDS),
}
"""How long a step may take. Its command ends before that, with a reason that ends the move too: this is for
one that has got lost. Only ``away`` is waited for no longer than this: it has arrived by then, and the first
computer does its part when it is back."""


# ------------------------------------------------------------------ beginning


def start(
    session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID, data: MoveIn
) -> ConversationMoveOut:
    """Take it to the other computer and open it there. When it is on its way there already, that is the
    answer. Whatever goes wrong, the conversation is still where it was."""
    row = history.get(session, ctx, conversation_id)
    source = devices.require_run(session, ctx, row.device_id)
    target = devices.require_run(session, ctx, data.device_id)
    for device_id in sorted({source.id, target.id}):
        devices.hold(session, device_id)
    if hold_row(session, Conversation, row.id) is None:  # of two at the same moment the second sees the first
        raise NotFound("这个对话不存在", code="conversation_not_found")
    going = history.on_its_way(session, row.id)
    if going is not None:
        if (going.target_id, going.started_by) == (target.id, ctx.user.id):
            return history.move_out(going)
        raise Conflict.because(reason("conversation_moving"))
    if row.device_id != source.id:  # it has just arrived somewhere else
        raise Conflict.because(reason("changed_meanwhile"))
    _require_theirs(session, ctx, row, source, target)
    if source.id == target.id:
        raise Conflict.because(reason("conversation_is_there"))
    if history.open_window(session, row) is not None:
        raise Conflict.because(reason("conversation_open"))
    provider = registry.get(row.provider)
    tool = starting.tool_name(row.provider)
    if provider is None or "move_conversation" not in provider.supports:
        raise Conflict.because(reason("conversation_stays", tool=tool))
    account_id = data.account_id or history.usual_account(session, ctx, row.provider, target.id)
    if account_id is None:  # asked before anything is moved to where nobody could go on with it
        raise Conflict.because(reason("no_account_there", tool=tool, name=target.label))
    starting.check_account_on(session, ctx, row.provider, target.id, account_id)
    for device in (source, target):
        devices.require_online(session, device.id)
        _require_settled(session, row, device)
    move = ConversationMove(
        id=uuid.uuid4(),
        workspace_id=ctx.workspace_id,
        conversation_id=row.id,
        provider=row.provider,
        external_id=row.external_id,
        source_id=source.id,
        target_id=target.id,
        target_name=target.label[:80],
        account_id=account_id,
        folder=data.working_dir,
        started_by=ctx.user.id,
    )
    said = _name(move)
    with trace(
        said.code, said.text, params=said.params, area="instance", workspace_id=ctx.workspace_id,
        refs=_refs(move), lasting=True,
    ) as t:  # fmt: skip
        move.trace_id = t.id
        session.add(move)
        session.flush()
        _tell_step(move, "started")
        _ask(session, move, target, {"working_dir": move.folder})
    return history.move_out(move)


def _require_settled(session: Session, row: Conversation, device: Device) -> None:
    """A computer that was away may still have to set aside what an earlier move has left there. Until it
    has, nothing new goes there: it would be taken for that, and be put away with it."""
    earlier = session.scalars(
        select(ConversationMove.id).where(
            ConversationMove.workspace_id == row.workspace_id,
            ConversationMove.provider == row.provider,
            ConversationMove.external_id == row.external_id,
            or_(ConversationMove.source_id == device.id, ConversationMove.target_id == device.id),
        )
    ).all()
    refs = {f"{mark}{number}" for number in earlier for mark in ("", UNDO)}
    if devices.still_to_do(session, device.id, Kind.CONVERSATION_AWAY, refs):
        raise Conflict.because(reason("conversation_settling", name=device.label))


def _require_theirs(
    session: Session, ctx: WorkspaceContext, row: Conversation, source: Device, target: Device
) -> None:
    """It goes to a computer of one's own only: it lies in the tool's own folder there, for its owner to
    read. And who may use a colleague's computer does not take along what somebody else led there."""
    if not devices.belongs_to(target, ctx.user):
        raise Forbidden.because(reason("conversation_not_your_computer", name=target.label))
    if devices.belongs_to(source, ctx.user):
        return
    account = session.get(Account, row.account_id) if row.account_id is not None else None
    run = history.last_run(session, source.id, row.external_id)
    own = account is not None and account.owner_id == ctx.user.id
    if not own and (run is None or run.started_by != ctx.user.id):
        raise Forbidden.because(reason("conversation_not_yours"))


# ------------------------------------------------------------------ going on, with every answer


@dataclass(slots=True)
class _Way:
    """A move that goes on, and what it is about as it is now."""

    move: ConversationMove
    row: Conversation | None
    source: Device | None
    """``None``: disconnected."""
    target: Device | None


def _take(session: Session, ref: str | None) -> _Way | None:
    """The move with this number, unless it is over. All of it is held until the transaction ends, in the
    order in which everybody takes it: the computers, the account, then what hangs on them."""
    try:
        seen = session.get(ConversationMove, uuid.UUID(ref)) if ref else None
    except ValueError:
        return None
    if seen is None or seen.state != "running":
        return None
    number, conversation_id = seen.id, seen.conversation_id
    ends = [seen.source_id, seen.target_id]
    there = {n: devices.hold(session, n) for n in sorted(n for n in ends if n is not None)}
    accounts.hold(session, seen.account_id)
    row = hold_row(session, Conversation, conversation_id) if conversation_id is not None else None
    move = hold_row(session, ConversationMove, number)
    if move is None or move.state != "running":
        return None
    source, target = (there.get(n) if n is not None else None for n in ends)
    return _Way(move, row, _connected(source), _connected(target))


def _connected(device: Device | None) -> Device | None:
    return device if device is not None and device.leaving_at is None else None


@devices.on_result(Kind.CONVERSATION_EXPECT)
def _expected(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    way = _take(session, ref)
    if way is None or way.move.step != EXPECT:
        return

    def pack() -> None:
        way.move.folder = str(result["working_dir"])[:1024]
        _ask(session, way.move, way.source, {"public_key": result["public_key"]})

    if (why := _why(result)) is None:
        _begins(way.move, PACK)
        why = _try(session, pack)
    if why is not None:
        _give_up(session, way, why)


@devices.on_result(Kind.CONVERSATION_PACK)
def _packed(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    way = _take(session, ref)
    if way is None or way.move.step != PACK:
        return

    def place() -> None:
        _require_still(session, way)
        what = {"working_dir": way.move.folder, "sealed": result["sealed"]}
        _ask(session, way.move, way.target, what)

    if (why := _why(result)) is None:
        _begins(way.move, PLACE)
        why = _try(session, place)
    if why is not None:
        _give_up(session, way, why)


@devices.on_result(Kind.CONVERSATION_PLACE)
def _placed(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    way = _take(session, ref)
    if way is None or way.move.step != PLACE:
        return
    why = _why(result)
    may_be_there = why is None or why.code in NOT_KNOWN
    if why is None:
        _begins(way.move, AWAY)
        why = _try(session, lambda: _hand_over(session, way))
    if why is not None:
        if may_be_there:
            _take_back(session, way)
        _give_up(session, way, why)
    elif way.source is None or not devices.is_online(way.source, utcnow()):
        _arrive(session, way)  # it does its part when it is back


@devices.on_result(Kind.CONVERSATION_AWAY)
def _away(session: Session, device: Device, ref: str | None, result: dict[str, Any]) -> None:
    way = _take(session, ref)
    if result.get("ok"):  # its last list may still have had it
        session.execute(
            delete(Conversation).where(
                Conversation.device_id == device.id,
                Conversation.provider == str(result.get("provider")),
                Conversation.external_id == str(result.get("conversation")),
            )
        )
    if way is None or way.move.step != AWAY:
        return
    why = _why(result)
    if why is None:
        _arrive(session, way)
        return
    # Somebody has gone on with it there meanwhile: then the other one puts it away, and all is as it was.
    if way.row is not None and way.source is not None:
        _now_at(session, way.row, way.source.id, **_as_before(session, way.move))
    _take_back(session, way)
    _give_up(session, way, why)


@devices.leaving.on_let_go
def _disconnected(session: Session, device: Device) -> None:
    """One of the two computers is taken off the list. It answers nothing any more but what it has to do
    before it goes."""
    going = select(ConversationMove.id).where(
        ConversationMove.state == "running",
        or_(ConversationMove.source_id == device.id, ConversationMove.target_id == device.id),
    )
    for number in session.scalars(going.order_by(ConversationMove.id)).all():
        way = _take(session, str(number))
        if way is None:
            continue
        if way.move.step == AWAY:  # it is there, and the first computer sets its own aside before it goes
            way.target = None if device.id == way.move.target_id else way.target
            _arrive(session, way)
            continue
        if way.move.step == PLACE:
            _take_back(session, way)
        _give_up(session, way, reason("conversation_computer_gone", name=device.label))


def look_after(session: Session, now: datetime) -> None:
    """What no answer moves on, and what is over for good."""
    late = [ConversationMove.step == name for name in PATIENCE]
    since = [ConversationMove.step_at < now - long for long in PATIENCE.values()]
    query = select(ConversationMove.id).where(
        ConversationMove.state == "running", or_(*(a & b for a, b in zip(late, since, strict=True)))
    )
    for number in session.scalars(query.order_by(ConversationMove.id)).all():
        way = _take(session, str(number))
        if way is None or now - way.move.step_at <= PATIENCE[way.move.step]:
            continue
        if way.move.step == AWAY:
            _arrive(session, way)
            continue
        asked = way.source if way.move.step == PACK else way.target
        if way.move.step == PLACE:
            _take_back(session, way)
        _give_up(session, way, reason("device_silent", name=asked.label if asked else way.move.target_name))
    for old in session.scalars(select(ConversationMove).where(ConversationMove.ended_at < now - KEPT)).all():
        session.delete(old)


# ------------------------------------------------------------------ the parts of it


def _try(session: Session, work: Callable[[], None]) -> Reason | None:
    """Do it, or say why not and leave everything as it was before. Somebody else at the same moment is no
    reason: then all of it is done once more (``step_again``)."""
    try:
        with session.begin_nested():
            work()
    except DBAPIError:
        raise
    except Exception as exc:
        return describe(exc)[0]
    return None


def _why(result: dict[str, Any]) -> Reason | None:
    """In the words of the computer, or of the server when it never answered. ``None``: it is done."""
    if result.get("reason"):
        try:
            return Reason.model_validate(result["reason"])
        except ValidationError:
            return reason("computer_error")
    return reason("computer_error") if result.get("ok") is False else None


def _about(move: ConversationMove) -> dict[str, Any]:
    return {"provider": move.provider, "conversation": move.external_id}


KINDS = {
    EXPECT: Kind.CONVERSATION_EXPECT,
    PACK: Kind.CONVERSATION_PACK,
    PLACE: Kind.CONVERSATION_PLACE,
}


def _begins(move: ConversationMove, name: str) -> None:
    _tell_step(move, "ok")
    move.step, move.step_at = name, utcnow()
    _tell_step(move, "started")


def _ask(session: Session, move: ConversationMove, device: Device | None, what: dict[str, Any]) -> None:
    """For the step that has begun. A computer that is away now is not waited for."""
    if device is None:
        raise NotFound("这台电脑不存在", code="device_gone")
    devices.require_online(session, device.id)
    payload = _about(move) | {"number": str(move.id)} | what
    _send(session, move, device, KINDS[move.step], payload, str(move.id))


def _send(
    session: Session, move: ConversationMove, device: Device, kind: Kind, what: dict[str, Any], ref: str
) -> None:
    devices.send(session, device.id, kind, what, ref, by=move.started_by, trace_id=move.trace_id)


def _require_still(session: Session, way: _Way) -> None:
    """Packing takes a while, and rights may have ended in it, or the account may be gone."""
    move, ctx = way.move, _whose(session, way.move)
    if move.conversation_id is None or way.source is None or way.target is None:
        raise NotFound("这个对话不存在", code="conversation_not_found")
    row = history.get(session, ctx, move.conversation_id)
    source, target = (devices.require_run(session, ctx, d.id) for d in (way.source, way.target))
    _require_theirs(session, ctx, row, source, target)
    starting.check_account_on(session, ctx, move.provider, target.id, move.account_id)


def _whose(session: Session, move: ConversationMove) -> WorkspaceContext:
    """Whoever began it, with what they may do now."""
    ctx = workspace.member_context(session, move.workspace_id, move.started_by)
    if ctx is None or "instances.use" not in workspace.held_by(session, move.workspace_id, ctx.user.id):
        raise workspace.PermissionDenied("你在这个工作区的角色不能做这件事")
    return ctx


def _hand_over(session: Session, way: _Way) -> None:
    """Both computers have it now. From here on it is the other one's, and the first one puts its own away."""
    move, row = way.move, way.row
    if row is None or way.source is None or way.target is None:
        raise NotFound("这个对话不存在", code="conversation_not_found")
    move.before = {
        "project": row.project,
        "instance_id": str(row.instance_id) if row.instance_id else None,
        "account_id": str(row.account_id) if row.account_id else None,
    }
    account_id = move.account_id if row.account_id is not None else None  # without one it stays without
    _now_at(session, row, way.target.id, project=move.folder, instance_id=None, account_id=account_id)
    _send(session, move, way.source, Kind.CONVERSATION_AWAY, _about(move), str(move.id))


def _as_before(session: Session, move: ConversationMove) -> dict[str, Any]:
    before = move.before or {}
    window, account = before.get("instance_id"), before.get("account_id")
    return {
        "project": before.get("project") or "",
        "instance_id": uuid.UUID(window) if window and session.get(Instance, uuid.UUID(window)) else None,
        "account_id": uuid.UUID(account) if account else None,
    }


def _now_at(
    session: Session,
    row: Conversation,
    device_id: uuid.UUID,
    *,
    project: str,
    instance_id: uuid.UUID | None,
    account_id: uuid.UUID | None,
) -> None:
    """The computer may have told us of it in its own list by now: then that row makes way for this one."""
    if account_id is not None and session.get(Account, account_id) is None:
        account_id = None
    for attempt in (1, 2, 3):
        try:
            with session.begin_nested():
                listed = delete(Conversation).where(
                    Conversation.device_id == device_id,
                    Conversation.provider == row.provider,
                    Conversation.external_id == row.external_id,
                    Conversation.id != row.id,
                )
                session.execute(listed)
                row.device_id, row.project = device_id, project
                row.instance_id, row.account_id = instance_id, account_id
                session.flush()
            return
        except IntegrityError:
            if attempt == 3:
                raise


def _take_back(session: Session, way: _Way) -> None:
    """The other computer sets its copy aside again, now or when it is back, also one that is still on its
    way. The first one has its own still."""
    if way.target is None:
        return
    what = _about(way.move) | {"number": str(way.move.id)}
    try:
        _send(session, way.move, way.target, Kind.CONVERSATION_AWAY, what, f"{UNDO}{way.move.id}")
    except AppError:  # what went wrong before is what the person has to hear
        log.exception("computer %s may have a copy of a conversation", way.target.id)


def _arrive(session: Session, way: _Way) -> None:
    """It is there, and that stands whatever becomes of the window."""
    move = way.move
    ctx = workspace.member_context(session, move.workspace_id, move.started_by)
    audit.record(
        session, ctx, "conversation.moved", workspace_id=move.workspace_id, target_type="device",
        target_id=move.target_id, target_label=way.target.label if way.target else move.target_name,
        details={"tool": starting.tool_name(move.provider), "from": way.source.label if way.source else ""},
    )  # fmt: skip
    _tell_step(move, "ok")
    move.state, move.ended_at = "done", utcnow()
    session.flush()
    move.reason = _try(session, lambda: _open_there(session, way))
    if move.reason is None:
        _tell_end(move)


def _open_there(session: Session, way: _Way) -> None:
    move, said = way.move, _name(way.move)
    with trace(
        said.code, said.text, params=said.params, area="instance", workspace_id=move.workspace_id,
        refs=_refs(move), trace_id=move.trace_id, lasting=True,
    ) as t:  # fmt: skip
        t.step("open_there", "在那台电脑上打开")
        ctx = _whose(session, move)
        if way.row is None or way.target is None:
            raise NotFound("这个对话不存在", code="conversation_not_found")
        window = history.new_window(session, ctx, way.row, ResumeIn(account_id=move.account_id))
        actions.start(session, ctx, window.id, resume=move.external_id, account_id=move.account_id)
        move.instance_id = window.id


def _give_up(session: Session, way: _Way, why: Reason) -> None:
    move = way.move
    move.state, move.reason, move.ended_at = "failed", why, utcnow()
    _tell_step(move, "failed", why)
    _tell_end(move, why)
    session.flush()


# ------------------------------------------------------------------ what the log is told


def _name(move: ConversationMove) -> Reason:
    # Not its title: that is mostly the first thing somebody asked, and the log has no conversations.
    return reason("conversation.move", tool=starting.tool_name(move.provider), to=move.target_name)


def _refs(move: ConversationMove) -> dict[str, uuid.UUID | str | None]:
    return {"device_id": move.target_id, "account_id": move.account_id}


def _tell_step(move: ConversationMove, state: LogState, why: Reason | None = None) -> None:
    took = None if state == "started" else round((utcnow() - move.step_at).total_seconds() * 1000)
    event(
        "conversation.move", _texts[move.step], step=move.step, state=state, reason=why, duration_ms=took,
        level="error" if why else "info", area="instance", workspace_id=move.workspace_id, refs=_refs(move),
        trace_id=move.trace_id,
    )  # fmt: skip


def _tell_end(move: ConversationMove, why: Reason | None = None) -> None:
    said = _name(move)
    event(
        said.code, said.text, params=said.params, state="failed" if why else "ok", reason=why,
        level="error" if why else "info", area="instance", workspace_id=move.workspace_id, refs=_refs(move),
        duration_ms=round((utcnow() - move.started_at).total_seconds() * 1000), trace_id=move.trace_id,
    )  # fmt: skip
