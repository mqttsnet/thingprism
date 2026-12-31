"""One process serves an installation. For a moment two are there: who does the background work then
(``core.lease``)."""

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.lease import Leadership, ServerLease, claim, release


@pytest.fixture
def session_factory(app: FastAPI) -> sessionmaker[Session]:
    return app.state.session_factory


def test_scheduler_lease_handover_and_expiry(session_factory: sessionmaker[Session]) -> None:
    now = utcnow()
    ttl = timedelta(seconds=30)
    with session_factory.begin() as session:
        assert claim(session, "scheduler", "replica-a", ttl=ttl, now=now) is True
        assert claim(session, "scheduler", "replica-b", ttl=ttl, now=now) is False
        # Clean release lets replica-b take over immediately.
        release(session, "scheduler", "replica-a", now)
        assert claim(session, "scheduler", "replica-b", ttl=ttl, now=now) is True
        # After lease expires (simulating crash), replica-a takes over.
        assert claim(session, "scheduler", "replica-a", ttl=ttl, now=now + ttl) is True
        row = session.get(ServerLease, "scheduler")
        assert row is not None and row.holder == "replica-a"


def test_leadership_starts_and_stops_single_leader(session_factory: sessionmaker[Session]) -> None:
    events: list[str] = []

    def make(tag: str) -> Leadership:
        def lead():
            events.append(f"start:{tag}")
            return lambda: events.append(f"stop:{tag}")

        return Leadership(session_factory, lead, shared=True, ttl=30.0)

    first, second = make("a"), make("b")
    first.beat()
    second.beat()
    assert first.leading is True and second.leading is False
    assert events == ["start:a"]

    first.stop()
    second.beat()
    assert first.leading is False and second.leading is True
    assert events == ["start:a", "stop:a", "start:b"]
    second.stop()
    assert events == ["start:a", "stop:a", "start:b", "stop:b"]


def test_a_second_server_that_stays_is_said_in_the_log(
    session_factory: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    first, second = (Leadership(session_factory, lambda: lambda: None, shared=True, ttl=t) for t in (30, 0))

    def said() -> list[str]:
        return [r.message for r in caplog.records if r.name == "thingprism.lease" and r.levelname == "ERROR"]

    first.beat()
    second.beat()
    assert not said(), "an upgrade has two for a moment"
    second.beat()
    second.beat()
    assert len(said()) == 1 and "Only one can" in said()[0]
    first.stop()


def test_the_work_goes_on_after_the_lease_was_lost(app: FastAPI, client: TestClient) -> None:
    """A database that is away for half a minute takes the lease along; then the same process has it again."""
    leadership: Leadership = app.state.leadership
    assert leadership.leading
    leadership._finish()
    assert not leadership.leading
    leadership._begin()
    assert leadership.leading, "every worker can be started a second time"
