"""Things that happen at the same time.

Much of the server looks first and writes then: is there a seat left, is the invitation still open, has this
setting been saved before. Two requests at the same moment both look, both find it fine, and both write.
Started together, two threads hit that moment once in a hundred runs. ``meeting`` makes it happen every
time: whoever is about to write to a table waits there until the others have got as far. ::

    with meeting(app, at="shares"):
        answers = at_once(lambda: give(ann), lambda: give(bob))
    assert statuses(answers) == [204, 409]

It shows on SQLite too, which lets one writer in after the other but does not ask them to look again. What
only PostgreSQL shows are two transactions that wait for each other: ``no_deadlock`` asks the database.
"""

import contextlib
import re
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from .conftest import login_as, login_owner

SECONDS = 1.5
"""How long somebody waits for the others. Where a lock keeps them out, nobody comes, and that is right."""


@contextlib.contextmanager
def meeting(app: FastAPI, *, at: str, people: int = 2, seconds: float = SECONDS) -> Iterator[None]:
    """``at``: the table before whose first change everybody waits for the others."""
    writes = re.compile(rf'\s*(?:INSERT INTO|UPDATE|DELETE FROM)\s+"?{at}"?\s', re.IGNORECASE)
    here, everybody = [0], threading.Condition()

    def wait(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if not writes.match(statement):
            return
        with everybody:
            here[0] += 1
            everybody.notify_all()
            everybody.wait_for(lambda: here[0] >= people, seconds)

    engine = app.state.session_factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", wait)
    try:
        yield
    finally:
        event.remove(engine, "before_cursor_execute", wait)


def at_once(*works: Callable[[], Any], seconds: float = 60) -> list[Any]:
    """Run them on threads that start at the same moment. What each returned, or raised, in their order."""
    ready = threading.Barrier(len(works))
    found: list[Any] = [TimeoutError("it did not come back")] * len(works)

    def run(number: int, work: Callable[[], Any]) -> None:
        try:
            ready.wait(10)
            found[number] = work()
        except BaseException as exc:
            found[number] = exc

    threads = [threading.Thread(target=run, args=pair, daemon=True) for pair in enumerate(works)]
    for thread in threads:
        thread.start()
    until = time.monotonic() + seconds
    for thread in threads:
        thread.join(max(0.0, until - time.monotonic()))
    return found


def statuses(answers: list[Any]) -> list[Any]:
    """Of HTTP answers, sorted. An error of the server's own stays what it is, and so equals nothing."""
    codes = [getattr(answer, "status_code", answer) for answer in answers]
    return sorted(codes, key=str)


def person(app: FastAPI, email: str = "") -> TestClient:
    """Somebody with a browser of their own. Without an address: the owner."""
    client = TestClient(app)
    login_as(client, email) if email else login_owner(client)
    return client


@pytest.fixture
def no_deadlock(app: FastAPI) -> Iterator[None]:
    """PostgreSQL ends one of two transactions that wait for each other. It counts them."""
    before = _deadlocks(app)
    yield
    if before is None:
        return
    time.sleep(0.2)
    assert _deadlocks(app) == before, "two transactions waited for each other, and one was ended"


def _deadlocks(app: FastAPI) -> int | None:
    engine = app.state.session_factory.kw["bind"]
    if engine.dialect.name != "postgresql":
        return None
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_stat_force_next_flush()"))
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_stat_clear_snapshot()"))
        return conn.scalar(text("SELECT deadlocks FROM pg_stat_database WHERE datname = current_database()"))
