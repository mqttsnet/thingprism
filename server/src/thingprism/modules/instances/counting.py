"""Tokens from the tools' own files: asked for regularly, attributed to the window that used them.

The computer reads its files a batch at a time and moves on only when it is told that a batch has
arrived; the same batch twice changes nothing (``usage.service.record``). An answer belongs to the
start that had its conversation open at that moment, so a switch in the middle of a conversation is
split where it happened. Without such a start it was used outside ThingPrism: then it belongs to the
account that uses the tool's own directory, if there is one, and otherwise to nobody.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.db import utcnow
from thingprism.core.schemas import TokenCount
from thingprism.integrations.providers.base import LoginMethod, Provider, UsageRecord
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts.service import Account
from thingprism.modules.activity.schemas import AnswerEvent
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport
from thingprism.runner.protocol import Kind

from .models import Instance, InstanceRun
from .owning import LOGIN

JUST_NOW = timedelta(minutes=3)
"""Longer than the pause between two rounds."""
SLACK = timedelta(minutes=2)
"""Files are written a little after an answer, and clocks are not exact."""


def _can_share_history(provider: Provider) -> bool:
    return provider.isolation is not None and any(
        s.group == "history" and s.kind == "dir" for s in provider.isolation.shared
    )


def ask(session: Session, device: Device) -> None:
    """Have a computer read on, for every tool that notes tokens down."""
    for provider in registry.all():
        if provider.usage is None:
            continue
        _ask(session, device.id, provider.id, None, None)
        query = select(Account.id).where(
            Account.device_id == device.id,
            Account.provider == provider.id,
            Account.login_method != LoginMethod.EXISTING.value,
            Account.draft.is_(False),
        )
        if _can_share_history(provider):
            query = query.where(Account.share_history.is_(False))
        for account_id in session.scalars(query):
            _ask(session, device.id, provider.id, account_id, None)


def read_now(session: Session, row: Instance) -> None:
    """Read on for one window, without waiting for the next round."""
    provider = registry.get(row.provider)
    if provider is None or provider.usage is None or row.device_id is None:
        return
    signed_in = row.active_via == LOGIN
    if signed_in and row.active_account_id is None:
        return
    account = session.get(Account, row.active_account_id) if signed_in else None
    alone = (
        account is not None
        and account.login_method != LoginMethod.EXISTING.value
        and (not account.share_history or not _can_share_history(provider))
    )
    _ask(session, row.device_id, row.provider, row.active_account_id if alone else None, None)


def _ask(
    session: Session, device_id: uuid.UUID, provider: str, account_id: uuid.UUID | None, ack: str | None
) -> None:
    payload = {"provider": provider, "account_id": str(account_id) if account_id else None, "ack": ack}
    devices.send(session, device_id, Kind.USAGE_READ, payload, f"{provider}:{account_id or ''}")


@devices.on_result(Kind.USAGE_READ)
def _read(session: Session, device: Device, ref: str | None, result: dict[str, Any]) -> None:
    batch = result.get("batch")
    if not isinstance(batch, str) or ref is None:
        return
    provider, _, owner = ref.partition(":")
    own = uuid.UUID(owner) if owner else None
    records = [UsageRecord.model_validate(item) for item in result.get("records") or []]
    if records:
        runs = _runs(session, device.id, {r.conversation_id for r in records if r.conversation_id})
        outside = own or _original_account(session, device, provider)
        reports = [_report(device, provider, r, runs, outside) for r in records]
        if usage.record(session, device.workspace_id, reports) == len(reports):
            _tell_answers(session, device, reports)
    # Only an answer moves the computer on. With nothing new it is not asked again before the next round.
    if records or result.get("more"):
        _ask(session, device.id, provider, own, batch)


def _tell_answers(session: Session, device: Device, reports: list[UsageReport]) -> None:
    """Open pages see what has just been finished, one event for each window and account. What was only
    found now, such as a file from last week, is counted and not shown as if it happened."""
    lately = utcnow() - JUST_NOW
    by_window: dict[tuple[uuid.UUID, uuid.UUID | None], list[UsageReport]] = {}
    for report in reports:
        if report.instance_id is not None and report.at >= lately and not report.by_gateway:
            by_window.setdefault((report.instance_id, report.account_id), []).append(report)
    for (instance_id, account_id), some in by_window.items():
        counts = [report.tokens for report in some if report.tokens is not None]
        total = TokenCount.of(
            input=sum(c.input for c in counts),
            cache_read=sum(c.cache_read for c in counts),
            cache_write=sum(c.cache_write for c in counts),
            output=sum(c.output for c in counts),
        )
        told = AnswerEvent(
            source_id=instance_id,
            account_id=account_id,
            tokens=total if counts else None,
            answers=len(some),
            at=max(report.at for report in some),
        )
        account = session.get(Account, account_id) if account_id is not None else None
        owner_id = account.owner_id if account is not None else None
        live.tell(
            session, device.workspace_id, told, permission="usage.read", user_id=owner_id, device_id=device.id
        )


Run = tuple[InstanceRun, Instance]


def _runs(session: Session, device_id: uuid.UUID, conversations: set[str]) -> dict[str, list[Run]]:
    found: dict[str, list[Run]] = {}
    if conversations:
        rows = session.execute(
            select(InstanceRun, Instance)
            .join(Instance, Instance.id == InstanceRun.instance_id)
            .where(Instance.device_id == device_id, InstanceRun.conversation_id.in_(conversations))
            .order_by(InstanceRun.started_at)
        )
        for run, row in rows:
            found.setdefault(run.conversation_id or "", []).append((run, row))
    return found


def _owner(runs: list[Run], at: datetime) -> Run | None:
    """The start that was going on at that moment; the later one where two touch."""
    fitting = [
        (run, row)
        for run, row in runs
        if run.started_at - SLACK <= at and (run.ended_at is None or at <= run.ended_at + SLACK)
    ]
    exact = [pair for pair in fitting if pair[0].started_at <= at]
    return (exact or fitting or [None])[-1]


def _original_account(session: Session, device: Device, provider: str) -> uuid.UUID | None:
    return session.scalars(
        select(Account.id).where(
            Account.device_id == device.id,
            Account.provider == provider,
            Account.login_method == LoginMethod.EXISTING.value,
            Account.draft.is_(False),
        )
    ).first()


def _report(
    device: Device, provider: str, record: UsageRecord, runs: dict[str, list[Run]], outside: uuid.UUID | None
) -> UsageReport:
    used = _owner(runs.get(record.conversation_id or "", []), record.at)
    return UsageReport(
        source="tool",
        provider=provider,
        external_id=record.external_id,
        account_id=used[0].account_id if used else outside,
        user_id=used[0].started_by if used else device.owner_id,
        device_id=device.id,
        instance_id=used[1].id if used else None,
        model=record.model or "",
        project=record.project or "",
        conversation_id=record.conversation_id or "",
        at=record.at,
        tokens=record.tokens,
        raw=record.raw,
        by_gateway=bool(used and used[0].service and used[0].service.get("via") == "gateway"),
    )
