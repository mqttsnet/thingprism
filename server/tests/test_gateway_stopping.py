"""Answers that are being written when their application, or its member, is no longer welcome."""

import asyncio
import gc
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.modules.gateway import records
from thingprism.modules.gateway.callers import Caller, Refused
from thingprism.modules.gateway.models import GatewayApp
from thingprism.modules.gateway.reasons import reason
from thingprism.modules.gateway.running import REQUESTS
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageReport

from .llm_fakes import (
    CHAT_USAGE,
    FakeService,
    Script,
    chat_stream,
    messages_stream,
    read_stream,
    responses_stream,
)
from .test_gateway import DEEPSEEK, Desk, desk, vendors

__all__ = ["desk", "vendors"]

LONG = 60.0
"""Longer than any test may take: what waits for it has been stopped."""
MODEL = "deepseek-flash"


@pytest.fixture
def reports(monkeypatch: pytest.MonkeyPatch) -> list[UsageReport]:
    """What the gateway tells about its answers."""
    found: list[UsageReport] = []
    record = usage.record

    def listen(session: Any, workspace_id: uuid.UUID, given: Any) -> int:
        found.extend(given)
        return record(session, workspace_id, given)

    monkeypatch.setattr(records.usage, "record", listen)
    return found


@pytest.fixture(autouse=True)
def _nothing_stays() -> Iterator[None]:
    """A test that fails half-way does not leave its client to the next one."""
    yield
    REQUESTS.stop(lambda _: True, reason("gateway_stopped"))


@pytest.fixture
def slow(desk: Desk) -> tuple[Desk, dict[str, Any]]:
    desk.account("deepseek")
    desk.read_lists()
    return desk, desk.app()


def _pausing(protocol: str) -> Script:
    """Some words, and then a model that thinks for a long time."""
    match protocol:
        case "messages":
            events = messages_stream({"type": "text", "text": "half of it"})
        case "responses":
            content = [{"type": "output_text", "text": "half of it"}]
            events = responses_stream({"type": "message", "role": "assistant", "content": content})
        case _:
            events = chat_stream({"content": "half of it"}, usage=CHAT_USAGE)
    middle = len(events) // 2
    return Script([*events[:middle], LONG, *events[middle:]])


class Asking:
    """A client that reads an answer, on a thread of its own."""

    def __init__(
        self, desk: Desk, key: str, path: str = "/v1/chat/completions", *, model: str = MODEL
    ) -> None:
        self.answer: httpx2.Response | None = None

        def ask() -> None:
            self.answer = desk.ask(key, path, model=model, stream=True, max_tokens=50)

        self.thread = threading.Thread(target=ask, daemon=True)
        self.thread.start()
        until(lambda: bool(desk.vendors.asked) and REQUESTS.count() == 1)
        time.sleep(0.2)  # let it read what there is

    def end(self) -> httpx2.Response:
        self.thread.join(10)
        assert self.answer is not None, "it still waits"
        assert REQUESTS.count() == 0
        return self.answer


def until(true: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not true():
        assert time.monotonic() < deadline
        time.sleep(0.02)


@pytest.mark.parametrize(
    ("path", "protocol"),
    [("/v1/chat/completions", "chat"), ("/v1/responses", "responses"), ("/v1/messages", "messages")],
)
def test_disconnecting_an_application_ends_what_it_is_told(
    slow: tuple[Desk, dict[str, Any]], reports: list[UsageReport], path: str, protocol: str
) -> None:
    desk, app = slow
    desk.vendors.script(DEEPSEEK, _pausing(protocol))
    asking = Asking(desk, app["key"], path)
    desk.hub.call("DELETE", f"/gateway/apps/{app['id']}", status=204)
    answer = asking.end()
    assert answer.status_code == 200 and "half" in answer.text  # it had begun
    name, last = read_stream(answer.content)[-1]
    assert "gateway_stopped" in str(last), last  # an error in the client's own form, not just silence
    assert name == {"chat": "", "responses": "response.failed", "messages": "error"}[protocol]
    (row,) = desk.requests()
    assert (row["status"], row["note"]["code"]) == (403, "gateway_stopped")
    (report,) = reports
    assert report.tokens is None  # not known, and not guessed


def test_an_answer_that_has_not_begun_is_refused(slow: tuple[Desk, dict[str, Any]]) -> None:
    desk, app = slow
    desk.vendors.script(DEEPSEEK, Script([LONG, *chat_stream({"content": "late"})]))
    asking = Asking(desk, app["key"])
    desk.hub.call("DELETE", f"/gateway/apps/{app['id']}", status=204)
    answer = asking.end()
    assert answer.status_code == 403 and answer.json()["error"]["code"] == "gateway_stopped"
    (row,) = desk.requests()
    assert [step["reason"]["code"] for step in row["route"]] == ["gateway_stopped"]


def test_nothing_is_stopped_by_what_did_not_happen(slow: tuple[Desk, dict[str, Any]]) -> None:
    desk, _app = slow
    desk.vendors.script(DEEPSEEK, _pausing("chat"))
    asking = Asking(desk, _app["key"])
    why = reason("gateway_stopped")
    with desk.hub.app.state.session_factory() as session:
        REQUESTS.stop_after_commit(session, lambda _: True, why)
        session.execute(select(GatewayApp.id))
        session.rollback()
    time.sleep(0.3)
    assert REQUESTS.count() == 1
    assert REQUESTS.stop(lambda _: True, why) == 1
    asking.end()


def test_a_key_that_is_taken_between_the_door_and_the_start(slow: tuple[Desk, dict[str, Any]]) -> None:
    """The key was still good when it was looked at; by the time the request runs it is not."""
    desk, app = slow
    gateway = desk.hub.app.state.gateway

    async def ask() -> Any:
        caller = await gateway.caller(app["key"], "127.0.0.1")
        with desk.hub.session() as session:
            session.execute(update(GatewayApp).values(revoked_at=utcnow()))
        body = {"model": MODEL, "messages": [{"role": "user", "content": "x"}]}
        return await gateway.answer(caller, "chat", body, {})

    reply = asyncio.run(ask())
    assert reply.status == 401 and not desk.vendors.asked


def test_a_client_that_leaves_stops_the_account_too(slow: tuple[Desk, dict[str, Any]]) -> None:
    desk, app = slow
    service = FakeService([_pausing("chat")])
    gateway = desk.hub.app.state.gateway
    gateway.transport = httpx2.MockTransport(service.handle)
    gateway._clients.clear()

    async def ask() -> None:
        caller = await gateway.caller(app["key"], "127.0.0.1")
        body = {"model": MODEL, "messages": [{"role": "user", "content": "x"}], "stream": True}
        reply = await gateway.answer(caller, "chat", body, {})
        assert reply.chunks is not None and await anext(reply.chunks)
        assert REQUESTS.count(desk.hub.ws) == 1 and REQUESTS.count(uuid.uuid4()) == 0
        await reply.chunks.aclose()

    asyncio.run(ask())
    assert REQUESTS.count() == 0 and service.streams[0].closed
    assert desk.requests()[0]["note"]["code"] == "gateway_client_left"


def test_what_nobody_reads_is_not_kept() -> None:
    caller = Caller(uuid.uuid4(), uuid.uuid4(), "x", "", None, None, False, None)

    async def begin() -> None:
        REQUESTS.begin(caller, uuid.uuid4())
        gc.collect()
        assert REQUESTS.count() == 0
        kept = REQUESTS.begin(caller, uuid.uuid4())
        assert REQUESTS.stop(lambda c: c is caller, reason("gateway_stopped")) == 1
        with pytest.raises(Refused):
            await kept.unless_cut(asyncio.sleep(LONG))
        REQUESTS.over(kept)

    asyncio.run(begin())
    assert REQUESTS.stop(lambda _: True, reason("gateway_stopped")) == 0
