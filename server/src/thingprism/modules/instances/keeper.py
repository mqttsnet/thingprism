"""The background thread of the windows: what has to happen without anybody asking for it."""

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.pools import service as pools

from . import actions, counting, history, moving, service, telling, temporary

log = logging.getLogger("thingprism.instances")

Job = Callable[[Session, datetime], None]


def _late_commands(session: Session, now: datetime) -> None:
    devices.sweep(session, now)
    devices.leaving.forget_lost(session, now)


def _look_after_pools(session: Session, now: datetime) -> None:
    for workspace_id in service.touch_accounts(session, now):
        pools.review(session, workspace_id, now)


def _reachable(session: Session, now: datetime) -> list[Device]:
    rows = session.scalars(select(Device).where(Device.leaving_at.is_(None)))
    return [d for d in rows if devices.is_online(d, now)]


def _count_tokens(session: Session, now: datetime) -> None:
    for device in _reachable(session, now):
        counting.ask(session, device)


def _list_conversations(session: Session, now: datetime) -> None:
    for device in _reachable(session, now):
        history.ask(session, device.id)
    history.forget_old(session, now)


JOBS: tuple[tuple[str, timedelta, Job], ...] = (
    ("late commands", timedelta(seconds=10), _late_commands),
    ("conversations on their way", timedelta(seconds=5), moving.look_after),
    ("pools", timedelta(seconds=60), _look_after_pools),
    ("tokens", timedelta(minutes=2), _count_tokens),
    ("conversations", timedelta(minutes=3), _list_conversations),
    ("temporary windows", timedelta(hours=1), temporary.tidy),
    ("lost computers", timedelta(seconds=30), telling.lost_computers),
)


class InstanceKeeper:
    def __init__(self, factory: sessionmaker[Session], *, box: SecretBox, period: float = 5.0) -> None:
        actions.configure(box=box)
        self._factory = factory
        self._period = period
        self._stop = threading.Event()
        self._done: dict[str, datetime] = {}
        self._thread = threading.Thread(target=self._run, name="instances", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._period):
            self.tick(utcnow())

    def tick(self, now: datetime) -> None:
        """Every job whose time has come, each in a transaction of its own: one that fails does not hold
        up the others."""
        for name, every, job in JOBS:
            if name in self._done and now - self._done[name] < every:
                continue
            self._done[name] = now
            try:
                with self._factory.begin() as session:
                    job(session, now)
            except Exception:
                log.exception("%s failed", name)
