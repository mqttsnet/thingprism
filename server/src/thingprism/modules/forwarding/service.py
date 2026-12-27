"""Forwarding notifications to where a member is when they are not at their computer.

As long as somebody touches one of their computers nothing leaves: the notification pops up there. Once
they have been away for five minutes, what they have not read goes out, unless it was settled meanwhile.
Only its title does, never its details and never anything from a conversation. Everybody manages only
their own places.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.reasons import in_language
from thingprism.core.redact import hiding
from thingprism.integrations.forwarding import PLACES, ForwardFailed, Notice, Target, check_address, hint_of
from thingprism.integrations.forwarding import send as send_there
from thingprism.integrations.web import Outbound
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.workspace.service import WorkspaceContext

from .models import ForwardItem, ForwardTarget
from .reasons import reason
from .schemas import ForwardTargetIn, ForwardTargetOut, ForwardTargetUpdate

MOST = 10
SETTLES_WITHIN = timedelta(seconds=20)
"""Somebody who is away gets it after this: many things come together, or are over at once."""
GIVE_UP = 5
"""Failures in a row after which a place is left alone until the user has tried it again."""
USUAL = (Category.WAITING, Category.PROXY_PROBLEM)
"""Forwarded unless the user chooses: work stands still until somebody does something."""


class TargetNotFound(NotFound):
    code = "forward_target_not_found"


# ------------------------------------------------------------------ a member's places


def list_targets(session: Session, ctx: WorkspaceContext) -> list[ForwardTargetOut]:
    rows = session.scalars(_mine(ctx).order_by(ForwardTarget.created_at, ForwardTarget.id))
    return [_out(row) for row in rows]


def _mine(ctx: WorkspaceContext) -> Any:
    return select(ForwardTarget).where(
        ForwardTarget.workspace_id == ctx.workspace_id, ForwardTarget.user_id == ctx.user.id
    )


def _get(session: Session, ctx: WorkspaceContext, target_id: uuid.UUID) -> ForwardTarget:
    row = session.scalar(_mine(ctx).where(ForwardTarget.id == target_id))
    if row is None:
        raise TargetNotFound("没有找到这个转发地址")
    return row


def _out(row: ForwardTarget) -> ForwardTargetOut:
    return ForwardTargetOut.model_validate(
        {
            "id": row.id,
            "place": row.place,
            "hint": row.hint,
            "has_secret": row.secret_sealed is not None,
            "categories": row.categories,
            "enabled": row.enabled,
            "stopped": row.failures >= GIVE_UP,
            "error": row.error,
            "last_sent_at": row.last_sent_at,
            "created_at": row.created_at,
        }
    )


def add(
    session: Session, ctx: WorkspaceContext, data: ForwardTargetIn, box: SecretBox, outbound: Outbound
) -> ForwardTargetOut:
    """Sends one message first: an address that does not work is not kept."""
    if (session.scalar(select(func.count()).select_from(_mine(ctx).subquery())) or 0) >= MOST:
        raise Conflict.because(reason("forward_too_many", limit=MOST))
    place = PLACES[data.place]
    target = Target(data.address.strip(), (data.secret or "").strip() if place.has_secret else "")
    language = notifications.language_of(ctx.user.language)
    session.commit()  # the other side may take its time
    with hiding(target.address, target.secret):
        try:
            check_address(place, target.address)
            send_there(
                place,
                target,
                Notice(_say("forward_test", language), "test", utcnow()),
                outbound=outbound,
            )
        except ForwardFailed as exc:
            raise AppError.because(reason(exc.code, **exc.params)) from None
    row = ForwardTarget(
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        place=place.id,
        address_sealed="",
        hint=hint_of(target.address)[:300],
        categories=_categories(USUAL if data.categories is None else data.categories),
        last_sent_at=utcnow(),
    )
    session.add(row)
    session.flush()
    row.address_sealed = box.seal(target.address, context=_context(row.id))
    row.secret_sealed = box.seal(target.secret, context=_context(row.id)) if target.secret else None
    session.flush()
    return _out(row)


def _context(target_id: uuid.UUID) -> str:
    return f"forward:{target_id}"


def _categories(given: Sequence[Category]) -> list[str]:
    return sorted({category.value for category in given})


def _say(code: str, language: str, **params: str | int) -> str:
    return in_language(reason(code, **params), language)


def update(
    session: Session, ctx: WorkspaceContext, target_id: uuid.UUID, data: ForwardTargetUpdate
) -> ForwardTargetOut:
    row = _get(session, ctx, target_id)
    if data.categories is not None:
        row.categories = _categories(data.categories)
    if data.enabled is not None:
        row.enabled = data.enabled
        if not data.enabled:
            session.execute(delete(ForwardItem).where(ForwardItem.target_id == row.id))
    session.flush()
    return _out(row)


def remove(session: Session, ctx: WorkspaceContext, target_id: uuid.UUID) -> None:
    session.delete(_get(session, ctx, target_id))
    session.flush()


def test(
    session: Session, ctx: WorkspaceContext, target_id: uuid.UUID, box: SecretBox, outbound: Outbound
) -> ForwardTargetOut:
    row = _get(session, ctx, target_id)
    title = _say("forward_test", notifications.language_of(ctx.user.language))
    letter = Letter(row.id, row.place, target_of(row, box), Notice(title, "test", utcnow()), [])
    session.commit()
    error = deliver(letter, outbound)
    row = _get(session, ctx, target_id)
    remember(row, error)
    session.flush()
    return _out(row)


# ------------------------------------------------------------------ what waits


@notifications.on_notified
def _notified(session: Session, row: Any) -> None:
    """Part of the transaction that writes the notification, so this does next to nothing."""
    if row.workspace_id is None:  # about the whole server; it says so in every workspace anyway
        return
    if row.shown_at is not None:  # they are looking at what it is about
        return
    targets = session.execute(
        select(ForwardTarget.id, ForwardTarget.categories).where(
            ForwardTarget.workspace_id == row.workspace_id,
            ForwardTarget.user_id == row.user_id,
            ForwardTarget.enabled.is_(True),
            ForwardTarget.failures < GIVE_UP,
        )
    ).all()
    due_at = utcnow() + SETTLES_WITHIN
    waiting = [
        {"target_id": t.id, "notification_id": row.id, "due_at": due_at}
        for t in targets
        if row.category in t.categories
    ]
    if waiting:
        session.execute(insert(ForwardItem), waiting)


@dataclass(frozen=True, slots=True)
class Letter:
    """One message that is ready to go, without a database row in it."""

    target_id: uuid.UUID
    place: str
    target: Target
    notice: Notice
    items: list[uuid.UUID]


def target_of(row: ForwardTarget, box: SecretBox) -> Target:
    """Raises ``AppError`` when the server's key was changed."""
    try:
        secret = box.open(row.secret_sealed, context=_context(row.id)) if row.secret_sealed else ""
        return Target(box.open(row.address_sealed, context=_context(row.id)), secret)
    except SecretUnreadable:
        raise AppError.because(reason("forward_unreadable")) from None


def deliver(letter: Letter, outbound: Outbound) -> ForwardFailed | None:
    """Outside of any transaction."""
    with hiding(letter.target.address, letter.target.secret):
        try:
            send_there(PLACES[letter.place], letter.target, letter.notice, outbound=outbound)
        except ForwardFailed as exc:
            return exc
    return None


def remember(row: ForwardTarget, error: ForwardFailed | None, now: datetime | None = None) -> None:
    row.error = reason(error.code, **error.params) if error is not None else None
    row.failures = row.failures + 1 if error is not None else 0
    if error is None:
        row.last_sent_at = now or utcnow()
