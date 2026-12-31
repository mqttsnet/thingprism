"""What the pages ask for all the time costs as many queries with many rows as with few."""

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import event

from thingprism.core.db import utcnow
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.instances.models import Instance

from .hub import KEY_PROVIDER, TOOL, Computer, Hub


@contextmanager
def counted(hub: Hub) -> Iterator[list[str]]:
    said: list[str] = []

    def before(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        # What is asked for in the background comes whenever its time has come, and belongs to no page.
        if threading.current_thread().name.startswith("AnyIO"):
            said.append(" ".join(statement.split()))

    engine = hub.app.state.engine
    event.listen(engine, "before_cursor_execute", before)
    try:
        yield said
    finally:
        event.remove(engine, "before_cursor_execute", before)


def one_more(hub: Hub, computer: Computer, number: int) -> None:
    """A pool with two accounts and a window that is open with one of them, and one for the gateway."""
    first, second = (hub.account(f"{number}-{n}", computer=computer) for n in (1, 2))
    window = QuotaWindow(kind="week", remaining=40, resets_at=utcnow() + timedelta(days=2))
    reading = QuotaReading(windows=[window], source="tool", observed_at=utcnow())
    body = {"name": f"pool {number}", "provider": TOOL, "account_ids": [str(first), str(second)]}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    keys = [str(hub.account(f"key {number}-{n}", provider=KEY_PROVIDER)) for n in (1, 2)]
    hub.call(
        "POST", "/pools", status=201, json={"name": f"API {number}", "use": "gateway", "account_ids": keys}
    )
    with hub.session() as session:
        accounts.record_quota(session, first, reading)
        accounts.failed(session, uuid.UUID(keys[0]), "big", "rate_limited", utcnow())
        session.add(
            Instance(
                workspace_id=hub.ws,
                name=f"window {number}",
                provider=TOOL,
                device_id=computer.id,
                pool_id=uuid.UUID(pool),
                active_account_id=first,
                open_mode="cli",
                working_dir="/work",
                state="running",
                started_at=utcnow() - timedelta(hours=1),
            )
        )


@pytest.mark.parametrize("path", ["/pools", "/todo", "/team/mine", "/team/shares"])
def test_more_pools_and_windows_are_no_more_queries(hub: Hub, path: str) -> None:
    computer = hub.computer()
    seen: list[list[str]] = []
    for number in range(6):
        one_more(hub, computer, number)
        if number in (1, 5):
            hub.call("GET", path)
            with counted(hub) as said:
                hub.call("GET", path)
            seen.append(said)
    few, many = seen
    assert 0 < len(few) == len(many), [s for s in set(many) if many.count(s) > few.count(s)]
