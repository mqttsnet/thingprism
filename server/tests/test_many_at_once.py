"""Many requests at the very same moment: they wait for their turn, and not for each other."""

import asyncio
import time

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from thingprism.core import db
from thingprism.core.db import DB
from thingprism.core.errors import install_error_handlers
from thingprism.core.security import token_digest
from thingprism.modules.devices.models import Device

from .hub import Hub
from .served import served


async def _ask(
    port: int, path: str, cookies: str = "", *, token: str = "", body: str = ""
) -> tuple[str, str, float]:
    """The status, the head and how long it took to begin the answer."""
    began = time.monotonic()
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    lines = [f"{'POST' if body else 'GET'} {path} HTTP/1.1", "Host: x", f"Content-Length: {len(body)}"]
    lines += [f"Cookie: {cookies}"] if cookies else []
    lines += [f"Authorization: Bearer {token}", "Content-Type: application/json"] if token else []
    writer.write("\r\n".join([*lines, "", body]).encode())
    head = (await reader.readuntil(b"\r\n\r\n")).decode().lower()
    writer.close()
    return head.split()[1], head, time.monotonic() - began


def _cookies(hub: Hub) -> str:
    return "; ".join(f"{name}={value}" for name, value in hub.client.cookies.items())


@pytest.mark.parametrize("what", ["accounts", "live"])
def test_a_crowd_brings_nothing_to_a_standstill(hub: Hub, what: str) -> None:
    """More than there are threads and connections together. All of them used to wait for 30 seconds, with
    everybody else, and most got an error."""
    path, cookies = f"/api/workspaces/{hub.workspace_id}/{what}", _cookies(hub)

    async def crowd(port: int) -> tuple[list[str], tuple[str, str, float]]:
        all_of_them = [asyncio.create_task(_ask(port, path, cookies)) for _ in range(200)]
        await asyncio.sleep(0.2)
        somebody_else = await _ask(port, "/api/invitations/none")
        return [status for status, _, _ in await asyncio.gather(*all_of_them)], somebody_else

    with served(hub.app) as port:
        statuses, (status, _, waited) = asyncio.run(crowd(port))
    assert set(statuses) == {"200"} and status == "404" and waited < 15


def test_nobody_waits_without_end(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every turn is taken and none is given back: a reason and when to come again, and no error of ours."""
    monkeypatch.setattr(db, "TURNS", 0)
    monkeypatch.setattr(db, "WAIT_SECONDS", 0.2)
    with served(hub.app) as port:
        status, head, _ = asyncio.run(_ask(port, "/api/auth/me", _cookies(hub)))
    assert status == "503" and "retry-after: 5" in head


def test_who_only_waits_or_listens_takes_no_turn_from_anybody(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A computer that waits for work, open pages that hear what happens: with a single turn for all of them,
    a page is still answered at once."""
    monkeypatch.setattr(db, "TURNS", 1)
    computer = hub.computer("Laptop", embedded=False)
    with hub.session() as session:
        session.get_one(Device, computer.id).token_digest = token_digest("a-token")
    base, cookies = f"/api/workspaces/{hub.workspace_id}", _cookies(hub)

    async def all_of_them(port: int) -> tuple[list[tuple[str, str, float]], tuple[str, str, float]]:
        waits = asyncio.create_task(
            _ask(port, "/api/runner/ask", token="a-token", body='{"wait_seconds": 6}')
        )
        listen = [await _open(port, f"{base}/{what}", cookies) for what in ("live", "logs/stream")]
        await asyncio.sleep(0.5)
        page = await _ask(port, f"{base}/accounts", cookies)
        for writer in listen:
            writer.close()
        return [await waits], page

    with served(hub.app) as port:
        [(asked, _, long)], (status, _, waited) = asyncio.run(all_of_them(port))
    assert asked == "200" and long > 5, "it has really waited"
    assert status == "200" and waited < 3


async def _open(port: int, path: str, cookies: str) -> asyncio.StreamWriter:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: x\r\nCookie: {cookies}\r\n\r\n".encode())
    assert b" 200 " in await reader.readline()
    return writer


def test_a_second_session_inside_the_first_locks_nobody_out(hub: Hub) -> None:
    app = FastAPI()
    app.state.session_factory = hub.app.state.session_factory
    install_error_handlers(app)

    @app.get("/both")
    def both(session: DB) -> int:
        session.execute(text("select 1"))
        with app.state.session_factory() as other:
            time.sleep(0.02)
            return other.execute(text("select 1")).scalar_one()

    async def crowd(port: int) -> list[tuple[str, str, float]]:
        return await asyncio.gather(*(_ask(port, "/both") for _ in range(200)))

    with served(app) as port:
        got = asyncio.run(crowd(port))
    assert {status for status, _, _ in got} == {"200"} and max(took for _, _, took in got) < 20
