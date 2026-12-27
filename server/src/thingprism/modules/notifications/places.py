"""Where a person is now, and what pops up there.

Every open page and desktop app says about once a minute, and whenever there is news, how long nobody
has touched it. So a notification pops up once, on the computer in use; and when all of them have been
quiet for ``AWAY_AFTER``, the person is away and it is forwarded (``modules.forwarding``).
"""

import uuid
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Notification, NotificationPlace
from .schemas import PlaceIn

OPEN_WITHIN = timedelta(seconds=150)
"""A page in the background may be allowed to do something only once a minute."""
AWAY_AFTER = timedelta(minutes=5)
NEWS_FOR = timedelta(minutes=10)
"""What is older than that does not pop up when a computer wakes: it is in the list, and still counted."""
FORGET_AFTER = timedelta(days=1)
"""Only the last minutes say anything about where somebody is; when they worked is nobody's business."""


def here(session: Session, user_id: uuid.UUID, place: PlaceIn, now: datetime) -> None:
    """Remember that the page is open, and when it was last touched."""
    active_at = now - timedelta(seconds=place.idle_seconds)
    able = place.in_front or place.can_show
    row = session.get(NotificationPlace, (user_id, place.id))
    if row is None:
        row = NotificationPlace(user_id=user_id, place_id=place.id, kind=place.kind, able=able)
        row.seen_at, row.active_at = now, active_at
        try:
            with session.begin_nested():
                session.add(row)
        except IntegrityError:  # two tabs of a browser opened together
            return
        return
    row.kind, row.able, row.seen_at = place.kind, able, now
    # Several tabs share a place: the one somebody works in counts.
    row.active_at = max(row.active_at, active_at)


def in_use(session: Session, user_id: uuid.UUID, place: PlaceIn, now: datetime) -> bool:
    """Whether this is the place, of those that could show something, that was touched last."""
    if not (place.in_front or place.can_show):
        return False
    latest = session.scalar(
        select(NotificationPlace.place_id)
        .where(
            NotificationPlace.user_id == user_id,
            NotificationPlace.able.is_(True),
            NotificationPlace.seen_at > now - OPEN_WITHIN,
        )
        .order_by(NotificationPlace.active_at.desc(), NotificationPlace.place_id)
        .limit(1)
    )
    return latest in (None, place.id)


def last_active(session: Session, user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """When each of these people last touched any of their computers or phones."""
    rows = session.execute(
        select(NotificationPlace.user_id, func.max(NotificationPlace.active_at))
        .where(NotificationPlace.user_id.in_(set(user_ids)))
        .group_by(NotificationPlace.user_id)
    )
    return {user_id: at for user_id, at in rows}


def claim(session: Session, notification_id: uuid.UUID, now: datetime) -> bool:
    """Whether it may pop up: only for the first who asks, however many do so at once."""
    result = cast(
        CursorResult[tuple[()]],
        session.execute(
            update(Notification)
            .where(Notification.id == notification_id, Notification.shown_at.is_(None))
            .values(shown_at=now)
            .execution_options(synchronize_session=False)
        ),
    )
    return result.rowcount == 1


def prune(session: Session, now: datetime) -> None:
    session.execute(delete(NotificationPlace).where(NotificationPlace.seen_at < now - FORGET_AFTER))
