"""Whether there is a newer version of the official tools.

A tool is installed and upgraded with a fixed command (``providers/<id>/``), and the newest version is the
one that command would get. So the npm registry is asked for it: at most once a day, and when somebody has the
tools of a computer looked for again, as far as the update check of ThingPrism itself is switched on. As soon
as one of these tools is on some computer it is asked about all of them, so nobody learns which are here.

Nobody is notified. The page says it where the tool is.
"""

import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import get_or_add, utcnow
from thingprism.integrations.providers.common import npm
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web.packages import NotAsked, newest_version
from thingprism.modules.updates import service as updates
from thingprism.runner.protocol import Kind

from . import service
from .known_tools import newer_than, newest_versions
from .models import Device, NewestTool

log = logging.getLogger("thingprism.devices")
EVERY = 600.0
"""Seconds between looks at whether it is time."""
START_DELAY = 90.0
AT_MOST = timedelta(hours=24)
BY_HAND = timedelta(minutes=1)
"""Pressed again within this long the answer is the one just fetched."""


def packages() -> dict[str, str]:
    """Tool -> the package its fixed command installs."""
    found = {provider.id: npm.package(provider.cli) for provider in registry.all()}
    return {provider: package for provider, package in found.items() if package is not None}


class NewestTools:
    """The thread that asks. ``soon``: somebody wants to know now."""

    def __init__(
        self, factory: sessionmaker[Session], ctx: updates.Context, npm_registry: str,
        *, every: float = EVERY, start_delay: float = START_DELAY,
    ) -> None:  # fmt: skip
        self._factory = factory
        self._ctx = ctx
        self._npm = npm_registry
        self._every = every
        self._start_delay = start_delay
        self._wanted = threading.Event()
        self._stop = threading.Event()

    def start(self) -> None:
        """May be started again after ``stop``: the thread before keeps the events it was stopped with."""
        self._wanted, self._stop = threading.Event(), threading.Event()
        if self._ctx.enabled:
            about = self._wanted, self._stop
            threading.Thread(target=self._loop, args=about, name="newest-tools", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wanted.set()

    def soon(self) -> None:
        self._wanted.set()

    def _loop(self, wanted: threading.Event, stop: threading.Event) -> None:
        wait = self._start_delay
        while True:
            by_hand = wanted.wait(wait)
            if stop.is_set():
                return
            wanted.clear()
            wait = self._every
            try:
                self.round(utcnow(), by_hand=by_hand)
            except Exception:
                log.exception("asking for newer tools failed")

    def round(self, now: datetime, *, by_hand: bool = False) -> None:
        """No transaction is open while the registry answers."""
        with self._factory() as session:
            due = self._due(session, now, by_hand)
        found: dict[str, str] = {}
        for provider, package in due.items():
            if self._stop.is_set():
                return
            try:
                found[provider] = newest_version(
                    self._npm, package, user_agent=self._ctx.user_agent, transport=self._ctx.transport
                )
            except NotAsked as exc:
                log.info("The newest version of a tool is not known: %s", exc)
                if not exc.reached:
                    break  # nor would it answer about the others
        if due:
            with self._factory.begin() as session:
                self._keep(session, due, found, now)

    def _due(self, session: Session, now: datetime, by_hand: bool) -> dict[str, str]:
        if not self._ctx.enabled:
            return {}
        every = BY_HAND if by_hand else updates.looks_every(session)
        if every is None:
            return {}
        known = packages()
        there = {tool.get("provider") for tools in session.scalars(select(Device.tools)) for tool in tools}
        if not there & known.keys():
            return {}
        asked = {row.provider: row.asked_at for row in session.scalars(select(NewestTool))}
        gap = every if by_hand else max(every, AT_MOST)
        return {
            provider: package
            for provider, package in known.items()
            if provider not in asked or now - asked[provider] >= gap
        }

    @staticmethod
    def _keep(session: Session, due: dict[str, str], found: dict[str, str], now: datetime) -> None:
        """What could not be asked is not asked again before its time either, and stays as it was."""
        for provider in due:
            row = get_or_add(session, NewestTool, provider, asked_at=now)
            row.asked_at, row.version = now, found.get(provider, row.version)
        session.flush()
        look_again(session, now)


def look_again(session: Session, now: datetime) -> None:
    """Before somebody is told of a newer version, their computer looks what it has: they may have upgraded it
    by hand since the last time. One that is away does so when somebody asks it to."""
    newest = newest_versions(session)
    for row in session.scalars(select(Device).where(Device.leaving_at.is_(None))):
        behind = any(newer_than(tool, newest) for tool in row.tools)
        if behind and service.is_online(row, now):
            service.send(session, row.id, Kind.DETECT, {}, None)
