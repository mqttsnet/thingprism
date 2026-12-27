"""A stream ends with the sign-in or the membership it was opened with (``core.signed_in``)."""

import asyncio
import socket
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.core import signed_in

from .conftest import add_member, login_as

MEMBER = "member@example.com"
Listen = Callable[[TestClient, str], threading.Event]


@pytest.fixture
def address(app: FastAPI) -> Iterator[str]:
    """The app at a real address: the test client gives a stream back only when it is finished."""
    sock = socket.create_server(("127.0.0.1", 0))
    config = uvicorn.Config(app, lifespan="off", log_level="warning", timeout_graceful_shutdown=1)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def listen(address: str) -> Iterator[Listen]:
    """Open a stream as ``client``; the answer is set when it has closed."""
    http = httpx2.Client(timeout=30)

    def start(client: TestClient, path: str) -> threading.Event:
        opened, closed = threading.Event(), threading.Event()
        cookies = "; ".join(f"{name}={value}" for name, value in client.cookies.items())

        def read() -> None:
            try:
                with http.stream("GET", address + path, headers={"cookie": cookies}) as response:
                    assert response.status_code == 200
                    for _ in response.iter_lines():
                        opened.set()
            except httpx2.HTTPError:
                return  # still open when the test was over
            closed.set()

        threading.Thread(target=read, daemon=True).start()
        assert opened.wait(10)
        assert not closed.wait(0.3)
        return closed

    yield start
    http.close()


@pytest.fixture
def member(app: FastAPI, workspace_id: str) -> TestClient:
    add_member(app, workspace_id, MEMBER, "admin")
    return _signed_in(app)


def _signed_in(app: FastAPI) -> TestClient:
    found = TestClient(app)
    login_as(found, MEMBER)
    return found


def _id(member: TestClient) -> str:
    return member.get("/api/auth/me").json()["id"]


@pytest.mark.parametrize("stream", ["live", "logs/stream"])
def test_signing_a_computer_out_closes_its_streams(
    client: TestClient, app: FastAPI, workspace_id: str, member: TestClient, listen: Listen, stream: str
) -> None:
    path = f"/api/workspaces/{workspace_id}/{stream}"
    closed, own, owners = listen(_signed_in(app), path), listen(member, path), listen(client, path)
    target = next(s for s in member.get("/api/auth/sessions").json() if not s["current"])
    assert member.delete(f"/api/auth/sessions/{target['id']}").status_code == 204
    assert closed.wait(2)
    assert not own.wait(0.3)
    assert not owners.is_set()


def test_every_way_a_sign_in_ends(
    client: TestClient, app: FastAPI, workspace_id: str, member: TestClient, listen: Listen
) -> None:
    path = f"/api/workspaces/{workspace_id}/live"
    leaving = _signed_in(app)
    closed = listen(leaving, path)
    assert leaving.post("/api/auth/logout").status_code == 204
    assert closed.wait(2)

    closed = listen(_signed_in(app), path)
    assert member.post("/api/auth/sessions/sign-out-others").status_code == 204
    assert closed.wait(2)

    closed = listen(member, path)
    disabled = client.patch(f"/api/admin/users/{_id(member)}", json={"status": "disabled"})
    assert disabled.status_code == 200
    assert closed.wait(2)


def test_a_member_who_gets_another_role_leaves_or_is_removed(
    client: TestClient, app: FastAPI, workspace_id: str, member: TestClient, listen: Listen
) -> None:
    path = f"/api/workspaces/{workspace_id}/live"
    at = f"/api/workspaces/{workspace_id}/members/{_id(member)}"
    owners, closed = listen(client, path), listen(member, path)
    assert client.patch(at, json={"role": "member"}).status_code == 200
    assert closed.wait(2)

    # The page connects again at once, and stays connected: the role only changed.
    closed = listen(member, path)
    assert client.delete(at).is_success
    assert closed.wait(2)

    add_member(app, workspace_id, "other@example.com", "member")
    other = TestClient(app)
    login_as(other, "other@example.com")
    closed = listen(other, path)
    assert other.post(f"/api/workspaces/{workspace_id}/leave").status_code == 204
    assert closed.wait(2)
    assert not owners.is_set()


# ---------------------------------------------------------------- the parts


def _request(right: signed_in.Right, checked: float) -> Any:
    request: Any = SimpleNamespace(state=SimpleNamespace())
    signed_in.remember(request, right, checked)
    return request


async def _three() -> AsyncIterator[str]:
    for item in "abc":
        await asyncio.sleep(0)
        yield item


def test_what_ends_between_the_check_and_the_stream_is_not_missed() -> None:
    right = uuid.uuid4()

    async def read(checked: float) -> list[str]:
        return [item async for item in signed_in.while_signed_in(_request(right, checked), _three())]

    before = signed_in.now()
    signed_in._streams.end([right])
    assert asyncio.run(read(before)) == []
    assert asyncio.run(read(signed_in.now() + 0.001)) == ["a", "b", "c"]
    assert signed_in._streams._open == {}


def test_a_stream_that_is_left_or_fails_leaves_nothing_behind() -> None:
    finished = []

    async def endless(trouble: bool) -> AsyncIterator[str]:
        try:
            yield "a"
            if trouble:
                raise ValueError("broken")
            await asyncio.sleep(60)
            yield "never"
        finally:
            finished.append(trouble)

    async def leave() -> None:
        stream = signed_in.while_signed_in(_request(uuid.uuid4(), signed_in.now()), endless(False))
        assert await anext(stream) == "a"
        waiting = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0.01)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting

    async def fail() -> None:
        async for _ in signed_in.while_signed_in(_request(uuid.uuid4(), signed_in.now()), endless(True)):
            pass

    asyncio.run(leave())
    with pytest.raises(ValueError, match="broken"):
        asyncio.run(fail())
    assert finished == [False, True]
    assert signed_in._streams._open == {}


def test_nothing_ends_when_the_change_is_taken_back(app: FastAPI) -> None:
    right = uuid.uuid4()
    with app.state.session_factory() as session:
        session.begin()
        signed_in.ended(session, [right])
        session.rollback()
        session.begin()
        session.commit()
    assert right not in signed_in._streams._ended


def test_a_route_that_asks_nobody_cannot_use_it() -> None:
    request: Any = SimpleNamespace(state=SimpleNamespace())

    async def read() -> None:
        async for _ in signed_in.while_signed_in(request, _three()):
            pass

    with pytest.raises(RuntimeError, match="who is signed in"):
        asyncio.run(read())
