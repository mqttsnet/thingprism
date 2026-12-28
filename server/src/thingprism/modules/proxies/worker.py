"""Checks proxies in the background: on schedule, and at once when somebody asks for it.

The checks run on a few threads of their own. What a page waits for (a proxy just added) goes the same
way, so there is one path for all checks and never two at the same time for one proxy.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable, Collection
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import timedelta
from typing import Any

import httpx2
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.proxies.device import CheckResult, check_endpoint
from thingprism.integrations.web import AddressRule

from . import checks, expiring
from .checks import Task

log = logging.getLogger("thingprism.proxies")

EVERY = 20.0
"""Seconds between looks at what is due."""
START_DELAY = 15.0
PARALLEL = 6
PER_ROUND = 60
ASLEEP = 120.0
"""A round this late means the computer slept: wait until its network is back."""
PRUNE_EVERY = timedelta(hours=1)

Prober = Callable[..., CheckResult]
"""``check_endpoint``; tests put their own in its place."""


class ProxyMonitor:
    def __init__(
        self,
        factory: sessionmaker[Session],
        box: SecretBox,
        check_url: str,
        *,
        probe: Prober = check_endpoint,
        addresses: AddressRule | None = None,
        transport: httpx2.BaseTransport | None = None,
        every: float = EVERY,
        start_delay: float = START_DELAY,
    ) -> None:
        self.probe = probe
        self._addresses = addresses or AddressRule()
        self.transport = transport
        """For the questions about IP quality."""
        self._factory = factory
        self._box = box
        self._check_url = check_url
        self._every = every
        self._start_delay = start_delay
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._running: dict[uuid.UUID, Future[None]] = {}
        self._pool: ThreadPoolExecutor | None = None
        self._pruned = utcnow() - PRUNE_EVERY

    def start(self) -> None:
        """May be started again after ``stop``."""
        self._stop.clear()
        threading.Thread(target=self._loop, name="proxy-monitor", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            pool, self._pool = self._pool, None
            self._running.clear()
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)

    # -------------------------------------------------------------- asking for checks

    def check(self, proxy_ids: Collection[uuid.UUID], *, seconds: float = 0, by_user: bool = True) -> None:
        """Check these now and wait up to ``seconds`` for the answers. Whoever asks has to have
        committed before, since the checks read the proxies themselves."""
        with self._factory.begin() as session:
            tasks = checks.plan(session, self._box, proxy_ids, look_up_exit=True if by_user else None)
            for task in tasks:
                if task.device_id is not None:
                    checks.ask_device(session, task, self._check_url)
        futures = [self._submit(task) for task in tasks if task.device_id is None]
        if seconds and futures:
            wait(futures, timeout=seconds)

    def _submit(self, task: Task) -> Future[None]:
        with self._lock:
            running = self._running.get(task.proxy_id)
            if running is not None and not running.done():
                return running
            if self._pool is None:
                self._pool = ThreadPoolExecutor(PARALLEL, thread_name_prefix="proxy-check")
            future = self._pool.submit(self._one, task)
            self._running[task.proxy_id] = future
            return future

    def _one(self, task: Task) -> None:
        try:
            result = self._ask(task.endpoint, look_up_exit=task.look_up_exit)
            with self._factory.begin() as session:
                checks.record(session, task.proxy_id, result, looked_up=task.look_up_exit)
            self._quality([task.proxy_id])
        except Exception:
            log.exception("a proxy check failed")
        finally:
            with self._lock:
                self._running.pop(task.proxy_id, None)

    def look(self, endpoint: ProxyEndpoint) -> CheckResult:
        """Where a proxy that is not saved yet comes out. Waits for the answer."""
        return self._ask(endpoint, look_up_exit=True)

    def _ask(self, endpoint: ProxyEndpoint, *, look_up_exit: bool) -> CheckResult:
        hosts = list(checks.targets().values())
        endpoint = replace(endpoint, addresses=self._addresses)
        return self.probe(endpoint, hosts, look_up_exit=look_up_exit, check_url=self._check_url)

    def _quality(self, proxy_ids: Collection[uuid.UUID]) -> None:
        with self._factory() as session:
            wanted = checks.quality_wanted(session, proxy_ids, utcnow())
        for ip, source in wanted:
            answer = checks.look_up_quality(ip, source, self.transport)
            with self._factory.begin() as session:
                checks.record_quality(session, ip, source, answer)

    # -------------------------------------------------------------- on schedule

    def _loop(self) -> None:
        delay, last = self._start_delay, time.time()
        while not self._stop.wait(delay):
            late = time.time() - last - delay
            delay, last = self._every, time.time()
            if late > ASLEEP:
                continue
            try:
                self.round()
            except Exception:
                log.exception("a round of proxy checks failed")

    def round(self) -> None:
        now = utcnow()
        with self._factory() as session:
            due: list[Any] = checks.due(session, now)[:PER_ROUND]
        if due:
            self.check(due, by_user=False)
        if now - self._pruned > PRUNE_EVERY:
            self._pruned = now
            with self._factory.begin() as session:
                checks.prune(session, now)
                expiring.tell(session, now)
