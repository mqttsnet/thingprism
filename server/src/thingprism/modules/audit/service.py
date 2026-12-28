"""The audit logs. Other modules write to them in the same transaction as the change they describe.

``record`` writes a workspace's audit log; ``record_security`` writes the installation's security
log (sign-ins, second factors, sessions and user administration), which belongs to no workspace.
"""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from thingprism.core.invocation import current_via
from thingprism.core.security import current_client

from .models import AuditEvent, SecurityEvent
from .schemas import (
    ACTION_LABELS,
    SECURITY_ACTION_LABELS,
    SECURITY_FAILURES,
    AuditEventOut,
    AuditGroup,
    AuditPage,
    AuditSource,
    Recorded,
    SecurityEventOut,
    SecurityEventPage,
    SecurityGroup,
    action_label,
)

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
    private_to: uuid.UUID | None = None,
) -> None:
    """Append an event. ``ctx`` is the member who acted; without it ``actor`` names who acted (a
    device, a background check, or a member whose request finished later, with ``actor_id``) and
    ``workspace_id`` is required. A change made through MCP is marked so from ``current_via()``, which
    the MCP module sets around each call."""
    if action not in ACTION_LABELS:  # pragma: no cover - programming error
        raise ValueError(f"unknown audit action {action}")
    ws = ctx.workspace_id if ctx else workspace_id
    if ws is None:  # pragma: no cover - programming error
        raise ValueError("audit event without a workspace")
    via = current_via()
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
        private_to=private_to,
        via=via.value if via else None,
        via_label=via.label[:120] if via else None,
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
    source: AuditSource | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditPage:
    query = select(AuditEvent).where(
        AuditEvent.workspace_id == ctx.workspace_id,
        or_(AuditEvent.private_to.is_(None), AuditEvent.private_to == ctx.user.id),
    )
    if group is not None:
        query = query.where(AuditEvent.action.startswith(f"{group.value}."))
    if account_id is not None:
        query = query.where(AuditEvent.account_id == account_id)
    if actor_id is not None:
        query = query.where(AuditEvent.actor_id == actor_id)
    if source == AuditSource.MEMBER:
        query = query.where(AuditEvent.via.is_(None))
    elif source is not None:
        query = query.where(AuditEvent.via.startswith(f"{source.value}:"))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit).offset(offset)
    ).all()
    return AuditPage(items=[_out(e) for e in rows], total=total)


def _out(event: AuditEvent) -> AuditEventOut:
    return AuditEventOut(
        id=event.id,
        action=event.action,
        action_label=action_label(event.action),
        actor_name=event.actor_name,
        target_type=event.target_type,
        target_id=event.target_id,
        target_label=event.target_label,
        account_id=event.account_id,
        proxy_id=event.proxy_id,
        details=event.details or {},
        via=event.via,
        via_label=event.via_label,
        created_at=event.created_at,
    )


# ---------------------------------------------------------------- the installation's security log


def record_security(
    session: Session,
    action: str,
    *,
    user_id: uuid.UUID | None = None,
    email: str = "",
    actor_id: uuid.UUID | None = None,
    actor_name: str = "",
    details: dict[str, Any] | None = None,
) -> None:
    """Append a security event. The request's address and user agent are taken from the request
    being handled (``core.security.current_client``)."""
    if action not in SECURITY_ACTION_LABELS:  # pragma: no cover - programming error
        raise ValueError(f"unknown security action {action}")
    client = current_client()
    session.add(
        SecurityEvent(
            action=action,
            user_id=user_id,
            email=email[:254],
            actor_id=actor_id,
            actor_name=actor_name[:80],
            ip=client.ip,
            user_agent=client.user_agent,
            details=details or {},
        )
    )


def failure_times(
    session: Session,
    action: str,
    *,
    since: datetime,
    limit: int,
    email: str | None = None,
    ip: str | None = None,
    user_id: uuid.UUID | None = None,
) -> list[datetime]:
    """When ``action`` was recorded since ``since`` for one address, IP or user, newest first."""
    query = select(SecurityEvent.created_at).where(
        SecurityEvent.action == action, SecurityEvent.created_at > since
    )
    if email is not None:
        query = query.where(SecurityEvent.email == email)
    if ip is not None:
        query = query.where(SecurityEvent.ip == ip)
    if user_id is not None:
        query = query.where(SecurityEvent.user_id == user_id)
    return list(session.scalars(query.order_by(SecurityEvent.created_at.desc()).limit(limit)))


def list_security_events(
    session: Session,
    *,
    group: SecurityGroup | None = None,
    user_id: uuid.UUID | None = None,
    ip: str | None = None,
    failures: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> SecurityEventPage:
    """The security log, newest first. Super admins only (the route checks)."""
    query = select(SecurityEvent)
    if group is not None:
        query = query.where(SecurityEvent.action.startswith(f"{group.value}."))
    if user_id is not None:
        query = query.where(SecurityEvent.user_id == user_id)
    if ip:
        query = query.where(SecurityEvent.ip == ip.strip())
    if failures:
        query = query.where(SecurityEvent.action.in_(SECURITY_FAILURES))
    return _security_page(session, query, limit=limit, offset=offset)


def user_activity(
    session: Session, user_id: uuid.UUID, *, limit: int = 20, offset: int = 0
) -> SecurityEventPage:
    """Security events about one user's account: their sign-ins, failed attempts and changes."""
    query = select(SecurityEvent).where(SecurityEvent.user_id == user_id)
    return _security_page(session, query, limit=limit, offset=offset)


def _security_page(session: Session, query: Any, *, limit: int, offset: int) -> SecurityEventPage:
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc()).limit(limit).offset(offset)
    ).all()
    return SecurityEventPage(items=[_security_out(e) for e in rows], total=total)


def _security_out(event: SecurityEvent) -> SecurityEventOut:
    return SecurityEventOut(
        id=event.id,
        action=event.action,
        action_label=SECURITY_ACTION_LABELS.get(event.action, event.action),
        failed=event.action in SECURITY_FAILURES,
        user_id=event.user_id,
        email=event.email,
        actor_id=event.actor_id,
        actor_name=event.actor_name,
        ip=event.ip,
        user_agent=event.user_agent,
        details=event.details or {},
        created_at=event.created_at,
    )
