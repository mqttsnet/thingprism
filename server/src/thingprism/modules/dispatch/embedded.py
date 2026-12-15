"""The runner inside the server process (personal mode): one agent per workspace's embedded
runner, talking to the dispatch service directly instead of over HTTP."""

import logging
import threading
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from thingprism import __version__
from thingprism.core.crypto import SecretBox
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import SessionHub
from thingprism.modules.media import service as media
from thingprism.modules.publishing import service as publishing
from thingprism.runner.agent import Agent
from thingprism.runner.link import LinkError
from thingprism.runner.protocol import (
    Ack,
    FrameAck,
    FrameMeta,
    Hello,
    NextIn,
    NextOut,
    Report,
    SessionEnd,
    Welcome,
)

from . import service

log = logging.getLogger("thingprism.runner")


class EmbeddedLink:
    def __init__(
        self,
        factory: sessionmaker[Session],
        runner_id: uuid.UUID,
        *,
        box: SecretBox,
        hub: SessionHub,
        store: LocalBlobStore,
        check_url: str,
    ) -> None:
        self._factory = factory
        self._runner_id = runner_id
        self._box = box
        self._hub = hub
        self._store = store
        self._check_url = check_url

    def hello(self, data: Hello) -> Welcome:
        with self._factory() as session:
            welcome = service.hello(session, self._runner_id, data, self._check_url)
            session.commit()
            return welcome

    def next(self, data: NextIn) -> NextOut:
        with self._factory() as session:
            task = service.next_task(session, self._runner_id, data, box=self._box, check_url=self._check_url)
            session.commit()
        if task is None and data.capacity:
            # Nothing to do: wait a little, like the HTTP long poll does.
            threading.Event().wait(min(data.wait_seconds, 1.0))
        return NextOut(task=task)

    def report(self, attempt_id: uuid.UUID, data: Report) -> Ack:
        with self._factory() as session:
            ack = publishing.report(session, self._runner_id, attempt_id, data)
            session.commit()
            return ack

    def blob(self, sha256: str, cache_dir: Path) -> Path:
        try:
            return media.blob_path(self._store, sha256)
        except Exception as exc:
            raise LinkError(str(exc)) from exc

    def frame(self, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta) -> FrameAck:
        with self._factory() as session:
            ack = service.frame(session, self._hub, self._runner_id, session_id, jpeg, meta)
            session.commit()
            return ack

    def end_session(self, session_id: uuid.UUID, data: SessionEnd) -> None:
        with self._factory() as session:
            service.end_session(session, self._hub, self._runner_id, session_id, data)
            session.commit()


class EmbeddedRunners:
    """Starts an agent for every embedded runner row (one per workspace), now and as new ones appear."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        *,
        data_dir: Path,
        box: SecretBox,
        hub: SessionHub,
        store: LocalBlobStore,
        check_url: str,
        max_browsers: int,
        origins: dict[str, str] | None,
    ) -> None:
        self._factory = factory
        self._data_dir = data_dir
        self._box = box
        self._hub = hub
        self._store = store
        self._check_url = check_url
        self._max_browsers = max_browsers
        self._origins = origins
        self._stop = threading.Event()
        self._agents: dict[uuid.UUID, threading.Thread] = {}
        self._thread = threading.Thread(target=self._watch, name="embedded-runners", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _watch(self) -> None:
        while not self._stop.is_set():
            try:
                with self._factory() as session:
                    ids = accounts.ensure_embedded_runners(session)
                    session.commit()
                for runner_id in ids:
                    if runner_id in self._agents and self._agents[runner_id].is_alive():
                        continue
                    link = EmbeddedLink(
                        self._factory,
                        runner_id,
                        box=self._box,
                        hub=self._hub,
                        store=self._store,
                        check_url=self._check_url,
                    )
                    agent = Agent(
                        link,
                        self._data_dir,
                        version=__version__,
                        max_browsers=self._max_browsers,
                        origins=self._origins,
                        name=f"embedded-{str(runner_id)[:8]}",
                    )
                    thread = threading.Thread(
                        target=agent.run, args=(self._stop,), name=agent.name, daemon=True
                    )
                    thread.start()
                    self._agents[runner_id] = thread
            except Exception:
                log.exception("embedded runners: could not start")
            # Short, so a workspace made a moment ago has its runner online before anyone adds an account.
            self._stop.wait(2)


class Sweeper:
    """Every few seconds: interrupted jobs and abandoned browser sessions (see ``service.sweep``)."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        hub: SessionHub,
        every: float = 15.0,
        *,
        check_lead: timedelta | None = None,
    ) -> None:
        self._factory = factory
        self._hub = hub
        self._every = every
        self._check_lead = check_lead
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="dispatch-sweeper", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._every):
            try:
                with self._factory() as session:
                    service.sweep(session, self._hub, check_lead=self._check_lead)
                    session.commit()
            except Exception:
                log.exception("dispatch sweep failed")


def recover(factory: sessionmaker[Session], *, everything: bool) -> None:
    """When this process takes over the scheduled work (at startup, or from a replica that stopped):
    the jobs that were running in the previous process become awaiting confirmation and its browser
    sessions end. Those are the ones on this server's runner and those it published through official
    APIs. ``everything`` (SQLite, one process whose screens were in its memory): remote runners' too.
    In team mode remote runners carry on: another replica answers their reports and frames."""
    with factory() as session:
        runners = None if everything else accounts.embedded_runner_ids(session)
        jobs = publishing.recover_after_restart(session, runners)
        sessions = accounts.recover_sessions(session, runners)
        session.commit()
    if jobs or sessions:
        log.warning(
            "After the restart: %d running job(s) need review, %d browser session(s) ended", jobs, sessions
        )
