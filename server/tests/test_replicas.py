"""One process serves an installation. For a moment two are there: who does the background work then
(``core.lease``), what a restart does not forget, and that nothing of a killed process stays in the way."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.lease import Leadership, ServerLease, claim, release
from thingprism.core.live import Changed, Channel, LiveRelay, Told
from thingprism.core.ratelimit import RateLimitHit, SharedRateLimit
from thingprism.modules.gateway.models import GatewayInFlight
from thingprism.modules.gateway.running import REQUESTS

from .hub import Hub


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


def test_a_killed_server_leaves_no_account_busy(hub: Hub) -> None:
    account_id = hub.account("Key", provider="openai")
    with hub.session() as session:
        session.add(
            GatewayInFlight(
                request_id=uuid.uuid4(), workspace_id=hub.ws, app_id=uuid.uuid4(), account_id=account_id,
                replica_id="killed", started_at=utcnow() - timedelta(minutes=2),
            )
        )  # fmt: skip
    assert REQUESTS.busy_accounts(hub.ws) == {}


def test_an_address_that_never_comes_back_is_forgotten(session_factory: sessionmaker[Session]) -> None:
    limit = SharedRateLimit(2, 60, bucket="signup_test", factory=session_factory, shared=True)
    limit.reset()
    limit.hit("198.51.100.7")
    with session_factory.begin() as session:
        session.scalars(select(RateLimitHit)).one().at = utcnow() - timedelta(minutes=2)
    limit.hit("198.51.100.8")
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(RateLimitHit)) == 1
    limit.reset()


def test_shared_rate_limit_counts_across_replicas(session_factory: sessionmaker[Session]) -> None:
    replica_a = SharedRateLimit(2, 60, bucket="signup_test", factory=session_factory, shared=True)
    replica_b = SharedRateLimit(2, 60, bucket="signup_test", factory=session_factory, shared=True)
    replica_a.reset()

    assert replica_a.wait("198.51.100.1") == 0
    replica_a.hit("198.51.100.1")
    assert replica_b.wait("198.51.100.1") == 0
    replica_b.hit("198.51.100.1")
    # Both replicas now see the bucket is full.
    assert replica_a.wait("198.51.100.1") > 0
    assert replica_b.wait("198.51.100.1") > 0


def test_live_relay_delivers_between_replicas_without_self_echo(
    session_factory: sessionmaker[Session],
) -> None:
    ws = uuid.uuid4()
    chan_a, chan_b = Channel(), Channel()
    relay_a = LiveRelay(session_factory, chan_a)
    relay_b = LiveRelay(session_factory, chan_b)
    chan_a.attach_relay(relay_a)
    chan_b.attach_relay(relay_b)

    async def scenario() -> None:
        async with chan_a.listen(ws) as listener_a, chan_b.listen(ws) as listener_b:
            chan_a.send(Told(workspace_id=ws, event=Changed(what="proxies"), permission="proxies.read"))
            assert relay_a.poll_once() == 0  # ignores its own echo
            assert relay_b.poll_once() == 1  # replica B receives it!

            news_a = await chan_a.next(listener_a, 0.2)
            news_b = await chan_b.next(listener_b, 0.2)
            assert len(news_a.sent) == 1
            assert len(news_b.sent) == 1
            assert isinstance(news_b.sent[0].told.event, Changed)
            assert news_b.sent[0].told.event.what == "proxies"

    asyncio.run(scenario())
    chan_a.attach_relay(None)
    chan_b.attach_relay(None)
