"""Going on with a conversation on another computer. The steps are in ``runner/carrying.py``.

The server asks one computer after the other and passes sealed bytes on. They are not for it: it has no key
to them, and writes them nowhere but into the command that carries them, sealed once more, until that is
done. It does hand on the key of the computer they go to, so this holds for a server that is honest. Whoever
connects to somebody else's server trusts it with that, and the page says so.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.errors import AppError, BadGateway, Conflict, Forbidden
from thingprism.core.trace import trace
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts.service import Account
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import actions, history, starting
from .models import Conversation
from .reasons import reason
from .schemas import MoveIn, ResumeIn

CARRY_SECONDS = 240.0
"""A long conversation is some ten megabytes, and the way may be slow."""


def move(session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID, data: MoveIn) -> uuid.UUID:
    """Take it to the other computer and open it there. Returns the window. Whatever goes wrong on the
    way, the conversation is still where it was."""
    row = history.get(session, ctx, conversation_id)
    source = devices.require_run(session, ctx, row.device_id)
    target = devices.require_run(session, ctx, data.device_id)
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
    with history.being_moved(row.id):
        return _move(session, ctx, _Journey(row, source, target, tool, account_id, data.working_dir))


@dataclass(slots=True)
class _Journey:
    row: Conversation
    source: Device
    target: Device
    tool: str
    account_id: uuid.UUID
    folder: str


def _move(session: Session, ctx: WorkspaceContext, way: _Journey) -> uuid.UUID:
    row, source, target = way.row, way.source, way.target
    about: dict[str, Any] = {"provider": row.provider, "conversation": row.external_id}
    number = {"number": str(uuid.uuid4())}
    # Not its title: that is mostly the first thing somebody asked, and the log has no conversations.
    said = reason("conversation.move", tool=way.tool, to=target.label)
    with trace(
        said.code, said.text, params=said.params,
        area="instance", workspace_id=ctx.workspace_id,
        refs={"device_id": target.id, "account_id": way.account_id},
    ) as t:  # fmt: skip
        t.step("expect", "看看那台电脑能不能接着做")
        there = devices.ask(
            session,
            target.id,
            Kind.CONVERSATION_EXPECT,
            about | number | {"working_dir": way.folder},
            by=ctx.user.id,
        )
        way.folder = str(there["working_dir"])
        t.step("pack", "把对话加密打包")
        packed = devices.ask(
            session, source.id, Kind.CONVERSATION_PACK, about | number | {"public_key": there["public_key"]},
            by=ctx.user.id, seconds=CARRY_SECONDS,
        )  # fmt: skip
        t.step("place", "传到那台电脑")
        _require_still(session, ctx, way)
        devices.ask(
            session, target.id, Kind.CONVERSATION_PLACE,
            about | number | {"working_dir": way.folder, "sealed": packed["sealed"]},
            by=ctx.user.id, seconds=CARRY_SECONDS,
        )  # fmt: skip
        t.step("away", "原来的电脑上收起这个对话")
        _hand_over(session, ctx, way, about)
        audit.record(
            session, ctx, "conversation.moved", target_type="device", target_id=target.id,
            target_label=target.label, details={"tool": way.tool, "from": source.label},
        )  # fmt: skip
        # It has arrived, and that stands whatever becomes of the window.
        session.commit()
        t.step("open_there", "在那台电脑上打开")
        window = history.new_window(session, ctx, row, ResumeIn(account_id=way.account_id))
        actions.start(session, ctx, window.id, resume=row.external_id, account_id=way.account_id)
    return window.id


def _hand_over(session: Session, ctx: WorkspaceContext, way: _Journey, about: dict[str, Any]) -> None:
    """Both computers have it now. The first one puts its own away; when it cannot, because somebody has
    gone on with it there meanwhile, the second one does, and all is as it was."""
    row = way.row
    before = (row.device_id, row.project, row.instance_id, row.account_id)
    kept = row.account_id
    _now_at(session, row, way.target.id, way.folder, None, way.account_id if kept is not None else None)
    try:
        devices.ask(session, way.source.id, Kind.CONVERSATION_AWAY, about, by=ctx.user.id)
    except BadGateway:
        return  # it does not answer: it does so when it is back (``devices.MUST_HAPPEN``)
    except AppError:
        _now_at(session, row, *before)
        devices.send(session, way.target.id, Kind.CONVERSATION_AWAY, about, None, by=ctx.user.id)
        session.commit()
        raise


def _now_at(
    session: Session,
    row: Conversation,
    device_id: uuid.UUID,
    project: str,
    instance_id: uuid.UUID | None,
    account_id: uuid.UUID | None,
) -> None:
    """The computer may have told us of it in its own list by now: then that row makes way for this one."""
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


def _require_still(session: Session, ctx: WorkspaceContext, way: _Journey) -> None:
    """Packing takes a while, and rights may have ended in it."""
    roles = workspace.member_ids(session, ctx.workspace_id, minimum=Role.MEMBER)
    if ctx.user.id not in roles:
        raise workspace.PermissionDenied("你在这个工作区的角色不能做这件事")
    for computer in (way.source, way.target):
        session.refresh(computer)
        devices.require_run(session, ctx, computer.id)
    _require_theirs(session, ctx, way.row, way.source, way.target)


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


@devices.on_result(Kind.CONVERSATION_AWAY)
def _away(session: Session, device: Device, _ref: str | None, result: dict[str, Any]) -> None:
    """Its last list may still have had it."""
    if result.get("ok"):
        session.execute(
            delete(Conversation).where(
                Conversation.device_id == device.id,
                Conversation.provider == str(result.get("provider")),
                Conversation.external_id == str(result.get("conversation")),
            )
        )
