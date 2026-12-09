"""The thread that publishes jobs on official-API accounts. Platform requests run outside any
transaction; each step of a job is its own short transaction, so the job page shows progress."""

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations import official
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import OfficialTask
from thingprism.runner.protocol import ReportState

from . import service
from .service import Deps

log = logging.getLogger("thingprism.channels")

KEEP_ALIVE_EVERY = timedelta(minutes=30)


class OfficialPublisher:
    def __init__(
        self, factory: sessionmaker[Session], deps: Deps, *, workers: int = 2, every: float = 3.0
    ) -> None:
        self._factory = factory
        self.deps = deps
        self._workers = workers
        self._every = every
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="official")
        self._active: set[uuid.UUID] = set()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._kept_alive: datetime | None = None
        self._thread = threading.Thread(target=self._loop, name="official", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def kick(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("official publishing round failed")
            self._wake.wait(self._every)
            self._wake.clear()

    def tick(self) -> list[uuid.UUID]:
        """Claim what the pool can take and start it. Returns the claimed job IDs."""
        now = utcnow()
        if self._kept_alive is None or now - self._kept_alive > KEEP_ALIVE_EVERY:
            self._kept_alive = now
            with self._factory.begin() as session:
                service.keep_alive(session, self.deps, now)
        started: list[uuid.UUID] = []
        while True:
            with self._lock:
                if len(self._active) >= self._workers:
                    break
                busy = set(self._active)
            with self._factory.begin() as session:
                task = publishing.claim_official(session, exclude=busy)
            if task is None:
                break
            with self._lock:
                self._active.add(task.account_id)
            started.append(task.job_id)
            try:
                self._executor.submit(self._work, task)
            except RuntimeError:  # shutting down; the restart turns the job into awaiting confirmation
                break
        return started

    def _work(self, task: OfficialTask) -> None:
        try:
            run(self._factory, task, self.deps)
        except Exception:
            log.exception("official publishing of job %s failed", task.job_id)
        finally:
            with self._lock:
                self._active.discard(task.account_id)
            self._wake.set()


def run(factory: sessionmaker[Session], task: OfficialTask, deps: Deps) -> None:
    """Publish one claimed job and report how it ended."""
    name = platforms.platform_name(task.platform)
    submitted = False

    def end(state: ReportState, message: str, **kwargs: object) -> None:
        with factory.begin() as session:
            service.report(session, task, state, message, **kwargs)

    try:
        with factory() as session:
            try:
                cred = service.credential_for(session, task, deps)
            finally:
                session.commit()
        with factory.begin() as session:
            prepared = service.prepare(session, task, deps, cred)
            service.report(session, task, ReportState.RUNNING, f"正在通过{name}官方接口上传")

        def submitting() -> None:
            nonlocal submitted
            with factory.begin() as session:
                service.report(session, task, ReportState.SUBMITTING, f"正在通过{name}官方接口发布")
            submitted = True

        receipt = prepared.connector.publish(prepared.app, prepared.credential, prepared.post, submitting)
    except official.AuthExpired as exc:
        # The platform refused the authorization: nothing was published. Wait for re-authorizing.
        end(ReportState.LOGGED_OUT, exc.message, definite=True)
        return
    except official.Unknown as exc:
        end(ReportState.FAILED, exc.message)
        return
    except official.Rejected as exc:
        # The platform refused: nothing was published, even if it answered the final request.
        end(ReportState.FAILED, exc.message, definite=True)
        return
    except official.Failed as exc:
        end(ReportState.FAILED, exc.message, definite=True)
        return
    except official.OfficialError as exc:
        end(ReportState.FAILED, exc.message)
        return
    except AppError as exc:
        end(ReportState.FAILED, exc.message)
        return
    except Exception:
        log.exception("publishing job %s through %s failed", task.job_id, name)
        note = "，请到平台核对是否已经发出" if submitted else "，可以直接重试"
        end(ReportState.FAILED, f"通过{name}官方接口发布时出错{note}")
        return
    message = f"已通过{name}官方接口发布"
    end(ReportState.SUCCEEDED, message, receipt_url=receipt.url)
