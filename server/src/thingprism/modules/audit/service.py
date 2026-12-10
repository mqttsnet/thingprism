"""The audit log. Other modules call ``record`` in the same transaction as the change it describes."""

import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AuditEvent
from .schemas import ACTION_LABELS, AuditEventOut, AuditGroup, AuditPage, Recorded

if TYPE_CHECKING:  # workspace records audit events itself, so no import at run time
    from thingprism.modules.workspace.service import WorkspaceContext

SYSTEM = "系统"

Subscriber = Callable[[Session, Recorded], None]
_subscribers: list[Subscriber] = []


def subscribe(subscriber: Subscriber) -> None:
    """Call ``subscriber`` for every event, in the same transaction (notifications use this)."""
    if subscriber not in _subscribers:
        _subscribers.append(subscriber)


def record(
    session: Session,
    ctx: "WorkspaceContext | None",
    action: str,
    *,
    workspace_id: uuid.UUID | None = None,
    actor: str | None = None,
    actor_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    target_label: str = "",
    account_id: uuid.UUID | None = None,
    proxy_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an event. ``ctx`` is the member who acted; without it ``actor`` names who acted (a
    runner, the scheduler, or a member whose request finished later, with ``actor_id``) and
    ``workspace_id`` is required."""
    if action not in ACTION_LABELS:  # pragma: no cover - programming error
        raise ValueError(f"unknown audit action {action}")
    ws = ctx.workspace_id if ctx else workspace_id
    if ws is None:  # pragma: no cover - programming error
        raise ValueError("audit event without a workspace")
    event = AuditEvent(
        workspace_id=ws,
        actor_id=ctx.user.id if ctx else actor_id,
        actor_name=(ctx.user.display_name if ctx else actor or SYSTEM)[:80],
        action=action,
        target_type=target_type,
        target_id=target_id,
        target_label=target_label[:200],
        account_id=account_id,
        proxy_id=proxy_id,
        details=details or {},
    )
    session.add(event)
    if _subscribers:
        recorded = Recorded(
            workspace_id=ws,
            action=action,
            actor_id=event.actor_id,
            actor_name=event.actor_name,
            target_type=target_type,
            target_id=target_id,
            target_label=event.target_label,
            account_id=account_id,
            details=dict(event.details),
        )
        for subscriber in _subscribers:
            subscriber(session, recorded)


def list_events(
    session: Session,
    ctx: "WorkspaceContext",
    *,
    group: AuditGroup | None = None,
    account_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditPage:
    query = select(AuditEvent).where(AuditEvent.workspace_id == ctx.workspace_id)
    if group is not None:
        query = query.where(AuditEvent.action.startswith(f"{group.value}."))
    if account_id is not None:
        query = query.where(AuditEvent.account_id == account_id)
    if actor_id is not None:
        query = query.where(AuditEvent.actor_id == actor_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit).offset(offset)
    ).all()
    return AuditPage(items=[_out(e) for e in rows], total=total)


def _out(event: AuditEvent) -> AuditEventOut:
    return AuditEventOut(
        id=event.id,
        action=event.action,
        action_label=ACTION_LABELS.get(event.action, event.action),
        actor_name=event.actor_name,
        target_type=event.target_type,
        target_id=event.target_id,
        target_label=event.target_label,
        account_id=event.account_id,
        proxy_id=event.proxy_id,
        details=event.details or {},
        created_at=event.created_at,
    )
