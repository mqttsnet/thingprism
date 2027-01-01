"""Using a reset of an account's quota (``resetting`` tells of them): somebody presses, and has said yes.

It cannot be undone, and the answer may get lost. So the attempt has a number, which is written down before
the computer hears of it. As long as nobody knows how it ended, another press is the same attempt with the
same number, and the vendor does not take a second one for it. Only a clear answer lets the next one begin.

``start`` is called by one route and nothing else: no rule, pool, clock, notification or tool of an AI.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import hold_row, utcnow
from thingprism.core.errors import Conflict, Forbidden
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, trace
from thingprism.integrations.providers.base import QuotaReading, ResetOutcome
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace.service import WorkspaceContext

from . import quota, resetting, service
from .models import Account, QuotaState, ResetUse
from .schemas import ResetUseOut

REF = "reset:"

register_reasons(
    {
        "reset_done": ("额度已经恢复", "The quota is back"),
        "reset_done_before": (
            "额度已经恢复。前面那一下就成功了，没有多用",
            "The quota is back. The earlier try had worked, and no second one was used",
        ),
        "reset_nothing": (
            "现在没有可以恢复的额度，没有用掉",
            "There is no limit to fill up right now; it was not used",
        ),
        "reset_none_left": ("官方说已经没有可用的重置了", "The vendor says there is no reset left"),
        "reset_none": ("没有可用的重置", "There is no reset to use"),
        "reset_not_yours": ("只有账号的主人能用它的重置", "Only the owner of the account can use its reset"),
        "reset_seat": (
            "这是团队给的席位，重置要问管理员",
            "This seat belongs to the team; ask an administrator about its reset",
        ),
        "reset_computer_old": (
            "那台电脑上的 ThingPrism 还不会用重置，没有用掉。先更新它，或者去官网用",
            "ThingPrism on that computer cannot use a reset yet, and did not. Update it, or use it on the "
            "official site",
        ),
    }
)

OUTCOMES: dict[str, tuple[str, str]] = {
    ResetOutcome.DONE: ("done", "reset_done"),
    ResetOutcome.BEFORE: ("done", "reset_done_before"),
    ResetOutcome.NOTHING: ("failed", "reset_nothing"),
    ResetOutcome.NONE_LEFT: ("failed", "reset_none_left"),
}


def start(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, box: SecretBox) -> ResetUseOut:
    """Have the account's computer use one. Pressed twice, it is one; not knowing how the last one ended, it
    is that one again."""
    row = service.get(session, ctx, account_id)
    _require_owner(session, ctx, row)
    found = service.provider(row.provider)
    if "use_reset" not in found.supports or row.device_id is None:
        raise Conflict.because(reason("reset_not_offered", tool=found.descriptor.name))
    devices.require_run(session, ctx, row.device_id)
    now = utcnow()
    hold_row(session, Account, row.id)  # of two presses at the same moment the second sees the first
    use = session.get(ResetUse, row.id, populate_existing=True)
    state = resetting.state_of(use, now)
    if use is not None and state == "running":
        return ResetUseOut(state="running", message=None, asked_at=use.asked_at)
    again = use is not None and state == "unsure"
    if not again and quota.resets_left(session.get(QuotaState, row.id), now) is None:
        raise Conflict.because(reason("reset_none"))
    computer = devices.require_online(session, row.device_id)
    spec = service.tool_spec(session, box, row.id)  # refuses while its proxy is down
    with trace(
        "account.reset_used",
        f"用一次「{row.name}」的额度重置",
        params={"name": row.name},
        workspace_id=row.workspace_id,
        refs={"account_id": row.id, "device_id": row.device_id, "proxy_id": row.proxy_id},
        lasting=True,
    ) as t:
        if use is None:
            use = ResetUse(account_id=row.id, workspace_id=row.workspace_id)
            session.add(use)
        if not again:
            use.attempt = str(uuid.uuid4())
        use.state, use.message, use.ended_at = "running", None, None
        use.asked_by, use.asked_at, use.trace_id = ctx.user.id, now, t.id
        session.flush()
        t.step("device", "交给这台电脑上的官方程序", device=computer.name, again=again)
        payload = spec.model_dump(mode="json") | {"reset": use.attempt}
        devices.send(session, row.device_id, "quota", payload, REF + use.attempt, by=ctx.user.id)
    audit.record(
        session,
        ctx,
        "account.reset_used",
        workspace_id=row.workspace_id,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
        proxy_id=row.proxy_id,
        details={"provider": row.provider, "attempt": use.attempt, "again": again},
        private_to=row.owner_id,
    )
    return ResetUseOut(state="running", message=None, asked_at=now)


def _require_owner(session: Session, ctx: WorkspaceContext, row: Account) -> None:
    if row.owner_id is None or row.owner_id != ctx.user.id:
        raise Forbidden.because(reason("reset_not_yours"))
    if sharing.is_seat(session, row.id):
        raise Forbidden.because(reason("reset_seat"))


def told(session: Session, ref: str, result: dict[str, Any]) -> None:
    """What the computer says. An answer that comes after all ends what nobody knew."""
    use = session.scalar(select(ResetUse).where(ResetUse.attempt == ref.removeprefix(REF)))
    if use is None or use.state not in ("running", "unsure"):
        return
    row = session.get(Account, use.account_id)
    if row is None:
        return
    state, why = _ending(session, ref, result)
    use.state, use.message = state, why
    use.ended_at = None if state == "unsure" else utcnow()
    session.flush()
    event(
        "account.reset_over",
        f"「{row.name}」的额度重置有结果了",
        params={"name": row.name},
        reason=why,
        state="ok" if state == "done" else "failed",
        level="info" if state == "done" else "warn",
        workspace_id=row.workspace_id,
        trace_id=use.trace_id,
        refs={"account_id": row.id, "device_id": row.device_id},
    )
    if state == "done":
        service.wake_cooldown(session, row.id)  # it rested because nothing was left
    if result.get("reading"):
        service.record_quota(session, row.id, QuotaReading.model_validate(result["reading"]))
    if state != "unsure":
        service.read_soon(session, row.id)


def _ending(session: Session, ref: str, result: dict[str, Any]) -> tuple[str, Reason]:
    said = result.get("reset")
    if isinstance(said, dict):
        outcome, why = OUTCOMES.get(str(said.get("state"))), said.get("reason")
        if outcome is not None:
            return outcome[0], reason(outcome[1])
        known = Reason.model_validate(why) if why else reason("reset_unsure")
        return ("failed" if said.get("state") == "not_used" else "unsure"), known
    if "windows" in result and result.get("source") != "device":
        return "failed", reason("reset_computer_old")  # it has only read the quota
    if not devices.was_handed_over(session, ref) and result.get("reason"):
        return "failed", Reason.model_validate(result["reason"])  # it never heard of it
    return "unsure", reason("reset_unsure")
