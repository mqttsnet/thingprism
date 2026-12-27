"""The thread that sends what nobody has read, once its reader is away."""

import logging
import threading
import uuid
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.core.reasons import in_language
from thingprism.core.redact import redact
from thingprism.core.trace import event
from thingprism.integrations.forwarding import ForwardFailed, Notice, Target
from thingprism.integrations.web import Outbound
from thingprism.modules.identity import service as identity
from thingprism.modules.notifications import service as notifications

from . import service
from .models import ForwardItem, ForwardTarget
from .reasons import reason
from .service import Letter

log = logging.getLogger("thingprism.forwarding")

EVERY = 15.0
AGAIN = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))
OLD = timedelta(hours=2)
"""Whoever leaves after that has had the time to look, and a night without the server makes no news."""
SEVERAL = 3
"""More than this at once become one message: robots take twenty a minute, and people fewer."""
AT_ONCE = 500


class Forwarder:
    def __init__(
        self,
        factory: sessionmaker[Session],
        box: SecretBox,
        outbound: Callable[[], Outbound],
        *,
        every: float = EVERY,
    ) -> None:
        self._factory = factory
        self._box = box
        self._outbound = outbound
        self._every = every
        self._stop = threading.Event()

    def start(self) -> None:
        self._stop.clear()
        threading.Thread(target=self._run, name="forwarder", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._every):
            try:
                self.round(utcnow())
            except Exception:
                log.exception("a round of forwarding failed")

    def round(self, now: datetime) -> int:
        """Returns how many messages arrived."""
        with self._factory.begin() as session:
            letters = self._collect(session, now)
        sent = 0
        for letter in letters:
            if self._stop.is_set():
                break
            error = service.deliver(letter, self._outbound())
            with self._factory.begin() as session:
                self._finish(session, letter, error, now)
            sent += error is None
        return sent

    # -------------------------------------------------------------- what is due

    def _collect(self, session: Session, now: datetime) -> list[Letter]:
        due: dict[uuid.UUID, list[ForwardItem]] = defaultdict(list)
        query = (
            select(ForwardItem).where(ForwardItem.due_at <= now).order_by(ForwardItem.due_at, ForwardItem.id)
        )
        for item in session.scalars(query.limit(AT_ONCE)):
            due[item.target_id].append(item)
        rows = {
            row.id: row for row in session.scalars(select(ForwardTarget).where(ForwardTarget.id.in_(due)))
        }
        active = notifications.last_active(session, {row.user_id for row in rows.values()})
        letters = []
        for target_id, items in due.items():
            row = rows[target_id]
            back = active.get(row.user_id)
            if back is not None and back + notifications.AWAY_AFTER > now:
                # Somebody is there, and it has popped up for them. Look again when they may have left.
                for item in items:
                    item.due_at = back + notifications.AWAY_AFTER
                continue
            letter = self._letter(session, row, items, now)
            if letter is not None:
                letters.append(letter)
        return letters

    def _letter(
        self, session: Session, row: ForwardTarget, items: list[ForwardItem], now: datetime
    ) -> Letter | None:
        found = notifications.still_unread(session, [i.notification_id for i in items])
        unread = {n.id: n for n in found if n.created_at > now - OLD}
        for item in items:
            if item.notification_id not in unread:
                session.delete(item)
        waiting = [item for item in items if item.notification_id in unread]
        if not waiting:
            return None
        user = identity.users_by_id(session, [row.user_id]).get(row.user_id)
        target = self._target(row)
        if user is None or target is None:
            for item in waiting:
                session.delete(item)
            return None
        language = notifications.language_of(user.language)
        newest = unread[waiting[-1].notification_id]
        if len(waiting) > SEVERAL:
            title = in_language(reason("forward_several", count=len(waiting)), language)
        else:
            # One message each, oldest first; the others keep their turn for the next round.
            waiting = waiting[:1]
            newest = unread[waiting[0].notification_id]
            title = notifications.title_of(newest, language)
        # An account may be named after an e-mail address.
        notice = Notice(redact(title), newest.category, newest.created_at)
        return Letter(row.id, row.place, target, notice, [item.id for item in waiting])

    def _target(self, row: ForwardTarget) -> Target | None:
        try:
            return service.target_of(row, self._box)
        except AppError:
            row.error = reason("forward_unreadable")
            return None

    # -------------------------------------------------------------- what came of it

    def _finish(self, session: Session, letter: Letter, error: ForwardFailed | None, now: datetime) -> None:
        row = session.get(ForwardTarget, letter.target_id)
        if row is None:
            return  # removed meanwhile, and what waited with it
        service.remember(row, error, now)
        for item in session.scalars(select(ForwardItem).where(ForwardItem.id.in_(letter.items))):
            if error is not None and error.passes and item.attempts < len(AGAIN):
                item.due_at = now + AGAIN[item.attempts]
                item.attempts += 1
            else:
                session.delete(item)
        if error is not None:
            why = reason(error.code, **error.params)
            event(
                "system.forward_failed",
                f"通知没有转发到 {row.hint}",
                level="warn",
                workspace_id=row.workspace_id,
                params={"place": row.hint},
                reason=why,
            )
