"""Opening and closing windows and moving them to another account.

The server decides and writes down; the computer acts. An action sets the state at once
(``launching``, ``switching``, ``stopping``) and sends a command; ``results.py`` takes the answer. The
account of a window changes only when the new one has really opened, so a switch that fails leaves
the binding as it was. Every action raises ``revision``: of two at the same time the second is
refused.
"""

import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, Forbidden
from thingprism.core.invocation import ViaKind, current_via
from thingprism.core.schemas import Reason
from thingprism.core.trace import Trace, current_trace_id, trace
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind, SwitchSpec

from . import owning, serving, starting, telling, watching, windows
from .models import Instance, InstanceRun
from .reasons import reason
from .schemas import InstanceUpdate, SwitchIn, Switching
from .serving import Used

OPEN = ("running", "waiting")
_box: SecretBox | None = None


def configure(*, box: SecretBox) -> None:
    """Called once at start. A pool may move a window without anybody asking, so the box has to be here
    and not only in a request."""
    global _box
    _box = box


def _secrets() -> SecretBox:
    if _box is None:
        raise RuntimeError("instances.service.configure(box=…) was not called")
    return _box


def _reachable(session: Session, row: Instance) -> uuid.UUID:
    """Its computer, which stays connected until the command to it is written down."""
    device = devices.hold(session, row.device_id) if row.device_id is not None else None
    if device is None or device.leaving_at is not None:
        raise Conflict.because(reason("window_no_device"))
    return devices.require_online(session, device.id).id


def _keep(session: Session, row: Instance, account: accounts.Account | None) -> None:
    """Nobody removes the account before the command is on its way, nor those the window has now. If somebody
    just has, nothing is started."""
    account_id = account.id if account is not None else None
    if not accounts.hold(session, account_id, row.account_id, row.active_account_id):
        raise Conflict.because(reason("changed_meanwhile"))


def _claim(session: Session, row: Instance, allowed: tuple[str, ...], state: str, refusal: Reason) -> None:
    """Move to ``state`` if the window is in one of ``allowed`` and nobody else was faster."""
    if row.state not in allowed:
        raise Conflict.because(refusal)
    seen, was = row.revision, telling.before(row)
    changed = session.scalars(
        update(Instance)
        .where(Instance.id == row.id, Instance.revision == seen, Instance.state.in_(allowed))
        .values(
            revision=seen + 1,
            state=state,
            state_since=utcnow(),
            state_reason=None,
            trace_id=current_trace_id(),
        )
        .returning(Instance.id)
    ).all()
    if not changed:
        raise Conflict.because(reason("window_busy"))
    session.refresh(row)
    watching.tell(session, row)
    telling.changed(session, row, was)


def _act(session: Session, row: Instance, name: str, do: Callable[[Trace], None]) -> None:
    """One action, one trace: it goes on on the computer and ends in ``results.py``."""
    refs = {"instance_id": row.id, "device_id": row.device_id, "account_id": row.active_account_id}
    said = reason(name, name=owning.name_for_all(session, row))
    with trace(
        said.code, said.text, params=said.params, workspace_id=row.workspace_id, refs=refs, lasting=True
    ) as t:
        do(t)
    session.flush()


def start(
    session: Session,
    ctx: WorkspaceContext,
    instance_id: uuid.UUID,
    *,
    resume: str | None = None,
    account_id: uuid.UUID | None = None,
    terminal: str | None = None,
) -> None:
    """Open the window; it is ``launching`` until the computer answers. ``terminal``: this time in this one,
    whatever is set for it."""
    row = windows.mine(session, ctx, instance_id)

    def begin(t: Trace) -> None:
        device_id = _reachable(session, row)
        if (via := current_via()) is not None and via.kind is ViaKind.TERMINAL:
            t.step("terminal", "在这台电脑的终端里要求打开")
        starting.check_args(session, ctx, row.provider, row.device_id, row.args)
        t.step("account", "选账号，看它能不能用")
        if account_id is not None:
            used = Used(starting.check_account(session, ctx, row, account_id))
        else:
            used = starting.choose(session, ctx, row, utcnow())
        _keep(session, row, used.account)
        t.refer(account_id=used.account.id if used.account is not None else None)
        run_id = uuid.uuid4()
        spec = starting.spec(
            session, _secrets(), row, used, run_id, ctx=ctx, person=ctx.user.id, resume=resume
        )
        if terminal is not None:
            spec = spec.model_copy(update={"terminal": terminal})
        _claim(session, row, windows.AT_REST, "launching", reason("window_already_open"))
        row.run_id, row.verified, row.last_used_at = run_id, False, utcnow()
        session.add(
            InstanceRun(
                id=run_id,
                workspace_id=row.workspace_id,
                instance_id=row.id,
                account_id=used.account.id if used.account is not None else None,
                service=_written(used),
                conversation_id=resume,
                started_by=ctx.user.id,
            )
        )
        t.step("send", "交给电脑去做")
        devices.send(
            session, device_id, Kind.LAUNCH, spec.model_dump(mode="json"), str(run_id), by=ctx.user.id
        )

    _act(session, row, "instance.start", begin)
    windows.record(session, ctx, "instance.started", row)


def stop(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> None:
    row = windows.mine(session, ctx, instance_id, to_close=True)
    stop_row(session, row)
    windows.record(session, ctx, "instance.stopped", row)


def stop_row(session: Session, row: Instance) -> None:
    def begin(_t: Trace) -> None:
        device_id = _reachable(session, row)
        _claim(session, row, (*OPEN, "unknown"), "stopping", reason("window_not_running"))
        devices.send(session, device_id, Kind.STOP, {"instance_id": str(row.id)}, str(row.run_id))

    _act(session, row, "instance.stop", begin)


def stop_all(session: Session, ctx: WorkspaceContext) -> int:
    """Every open window this member may close; other people's and the ones that cannot be reached stay."""
    usable = devices.usable_by(session, ctx)
    rows = session.scalars(
        select(Instance).where(Instance.workspace_id == ctx.workspace_id, Instance.state.in_(OPEN))
    ).all()
    count = 0
    for row in rows:
        if row.device_id is None or row.device_id not in usable:
            continue
        try:
            windows.mine(session, ctx, row.id)
            stop_row(session, row)
        except (Conflict, Forbidden):
            continue
        windows.record(session, ctx, "instance.stopped", row)
        count += 1
    return count


def _written(used: Used) -> dict[str, Any] | None:
    return used.service.model_dump(mode="json") if used.service is not None else None


def switch(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID, data: SwitchIn) -> None:
    """Another account or pool. An open window goes on with it; a closed one uses it next time."""
    row = windows.mine(session, ctx, instance_id)
    binding = InstanceUpdate.model_validate(data.model_dump(exclude={"keep_conversation"}))
    if row.state in windows.AT_REST:
        windows.change(session, ctx, instance_id, binding)
        return
    target = Instance(
        workspace_id=row.workspace_id,
        provider=row.provider,
        device_id=row.device_id,
        open_mode=row.open_mode,
        account_id=data.account_id,
        pool_id=data.pool_id,
        model=data.model or None,
        small_model=data.small_model or None,
    )
    target.via = windows.check_binding(session, ctx, row.provider, data.account_id, data.pool_id, None)
    used = starting.choose(session, ctx, target, utcnow())
    now = serving.running_with(session, row)
    if now is not None and _same(now, used):  # already the right one: only the binding changes
        windows.change(session, ctx, instance_id, binding)
        return
    plan = Switching(
        account_id=used.account.id if used.account is not None else None,
        pool_id=data.pool_id,
        service=used.service,
        rebind=True,
        reason=reason("switch_by_hand"),
    )
    switch_row(session, row, plan, keep=data.keep_conversation, ctx=ctx)
    windows.record(session, ctx, "instance.switched", row)


def _same(one: Used, other: Used) -> bool:
    ids = [used.account.id if used.account is not None else None for used in (one, other)]
    return ids[0] == ids[1] and one.service == other.service


def switch_row(
    session: Session, row: Instance, plan: Switching, *, keep: bool, ctx: WorkspaceContext | None
) -> None:
    def begin(t: Trace) -> None:
        device_id = _reachable(session, row)
        old = serving.running_with(session, row)
        if old is None:
            raise Conflict.because(reason("window_not_running"))
        t.step("new_account", "确认新账号能用")
        to = _next(session, ctx, row, plan)
        _keep(session, row, to.account)
        run_id, person = uuid.uuid4(), ctx.user.id if ctx else row.created_by
        # Both with the keys there are: what is open finishes its step with its own, and may come back.
        spec = SwitchSpec(
            to=starting.spec(session, _secrets(), row, to, run_id, ctx=ctx, person=person, again=True),
            back=starting.spec(session, _secrets(), row, old, uuid.uuid4(), again=True),
            keep_conversation=keep,
        )
        _claim(session, row, OPEN, "switching", reason("window_busy"))
        row.switching = plan.model_dump(mode="json")
        session.add(
            InstanceRun(
                id=run_id,
                workspace_id=row.workspace_id,
                instance_id=row.id,
                account_id=to.account.id if to.account is not None else None,
                service=_written(to),
                started_by=ctx.user.id if ctx else row.created_by,
            )
        )
        t.step("send", "交给电脑去做")
        by = ctx.user.id if ctx else row.created_by  # a pool that switches does it for whoever opened it
        devices.send(session, device_id, Kind.SWITCH, spec.model_dump(mode="json"), str(run_id), by=by)

    _act(session, row, "instance.switch", begin)


def _next(session: Session, ctx: WorkspaceContext | None, row: Instance, plan: Switching) -> Used:
    """What it is to go on with. With a key or the gateway ``switch`` has just looked whether it works."""
    if plan.service is None:
        if plan.account_id is None:
            raise Conflict.because(reason("window_no_account"))
        return Used(starting.check_account(session, ctx, row, plan.account_id))
    if plan.account_id is None:
        return Used(None, plan.service)
    return Used(accounts.get(session, row.workspace_id, plan.account_id), plan.service)


def focus(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> None:
    row = windows.mine(session, ctx, instance_id)
    if row.state in windows.AT_REST:
        raise Conflict.because(reason("window_not_running"))
    about = {"instance_id": str(row.id)}
    devices.send(session, _reachable(session, row), Kind.FOCUS, about, str(row.run_id), by=ctx.user.id)


def verify(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> None:
    """Have the computer look once more who is signed in in the window."""
    row = windows.mine(session, ctx, instance_id)
    used = serving.running_with(session, row) if row.state in OPEN else None
    if used is None or row.run_id is None:
        raise Conflict.because(reason("window_not_running"))
    if used.service is not None:
        return  # nobody is signed in there
    spec = starting.spec(session, _secrets(), row, used, row.run_id)
    device_id = _reachable(session, row)
    devices.send(
        session, device_id, Kind.VERIFY, spec.model_dump(mode="json"), str(row.run_id), by=ctx.user.id
    )
