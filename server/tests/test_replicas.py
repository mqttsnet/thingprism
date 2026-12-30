"""Multi-replica team mode: scheduler lease failover, shared rate limits, and cross-replica live relay."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.lease import Leadership, ServerLease, claim, release
from thingprism.core.live import Changed, Channel, LiveRelay, Told
from thingprism.core.ratelimit import SharedRateLimit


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
