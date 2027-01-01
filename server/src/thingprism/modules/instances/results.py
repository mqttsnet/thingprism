"""What the computers answer, and what they tell by themselves, written into the windows.

An answer belongs to one start (``ref`` is its id). When the window has moved on since, the answer is
about the past and only closes that start; it never changes the window.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.core.trace import event
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.folders import service as folders
from thingprism.modules.pools import service as pools
from thingprism.runner.protocol import Kind, RunState

from . import counting, owning, serving, telling, watching
from .models import Instance, InstanceRun
from .reasons import reason
from .schemas import Service, Switching

SIGNED_OUT = ("sign_in_missing", "sign_in_needed")
FAILED = ("window_failed", "wrong_account", "wrong_workspace")


def _find(session: Session, ref: str | None) -> tuple[InstanceRun | None, Instance | None]:
    try:
        run = session.get(InstanceRun, uuid.UUID(ref)) if ref else None
    except ValueError:
        return None, None
    return run, session.get(Instance, run.instance_id) if run is not None else None


def _find_with_accounts(session: Session, ref: str | None) -> tuple[InstanceRun | None, Instance | None]:
    """The same for an answer that may change the accounts as well: they come before the window, as for
    whoever removes one of them."""
    run, row = _find(session, ref)
    if run is None or row is None:
        return run, row
    accounts.hold(session, run.account_id, row.account_id, row.active_account_id)
    run = session.get(InstanceRun, run.id, populate_existing=True)
    return run, session.get(Instance, row.id, populate_existing=True)


def _why(result: dict[str, Any]) -> Reason | None:
    return Reason.model_validate(result["reason"]) if result.get("reason") else None


def _end(run: InstanceRun, why: Reason | None, at: datetime | None = None, code: int | None = None) -> None:
    if run.ended_at is None:
        run.ended_at, run.end_code, run.exit_code = at or utcnow(), why.code if why else None, code


def _tell(row: Instance, what: Reason, *, failed: bool = False) -> None:
    """How the action ended, in the trace it began in."""
    refs = {"instance_id": row.id, "device_id": row.device_id, "account_id": row.active_account_id}
    event(
        what.code,
        what.text,
        params=what.params,
        area="instance",
        level="error" if failed else "info",
        state="failed" if failed else "ok",
        workspace_id=row.workspace_id,
        refs=refs,
        trace_id=row.trace_id,
    )


def _opened(session: Session, row: Instance, run: InstanceRun, now: RunState) -> None:
    run.pid, run.process_started_at = now.pid, now.process_started_at
    run.started_at = now.started_at
    run.conversation_id = now.conversation_id or run.conversation_id
    row.run_id, row.state, row.activity, row.screen = run.id, "running", now.activity.value, now.screen
    row.state_reason = now.reason.model_dump() if now.reason else None
    row.active_account_id, row.verified = run.account_id, now.verified
    row.active_via = Service.model_validate(run.service).via if run.service else owning.LOGIN
    serving.opened(session, row.id, run)
    row.conversation_id = now.conversation_id
    row.started_at = row.last_used_at = now.started_at
    row.working_dir, row.temporary_told_at = now.working_dir or row.working_dir, None
    if row.remember and row.device_id is not None:
        row.remember = False
        if not row.temporary:
            folders.remember_opened(
                session, row.device_id, row.working_dir, row.provider,
                account_id=row.account_id, pool_id=row.pool_id,
            )  # fmt: skip


@devices.on_result(Kind.LAUNCH)
def launched(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    run, row = _find_with_accounts(session, ref)
    if run is None or row is None:
        return
    current = row.run_id == run.id and row.state == "launching"
    if result.get("waiting"):  # for the user, before it can go on
        if current:
            row.state_reason = result["waiting"]
        return
    if result.get("run"):
        # Also when it was given up on: slow is not failed, and the window is there.
        if row.run_id != run.id or row.state not in ("launching", "failed"):
            return
        if row.state == "failed":
            serving.opened_after_all(session, row.id, run)
        run.ended_at = run.end_code = None
        _opened(session, row, run, RunState.model_validate(result["run"]))
        _tell(row, reason("instance.opened", name=owning.name_for_all(session, row)))
        return
    why = _why(result) or reason("computer_error")
    _end(run, why)
    if current:
        row.state, row.state_reason = "failed", why.model_dump()
        serving.ended(session, row.id)
        _tell(row, why, failed=True)
        _signed_out(session, run.account_id, why)


@devices.on_result(Kind.SWITCH)
def switched(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    run, row = _find_with_accounts(session, ref)
    if run is None or row is None or row.state != "switching" or row.switching is None:
        return
    plan = Switching.model_validate(row.switching)
    row.switching = None
    before = session.get(InstanceRun, row.run_id) if row.run_id else None
    from_account = row.active_account_id
    why = _why(result)
    if not result.get("run"):
        _end(run, why)
        _signed_out(session, run.account_id, why)
        _left(row, before, why or reason("computer_error"))
        if row.state == "failed":
            serving.ended(session, row.id)
        elif before is not None:
            serving.opened(session, row.id, before)
        return
    now = RunState.model_validate(result["run"])
    if before is not None:
        _end(before, reason("switch_by_hand"))
    if not result.get("switched"):
        # The old account again, in a new process.
        _end(run, why)
        again = InstanceRun(
            id=now.run_id,
            workspace_id=row.workspace_id,
            instance_id=row.id,
            account_id=from_account,
            service=before.service if before is not None else None,
            started_by=run.started_by,
        )
        session.add(again)
        _opened(session, row, again, now)
        undone = reason("switch_undone")
        row.state_reason = undone.model_dump()
        _tell(row, undone, failed=True)
        _signed_out(session, run.account_id, why)
        return
    _opened(session, row, run, now)
    if plan.rebind:
        row.pool_id = plan.pool_id
        row.account_id = None if plan.pool_id is not None else plan.account_id
        service = plan.service
        row.via = service.via if service is not None else owning.LOGIN
        row.model = service.model if service is not None else None
        row.small_model = service.small_model if service is not None else None
    watching.switched(session, row, from_account, plan.reason)
    _tell(row, reason("instance.changed", name=owning.name_for_all(session, row)))
    if row.pool_id is not None and plan.account_id is not None:
        pools.record_switch(
            session,
            row.workspace_id,
            pool_id=row.pool_id,
            instance_id=row.id,
            from_account_id=from_account,
            to_account_id=plan.account_id,
            reason=plan.reason,
            automatic=plan.automatic,
        )


def _left(row: Instance, before: InstanceRun | None, why: Reason) -> None:
    """The switch did not happen: the window is as it was, or gone when even going back failed."""
    if why.code in ("switch_lost", "window_not_found"):
        if before is not None:
            _end(before, why)
        row.state = "failed"
    else:
        row.state = "running"
    row.state_reason = why.model_dump()
    _tell(row, why, failed=True)


def _signed_out(session: Session, account_id: uuid.UUID | None, why: Reason | None) -> None:
    """The computer found that nobody is signed in: the account shows it, too, with its button."""
    if account_id is None or why is None or why.code not in SIGNED_OUT:
        return
    account = session.get(accounts.Account, account_id)
    if account is not None:
        accounts.set_status(session, account, AccountStatus.NEEDS_LOGIN, why)


@devices.on_result(Kind.STOP)
def stopped(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    run, row = _find(session, ref)
    if run is None or row is None or row.run_id != run.id or row.state != "stopping":
        return
    why = _why(result)
    ended = result.get("run") and RunState.model_validate(result["run"]).state == "ended"
    if ended or (why is not None and why.code == "window_not_found"):
        _end(run, reason("window_closed"))
        row.state, row.state_reason, row.verified = "stopped", None, False
        serving.ended(session, row.id)
        _tell(row, reason("instance.closed", name=owning.name_for_all(session, row)))
        return
    row.state = "running"
    row.state_reason = why.model_dump() if why else None
    _tell(row, why or reason("window_not_closed"), failed=True)


@devices.on_result(Kind.VERIFY)
def verified(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    run, row = _find(session, ref)
    if run is None or row is None or row.run_id != run.id:
        return
    why = _why(result)
    row.verified = why is None
    row.state_reason = why.model_dump() if why else None


@devices.on_result(Kind.FOCUS)
def raised(session: Session, _device: Device, ref: str | None, result: dict[str, Any]) -> None:
    run, row = _find(session, ref)
    if run is not None and row is not None and result.get("ok"):
        row.last_used_at = utcnow()


@devices.on_runs
def noticed(session: Session, device: Device, runs: list[RunState]) -> None:
    """Closed by the user, waiting for them, on another conversation, found again after a restart."""
    for now in runs:
        row = session.get(Instance, now.instance_id)
        run = session.get(InstanceRun, now.run_id)
        if row is None or row.device_id != device.id or run is None:
            continue  # of another workspace on the same computer
        if now.conversation_id is not None:
            run.conversation_id = now.conversation_id
        if row.run_id != run.id or row.state in ("launching", "switching", "stopping"):
            if now.state == "ended":
                _end(run, now.reason, now.ended_at, now.exit_code)
            continue  # an action is going on, its own answer decides
        if run.ended_at is not None and now.state != "ended":
            continue  # seen just before it was closed, and told after that was answered
        was = telling.before(row)
        _update(session, row, run, now)
        telling.changed(session, row, was)


@devices.on_greeting
def greeted(session: Session, device: Device, runs: list[RunState]) -> None:
    """The computer listed all its windows. One that is missing there is gone, whatever happened."""
    there = {run.instance_id for run in runs}
    rows = session.scalars(
        select(Instance).where(
            Instance.device_id == device.id, Instance.state.in_(("running", "waiting", "unknown"))
        )
    )
    for row in rows.all():
        if row.id in there:
            continue
        run = session.get(InstanceRun, row.run_id) if row.run_id else None
        if run is not None:
            _end(run, reason("window_closed"))
        was = telling.before(row)
        row.state, row.state_reason, row.verified = "stopped", None, False
        serving.ended(session, row.id)
        telling.changed(session, row, was)


def _asks_to_sign_in(row: Instance) -> set[str]:
    provider = registry.get(row.provider)
    desktop = provider.desktop if provider is not None else None
    return {"sign_in_in_window", desktop.sign_in_hint if desktop is not None else ""}


def _update(session: Session, row: Instance, run: InstanceRun, now: RunState) -> None:
    told = now.reason.model_dump() if now.reason else None
    if now.state == "ended":
        _end(run, now.reason, now.ended_at, now.exit_code)
        failed = now.reason is not None and now.reason.code in FAILED
        row.state, row.verified = "failed" if failed else "stopped", False
        row.state_reason = told if failed else None
        serving.ended(session, row.id)
        if row.trace_id:
            why = now.reason if failed else None
            closed = reason("instance.closed", name=owning.name_for_all(session, row))
            _tell(row, why or closed, failed=failed)
        return
    if now.state == "unknown":
        row.state, row.state_reason = "unknown", told
        return
    if row.activity == "busy" and now.activity != "busy":
        counting.read_now(session, row)  # an answer is finished, and its tokens are in the tool's file
    row.state, row.activity = "waiting" if now.activity == "waiting" else "running", now.activity.value
    row.conversation_id = now.conversation_id or row.conversation_id
    row.last_used_at = utcnow()
    row.verified = now.verified
    signed_in = now.verified and (row.state_reason or {}).get("code") in _asks_to_sign_in(row)
    if told is not None or signed_in:
        row.state_reason = told
