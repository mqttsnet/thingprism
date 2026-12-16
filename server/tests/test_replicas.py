"""Several API processes (replicas) serving one installation: the scheduler lease, browser screens
and rate limits shared through the database, and what a takeover ends.

Each "replica" here is a second ``create_app`` on the tests' database and data folder. The lease
tests need PostgreSQL (``make test-pg``): on SQLite the server is one process and leads without it.
"""

import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from thingprism.app import create_app
from thingprism.core import lease, migrate
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine
from thingprism.core.lease import ServerLease
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.hub import DatabaseHub, MemoryHub
from thingprism.modules.accounts.models import BrowserScreen, BrowserSession
from thingprism.modules.dispatch import embedded
from thingprism.modules.publishing.models import PublishAttempt
from thingprism.runner.protocol import FrameMeta, InputAction

from .conftest import use_csrf
from .test_accounts import Viewer
from .test_publishing import Desk

ON_POSTGRES = os.environ.get("THINGPRISM_TEST_DATABASE_URL", "").startswith("postgresql")
only_postgres = pytest.mark.skipif(
    not ON_POSTGRES,
    reason="PostgreSQL only: on SQLite the server is a single process, which runs the scheduled work "
    "without the lease and keeps browser screens in its memory",
)


@pytest.fixture
def replica(settings: Settings) -> Iterator[FastAPI]:
    """Another API process of the installation: same database, same data volume."""
    other = create_app(settings)
    yield other
    other.state.engine.dispose()


def _until(condition: Callable[[], bool], timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def _alive(name: str) -> int:
    return sum(1 for thread in threading.enumerate() if thread.name == name and thread.is_alive())


# ---------------------------------------------------------------- the lease


def test_the_lease_is_renewed_by_its_holder_and_taken_over_when_it_runs_out(app: FastAPI) -> None:
    factory: sessionmaker[Session] = app.state.session_factory
    ttl = timedelta(seconds=30)
    start = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)

    def claim(holder: str, at: datetime) -> bool:
        with factory.begin() as session:
            return lease.claim(session, "test", holder, ttl=ttl, now=at)

    def row() -> ServerLease:
        with factory() as session:
            return session.get_one(ServerLease, "test")

    assert claim("a", start)
    assert not claim("b", start + timedelta(seconds=1))
    assert claim("a", start + timedelta(seconds=10))  # renewed
    renewed = row()
    assert renewed.holder == "a" and renewed.acquired_at == start
    assert renewed.expires_at == start + timedelta(seconds=40)
    assert not claim("b", start + timedelta(seconds=39))
    # The holder stopped renewing: once the lease has run out, another process takes it.
    assert claim("b", start + timedelta(seconds=40))
    taken = row()
    assert taken.holder == "b" and taken.acquired_at == start + timedelta(seconds=40)
    assert not claim("a", start + timedelta(seconds=41))
    # Given up on shutdown: taken over at once.
    with factory.begin() as session:
        lease.release(session, "test", "b", start + timedelta(seconds=42))
    assert claim("a", start + timedelta(seconds=43))


def test_a_single_server_leads_from_the_start(app: FastAPI, client: TestClient) -> None:
    """Personal mode (SQLite) is one process: it runs the scheduled work from start to stop, as
    before, without the lease."""
    leadership = app.state.leadership
    assert leadership.leading
    assert leadership.shared == ON_POSTGRES
    if not ON_POSTGRES:
        with app.state.session_factory() as session:
            assert session.scalars(select(ServerLease)).all() == []


class Started:
    """Replicas whose lifespan runs (as ``uvicorn`` would run them), stopped in any order."""

    def __init__(self) -> None:
        self._open: dict[int, TestClient] = {}

    def start(self, app: FastAPI) -> None:
        client = TestClient(app)
        client.__enter__()
        self._open[id(app)] = client

    def stop(self, app: FastAPI) -> None:
        self._open.pop(id(app)).__exit__(None, None, None)

    def stop_all(self) -> None:
        for client in list(self._open.values()):
            client.__exit__(None, None, None)
        self._open.clear()


@only_postgres
def test_one_replica_runs_the_scheduled_work_and_another_takes_over(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    quick = settings.model_copy(update={"scheduler_lease_seconds": 1.2})
    first, second = create_app(quick), create_app(quick)
    started = Started()
    try:
        started.start(first)
        started.start(second)
        a, b = first.state.leadership, second.state.leadership
        assert a.leading and not b.leading
        with first.state.session_factory() as session:
            assert session.get_one(ServerLease, lease.SCHEDULER).holder == a.holder
        time.sleep(4 * a.every)  # several renewals later
        assert a.leading and not b.leading
        _until(lambda: _alive("mailer") == 1 and _alive("dispatch-sweeper") == 1)

        # A clean shutdown gives the lease up: the other replica takes over at its next look.
        started.stop(first)
        assert not a.leading
        _until(lambda: b.leading, timeout=4 * b.every + 1)
        _until(lambda: _alive("mailer") == 1 and _alive("dispatch-sweeper") == 1)

        # Started again, it waits while the other holds the lease.
        started.start(first)
        a = first.state.leadership
        assert not a.leading

        # The holder loses the database (or freezes): it stops before its lease runs out, and the
        # other takes over only once it has. They never run the work together.
        def unreachable() -> bool:
            raise RuntimeError("database unreachable")

        monkeypatch.setattr(b, "_claim", unreachable)
        overlap = False
        deadline = time.monotonic() + 10
        while not a.leading:
            overlap = overlap or (a.leading and b.leading)
            assert time.monotonic() < deadline, "no takeover"
            time.sleep(0.01)
        assert not b.leading and not overlap
        with first.state.session_factory() as session:
            assert session.get_one(ServerLease, lease.SCHEDULER).holder == a.holder

        # Back on the database, it finds the lease taken and stays on standby.
        monkeypatch.undo()
        time.sleep(4 * b.every)
        assert a.leading and not b.leading
        _until(lambda: _alive("mailer") == 1)
    finally:
        started.stop_all()
        first.state.engine.dispose()
        second.state.engine.dispose()


@only_postgres
def test_replicas_starting_together_migrate_once(new_database: Callable[[], str]) -> None:
    url = new_database()
    errors: list[BaseException] = []

    def start() -> None:
        engine = create_db_engine(url)
        try:
            migrate.upgrade(engine)
        except BaseException as exc:  # reported by the assertion below
            errors.append(exc)
        finally:
            engine.dispose()

    threads = [threading.Thread(target=start) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    engine = create_db_engine(url)
    assert migrate.current_revision(engine) == migrate.head_revision(url)
    engine.dispose()


@pytest.fixture
def new_database(database_url: str) -> Iterator[Callable[[], str]]:
    """The URL of a new, empty PostgreSQL database, dropped afterwards."""
    admin = create_db_engine(database_url).execution_options(isolation_level="AUTOCOMMIT")
    made: list[str] = []

    def make() -> str:
        name = f"replicas_{uuid.uuid4().hex[:12]}"
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        made.append(name)
        return make_url(database_url).set(database=name).render_as_string(hide_password=False)

    yield make
    with admin.connect() as connection:
        for name in made:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


# ---------------------------------------------------------------- browser screens


@pytest.fixture
def viewer(app: FastAPI, client: TestClient, workspace_id: str) -> Viewer:
    return Viewer(app, client, workspace_id)


def test_the_hub_follows_the_database(app: FastAPI, replica: FastAPI) -> None:
    kind = DatabaseHub if ON_POSTGRES else MemoryHub
    assert isinstance(app.state.session_hub, kind) and isinstance(replica.state.session_hub, kind)


@pytest.fixture
def shared_screens(app: FastAPI, replica: FastAPI) -> Iterator[None]:
    """Both processes keep the screens in the database. On SQLite a server keeps them in its memory
    (one process); the database hub is tried there too."""
    previous = app.state.session_hub
    if not ON_POSTGRES:
        app.state.session_hub = DatabaseHub()
        replica.state.session_hub = DatabaseHub()
    try:
        yield
    finally:
        app.state.session_hub = previous


@pytest.mark.usefixtures("shared_screens")
def test_screens_and_input_reach_every_replica(app: FastAPI, replica: FastAPI, viewer: Viewer) -> None:
    """The runner talks to one replica, the member's browser to another."""
    base = viewer.base
    member = TestClient(replica)
    member.cookies.update(viewer.client.cookies)
    use_csrf(member)

    sid = viewer.start().json()["id"]
    assert viewer.runner.next() is not None
    assert member.get(f"{base}/browser-sessions/{sid}/frame").status_code == 204
    # The member watched through the other replica: the runner is told to send frames quickly.
    assert viewer.runner.frame(sid, logged_in=False) == {"actions": [], "closed": False, "watching": True}
    frame = member.get(f"{base}/browser-sessions/{sid}/frame")
    assert frame.status_code == 200 and frame.content == b"\xff\xd8\xff\xe0frame"
    seq = int(frame.headers["x-frame-seq"])
    assert member.get(f"{base}/browser-sessions/{sid}/frame", params={"after": seq}).status_code == 204
    state = member.get(f"{base}/browser-sessions/{sid}").json()
    assert state["page_title"] == "creator" and state["frame_seq"] == seq

    actions = [{"type": "click", "x": 0.5, "y": 0.25}, {"type": "text", "text": "13800000000"}]
    assert member.post(f"{base}/browser-sessions/{sid}/input", json={"actions": actions}).status_code == 204
    enter = member.post(
        f"{base}/browser-sessions/{sid}/input", json={"actions": [{"type": "key", "key": "Enter"}]}
    )
    assert enter.status_code == 204
    ack = viewer.runner.frame(sid, logged_in=True)
    assert [a["type"] for a in ack["actions"]] == ["click", "text", "key"]
    assert viewer.runner.frame(sid)["actions"] == []  # handed over once

    assert member.post(f"{base}/browser-sessions/{sid}/close").json()["status"] == "closed"
    assert viewer.runner.frame(sid)["closed"] is True
    viewer.runner.end(sid, reason="done", logged_in=True)
    with app.state.session_factory() as session:
        assert session.get(BrowserScreen, uuid.UUID(sid)) is None


def test_pending_input_is_bounded_and_ended_sessions_are_pruned(app: FastAPI, viewer: Viewer) -> None:
    hub = DatabaseHub()
    sid = uuid.UUID(viewer.start().json()["id"])
    with app.state.session_factory.begin() as session:
        hub.add_input(session, sid, [InputAction(type="text", text=str(n)) for n in range(250)])
    with app.state.session_factory.begin() as session:
        actions, closed, watching = hub.push_frame(session, sid, b"\xff\xd8", FrameMeta(title="t"))
    assert [a.text for a in actions] == [str(n) for n in range(50, 250)] and not closed and watching
    with app.state.session_factory.begin() as session:
        session.execute(update(BrowserSession).where(BrowserSession.id == sid).values(status="closed"))
        hub.prune(session)
    with app.state.session_factory() as session:
        assert session.get(BrowserScreen, sid) is None


# ---------------------------------------------------------------- rate limits


def test_sign_up_limits_hold_across_replicas(app: FastAPI, replica: FastAPI) -> None:
    for _ in range(10):
        app.state.signup_limits["register"].hit("register:testclient")
    assert replica.state.signup_limits["register"].wait("register:testclient") > 3500
    refused = TestClient(replica).post(
        "/api/register",
        json={"email": "new.person@example.com", "display_name": "New", "password": "new person password"},
    )
    assert refused.status_code == 429 and refused.json()["error"]["code"] == "signup_limit"
    assert replica.state.signup_limits["register"].wait("register:elsewhere") == 0
    assert replica.state.signup_limits["code"].wait("code:testclient") == 0


# ---------------------------------------------------------------- takeover


def test_a_takeover_ends_what_ran_in_the_stopped_process(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    """Team mode: the previous holder's own runner and official-API publishing stop with it, remote
    runners carry on. SQLite (one process): everything that was running ends, as before."""
    factory: sessionmaker[Session] = app.state.session_factory
    desk = Desk(app, client, workspace_id)
    account = desk.account("主号")
    job = desk.publish(account["id"]).json()["jobs"][0]
    assert desk.runner.next() is not None
    with factory.begin() as session:
        here = accounts.embedded_runner(session, uuid.UUID(workspace_id)).id
        on_remote = BrowserSession(
            workspace_id=uuid.UUID(workspace_id),
            account_id=uuid.UUID(account["id"]),
            runner_id=uuid.UUID(desk.runner_id),
            kind="takeover",
            status="open",
        )
        on_this_server = BrowserSession(
            workspace_id=uuid.UUID(workspace_id),
            account_id=uuid.UUID(account["id"]),
            runner_id=here,
            kind="login",
            status="open",
        )
        session.add_all([on_remote, on_this_server])

    def status(session_id: uuid.UUID) -> str:
        with factory() as session:
            return session.get_one(BrowserSession, session_id).status

    embedded.recover(factory, everything=False)
    assert status(on_this_server.id) == "failed" and status(on_remote.id) == "open"
    assert desk.job(job["id"])["status"] == "running"

    # Published by the server itself (official API): it stopped with the process.
    with factory.begin() as session:
        session.execute(update(PublishAttempt).values(runner_id=None))
    embedded.recover(factory, everything=False)
    assert desk.job(job["id"])["status"] == "awaiting_confirmation"

    embedded.recover(factory, everything=True)
    assert status(on_remote.id) == "failed"


def test_replicas_share_the_setup_token(settings: Settings, tmp_path: Path) -> None:
    """Without THINGPRISM_SETUP_TOKEN, replicas on one data volume all accept the first one's token,
    whichever of them the setup page reaches."""
    shared = settings.model_copy(update={"data_dir": tmp_path, "setup_token": None})
    first, second = create_app(shared), create_app(shared)
    try:
        token = (tmp_path / "setup-token").read_text().strip()
        assert first.state.setup_token == second.state.setup_token == token
    finally:
        first.state.engine.dispose()
        second.state.engine.dispose()
