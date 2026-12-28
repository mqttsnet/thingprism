"""Going on with a conversation on another computer. The steps are in ``runner/carrying.py``.

The server asks one computer after the other and passes sealed bytes on. They are not for it: it has no key
to them, and writes them nowhere but into the command that carries them, sealed once more, until that is
done. It does hand on the key of the computer they go to, so this holds for a server that is honest. Whoever
connects to somebody else's server trusts it with that, and the page says so.
"""

import uuid
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from thingprism.core.errors import Conflict, Forbidden
from thingprism.core.trace import trace
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts.service import Account
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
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
        raise Conflict.because(reason("no_account_there", tool=tool, name=target.name))
    about: dict[str, Any] = {"provider": row.provider, "conversation": row.external_id}
    number = {"number": str(uuid.uuid4())}
    title = row.title or tool
    with trace(
        "conversation.move", f"把对话「{title}」移到「{target.name}」",
        params={"name": title, "to": target.name},
        area="instance", workspace_id=ctx.workspace_id,
        refs={"device_id": target.id, "account_id": account_id},
    ) as t:  # fmt: skip
        t.step("expect", "看看那台电脑能不能接着做")
        there = devices.ask(
            session,
            target.id,
            Kind.CONVERSATION_EXPECT,
            about | number | {"working_dir": data.working_dir},
            by=ctx.user.id,
        )
        t.step("pack", "把对话加密打包")
        packed = devices.ask(
            session, source.id, Kind.CONVERSATION_PACK, about | number | {"public_key": there["public_key"]},
            by=ctx.user.id, seconds=CARRY_SECONDS,
        )  # fmt: skip
        t.step("place", "传到那台电脑")
        folder = str(there["working_dir"])
        devices.ask(
            session, target.id, Kind.CONVERSATION_PLACE,
            about | number | {"working_dir": folder, "sealed": packed["sealed"]},
            by=ctx.user.id, seconds=CARRY_SECONDS,
        )  # fmt: skip
        t.step("away", "原来的电脑上收起这个对话")
        devices.send(session, source.id, Kind.CONVERSATION_AWAY, about, None, by=ctx.user.id)
        session.refresh(row)
        row.device_id, row.project, row.instance_id = target.id, folder, None
        if row.account_id is not None:  # else it is theirs without one, and stays so
            row.account_id = account_id
        audit.record(
            session, ctx, "conversation.moved", target_type="device", target_id=target.id,
            target_label=target.name, details={"tool": tool, "from": source.name},
        )  # fmt: skip
        session.flush()
        t.step("open_there", "在那台电脑上打开")
        window = history.new_window(session, ctx, row, ResumeIn(account_id=account_id))
        actions.start(session, ctx, window.id, resume=row.external_id, account_id=account_id)
    return window.id


def _require_theirs(
    session: Session, ctx: WorkspaceContext, row: Conversation, source: Device, target: Device
) -> None:
    """It goes to a computer of one's own only: it lies in the tool's own folder there, for its owner to
    read. And who may use a colleague's computer does not take along what somebody else led there."""
    if not devices.belongs_to(target, ctx.user):
        raise Forbidden.because(reason("conversation_not_your_computer", name=target.name))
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
