"""Looks once a day whether the skills from GitHub have a newer version.

It only looks: a skill is instructions for a model and may bring scripts, so a new version is put in
place when the user says so. Where update checks are switched off for the installation, this is too.
"""

import logging
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timedelta

import httpx2
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.trace import event
from thingprism.integrations.toolkit import github
from thingprism.integrations.toolkit.editing import EditFailed

from .models import ToolkitItem
from .reasons import reason

log = logging.getLogger("thingprism.toolkit")

EVERY = 3600.0
START_DELAY = 120.0
LOOK_AGAIN = timedelta(days=1)
AT_ONCE = 20
"""GitHub answers a stranger sixty times an hour; other programs here may want some of these."""


class SkillUpdates:
    def __init__(
        self,
        factory: sessionmaker[Session],
        *,
        enabled: bool = True,
        transport: httpx2.BaseTransport | None = None,
        every: float = EVERY,
        start_delay: float = START_DELAY,
    ) -> None:
        self._factory = factory
        self._enabled = enabled
        self._transport = transport
        self._every = every
        self._start_delay = start_delay
        self._stop = threading.Event()

    def start(self) -> None:
        self._stop.clear()
        if self._enabled:
            threading.Thread(target=self._loop, name="skill-updates", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        delay = self._start_delay
        while not self._stop.wait(delay):
            delay = self._every
            try:
                self.round(utcnow())
            except Exception:
                log.exception("looking for newer skills failed")

    def round(self, now: datetime) -> None:
        """The same skill on several computers is asked for once."""
        for place, ids in list(self._due(now).items())[:AT_ONCE]:
            if self._stop.is_set():
                return
            try:
                commit = github.latest(place, transport=self._transport)
            except EditFailed as exc:
                if exc.code in ("toolkit_repo_limit", "toolkit_repo_unreachable"):
                    log.info("GitHub cannot be asked now (%s); the next round goes on", exc.code)
                    return
                self._keep(ids, now, None)
                self._tell(ids, exc.code)
                continue
            self._keep(ids, now, commit)

    def _due(self, now: datetime) -> dict[github.Place, list[uuid.UUID]]:
        found: dict[github.Place, list[uuid.UUID]] = defaultdict(list)
        with self._factory() as session:
            rows = session.scalars(
                select(ToolkitItem)
                .where(
                    ToolkitItem.kind == "skill",
                    or_(ToolkitItem.checked_at.is_(None), ToolkitItem.checked_at < now - LOOK_AGAIN),
                )
                .order_by(ToolkitItem.checked_at, ToolkitItem.id)
            )
            for row in rows:
                if row.origin:
                    place = github.Place(row.origin["repo"], row.origin["path"], row.origin["ref"])
                    found[place].append(row.id)
        return found

    def _keep(self, ids: list[uuid.UUID], now: datetime, commit: str | None) -> None:
        with self._factory.begin() as session:
            for row in session.scalars(select(ToolkitItem).where(ToolkitItem.id.in_(ids))):
                row.checked_at = now
                if commit is not None and row.origin:
                    row.update_to = commit[:7] if commit != row.origin["commit"] else None

    def _tell(self, ids: list[uuid.UUID], code: str) -> None:
        with self._factory() as session:
            for row in session.scalars(select(ToolkitItem).where(ToolkitItem.id.in_(ids))):
                event(
                    "toolkit.update_check_failed",
                    f"没有查到技能「{row.title or row.name}」的新版本",
                    level="warn",
                    workspace_id=row.workspace_id,
                    refs={"toolkit_item_id": row.id},
                    params={"name": row.title or row.name},
                    reason=reason(code),
                )
