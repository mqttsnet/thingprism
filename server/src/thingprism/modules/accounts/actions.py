"""Actions only one provider has (``Provider.actions``). This is a counter window: it finds the action,
passes it on and tells how it went. What an action does is nobody's business here."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import BadGateway, Conflict, NotFound
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, trace
from thingprism.integrations.providers.base import ActionContext, ActionResult
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.service import WorkspaceContext

from . import service
from .models import Account
from .schemas import ActionOut, ActionRun

register_reasons({"action_failed": "没有做成，请看日志", "action_sent": "已交给那台电脑，完成后日志里会显示"})


def offered(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> list[ActionOut]:
    found = service.provider(service.get(session, ctx, account_id).provider)
    return [ActionOut(name=a.name, label=a.label, risk=a.risk) for a in found.actions]


def run(
    session: Session,
    ctx: WorkspaceContext,
    account_id: uuid.UUID,
    name: str,
    arguments: dict[str, Any],
    box: SecretBox,
) -> ActionRun:
    row = service.get(session, ctx, account_id)
    service.require_change(ctx, row)
    found = service.provider(row.provider)
    action = found.action(name)
    if action is None:
        raise NotFound("没有这个操作", code="action_not_found")
    options = found.options_model.model_validate(row.options) if found.options_model else None
    refs = {"account_id": row.id, "device_id": row.device_id}
    with trace("account.action", "账号操作", workspace_id=row.workspace_id, refs=refs, lasting=True) as t:
        t.note(action.label)
        audit.record(
            session,
            ctx,
            "account.action_run",
            target_type="account",
            target_id=row.id,
            target_label=row.name,
            account_id=row.id,
            details={"action": name},
        )
        if action.where == "server":
            result = action.run(ActionContext(options=options))
            why = _finish(row, t.id, result)
            if why is not None:
                raise BadGateway.because(why)
            return ActionRun(state="done", message=None, result=result.data or {}, trace_id=t.id)
        if row.device_id is None:
            raise Conflict("这个账号没有登录在任何电脑上", code="account_on_no_computer")
        devices.require_use(session, row.device_id, ctx.user.id, "run")
        spec = service.tool_spec(session, box, row.id).model_dump(mode="json")
        payload = {**spec, "name": name, "arguments": arguments}
        devices.send(session, row.device_id, "action", payload, str(row.id), by=ctx.user.id)
        return ActionRun(state="running", message=reason("action_sent"), result={}, trace_id=t.id)


@devices.on_result("action")
def _result(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    row = session.get(Account, uuid.UUID(ref)) if ref else None
    if row is not None:
        _finish(row, None, ActionResult.model_validate(result))


def _finish(row: Account, trace_id: str | None, result: ActionResult) -> Reason | None:
    """Tell the end of the action. Without ``trace_id`` it is the one the device's report belongs to."""
    why = None if result.ok else result.reason or reason("action_failed")
    event(
        "account.action",
        result.message or "账号操作",
        reason=why,
        level="error" if why else "info",
        state="failed" if why else "ok",
        workspace_id=row.workspace_id,
        trace_id=trace_id,
        refs={"account_id": row.id, "device_id": row.device_id},
        detail=result.data,
    )
    return why
