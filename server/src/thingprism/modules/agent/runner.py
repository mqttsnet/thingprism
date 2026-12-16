"""The thread that moves AI tasks forward (see ``service``): it starts scheduled tasks, claims queued
ones and works each in a small pool until it waits for a member or ends. Model requests are made
outside any transaction. It runs in the process holding the scheduler lease (``core/lease.py``)."""

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.integrations.llm import LLMError
from thingprism.integrations.llm.tools import chat_with_tools

from . import service
from .service import Deps

log = logging.getLogger("thingprism.agent")


class AgentRunner:
    def __init__(
        self, factory: sessionmaker[Session], deps: Deps, *, workers: int = 3, every: float = 5.0
    ) -> None:
        self._factory = factory
        self.deps = deps
        self._workers = workers
        self._every = every
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="agent")
        self._active: set[uuid.UUID] = set()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="agent", daemon=True)

    def start(self) -> None:
        with self._factory.begin() as session:
            requeued = service.recover(session)
        if requeued:
            log.info("%s AI tasks continue after the restart", requeued)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def kick(self) -> None:
        """Look for work now (a task was created, approved or continued)."""
        self._wake.set()

    def busy(self) -> bool:
        with self._lock:
            return bool(self._active)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("agent round failed")
            self._wake.wait(self._every)
            self._wake.clear()

    def tick(self) -> int:
        """Start due schedules and claim what the pool can take. Returns how many tasks started."""
        now = utcnow()
        with self._lock:
            active = set(self._active)
        with self._factory.begin() as session:
            service.start_due_schedules(session, now, self.deps.box)
            service.requeue_stale(session, now, active)
            claimed = service.claim(session, now, self._workers - len(active))
        for task_id in claimed:
            with self._lock:
                self._active.add(task_id)
            try:
                self._executor.submit(self._work, task_id)
            except RuntimeError:  # shutting down
                with self._lock:
                    self._active.discard(task_id)
                with self._factory.begin() as session:
                    service.interrupted(session, task_id)
        return len(claimed)

    def _work(self, task_id: uuid.UUID) -> None:
        try:
            self._steps(task_id)
        except Exception:
            log.exception("AI task %s failed", task_id)
            with self._factory.begin() as session:
                service.model_failed(session, task_id, "internal", "任务执行时出现意外错误，可以追加要求重试")
        finally:
            with self._lock:
                self._active.discard(task_id)
            self._wake.set()

    def _steps(self, task_id: uuid.UUID) -> None:
        while True:
            if self._stop.is_set():
                # Stopped (shutdown, or another process took the scheduled work over): the task stays
                # running until the process that runs the work next puts it back in the queue
                # (``service.recover``). Writing it here could race that process, which may have
                # picked it up already.
                return
            with self._factory.begin() as session:
                request = service.advance(session, task_id, self.deps)
            if request is None:
                return
            started = time.perf_counter()
            try:
                answer = chat_with_tools(
                    request.endpoint,
                    request.messages,
                    request.tools,
                    temperature=service.TEMPERATURE,
                    transport=self.deps.outbound.transport,
                )
            except LLMError as exc:
                if exc.detail:
                    log.info("model request failed (%s, %s): %s", exc.kind, exc.status, exc.detail)
                if self._stop.is_set():
                    return
                with self._factory.begin() as session:
                    service.model_failed(session, task_id, f"model_{exc.kind}", exc.message)
                return
            if self._stop.is_set():
                return  # the answer is dropped; the request is made again when the task goes on
            with self._factory.begin() as session:
                service.record_answer(
                    session, task_id, answer, duration_ms=int((time.perf_counter() - started) * 1000)
                )
