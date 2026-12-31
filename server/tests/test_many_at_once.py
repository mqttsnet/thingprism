"""Many requests at the very same moment: they wait for their turn, and not for each other."""

import asyncio
import threading
import time
import uuid

import pytest
from anyio import to_thread
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from thingprism.core import db
from thingprism.core.db import DB
from thingprism.core.errors import install_error_handlers
from thingprism.core.security import token_digest
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device

from .hub import Computer, Hub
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
    a page is still answered at once. Five seconds after the start the server asks every computer what was
    used, so the wait has to be over before."""
    monkeypatch.setattr(db, "TURNS", 1)
    computer = hub.computer("Laptop", embedded=False)
    with hub.session() as session:
        session.get_one(Device, computer.id).token_digest = token_digest("a-token")
    base, cookies = f"/api/workspaces/{hub.workspace_id}", _cookies(hub)

    async def all_of_them(port: int) -> tuple[list[tuple[str, str, float]], tuple[str, str, float]]:
        waits = asyncio.create_task(
            _ask(port, "/api/runner/ask", token="a-token", body='{"wait_seconds": 3}')
        )
        listen = [await _open(port, f"{base}/{what}", cookies) for what in ("live", "logs/stream")]
        await asyncio.sleep(0.5)
        page = await _ask(port, f"{base}/accounts", cookies)
        for writer in listen:
            writer.close()
        return [await waits], page

    with served(hub.app) as port:
        [(asked, _, long)], (status, _, waited) = asyncio.run(all_of_them(port))
    assert asked == "200" and long > 2, "it has really waited"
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


def _two_computers(hub: Hub) -> list[Computer]:
    owner = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    return [hub.computer(), hub.computer("Laptop", embedded=False, owner_id=owner)]


def test_who_waits_for_a_computer_holds_nobody_up(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    """As many as there are threads, and more than there are turns: dialogs that ask computers which do not
    answer. Somebody else is answered at once all the same."""

    assert devices.ask.__kwdefaults__ is not None
    monkeypatch.setitem(devices.ask.__kwdefaults__, "seconds", 6.0)
    computers, cookies = _two_computers(hub), _cookies(hub)
    base = f"/api/workspaces/{hub.workspace_id}"
    paths = [f"{base}/devices/{computer.id}/tools/codex/candidates" for computer in computers]

    async def crowd(port: int) -> tuple[list[tuple[str, str, float]], list[float], float]:
        waits = [asyncio.create_task(_ask(port, path, cookies)) for path in paths for _ in range(20)]
        await asyncio.sleep(2)
        pages = await asyncio.gather(*(_ask(port, f"{base}/accounts", cookies) for _ in range(20)))
        assert {status for status, _, _ in pages} == {"200"}
        assert not any(wait.done() for wait in waits), "they are still waiting"
        answers = await asyncio.gather(*waits)
        limiter = to_thread.current_default_thread_limiter()
        return answers, [took for _, _, took in pages], limiter.total_tokens

    with served(hub.app) as port:
        answers, pages, _threads = asyncio.run(crowd(port))
    assert {status for status, _, _ in answers} == {"502"} and min(took for _, _, took in answers) > 5
    assert max(pages) < 2, pages
    assert devices._waiting == {} and not devices.places._taken


def test_a_computer_that_is_silent_takes_no_place_from_another(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """There is room for so many who wait. Those who ask the one that does not answer had all of it."""
    assert devices.ask.__kwdefaults__ is not None
    monkeypatch.setitem(devices.ask.__kwdefaults__, "seconds", 6.0)
    monkeypatch.setattr(devices.places, "ALL", 12)
    monkeypatch.setattr(devices.places, "FOR_ONE", 8)
    silent, other = _two_computers(hub)
    cookies, base = _cookies(hub), f"/api/workspaces/{hub.workspace_id}/devices"

    def path(computer: Computer) -> str:
        return f"{base}/{computer.id}/tools/codex/candidates"

    async def crowd(port: int) -> tuple[list[tuple[str, str, float]], tuple[str, str, float]]:
        waits = [asyncio.create_task(_ask(port, path(silent), cookies)) for _ in range(20)]
        await asyncio.sleep(1.5)
        asked = asyncio.create_task(_ask(port, path(other), cookies))
        await asyncio.sleep(0.5)
        [command] = await asyncio.to_thread(other.commands)
        await asyncio.to_thread(other.answer, command, candidates=["/opt/tool"])
        return await asyncio.gather(*waits), await asked

    with served(hub.app) as port:
        waited, (status, _, _) = asyncio.run(crowd(port))
    assert status == "200"
    assert {status for status, _, _ in waited} == {"502"}, "each hears that this computer does not answer"
    assert sorted(took > 5 for _, _, took in waited) == [False] * 12 + [True] * 8


def test_after_waiting_a_request_takes_its_turn_again_and_not_without_end(
    hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, held = _app_that_waits(hub), threading.Event()

    @app.get("/holds")
    def holds(session: DB) -> str:
        held.set()
        time.sleep(3)
        return "held"

    monkeypatch.setattr(db, "TURNS", 1)
    monkeypatch.setattr(db, "WAIT_SECONDS", 1.0)

    async def both(port: int) -> tuple[tuple[str, str, float], tuple[str, str, float], str]:
        waits = asyncio.create_task(_ask(port, "/waits?seconds=1"))
        await asyncio.sleep(0.4)
        holding = asyncio.create_task(_ask(port, "/holds"))  # takes the only turn meanwhile
        first, second = await waits, await holding
        return first, second, (await _ask(port, "/waits?seconds=0"))[0]

    with served(app) as port:
        waited, holding, afterwards = asyncio.run(both(port))
    assert held.is_set() and holding[0] == "200"
    assert waited[0] == "503" and waited[2] < 3, "it does not wait for its turn without end"
    assert afterwards == "200", "nothing was lost or given back twice"


def test_what_was_read_before_waiting_is_read_again(hub: Hub) -> None:
    computer = hub.computer()
    app = _app_that_waits(hub)

    @app.get("/names")
    def names(session: DB) -> list[str]:
        row = session.get_one(Device, computer.id)
        before = row.name
        with pytest.raises(RuntimeError), db.only_waiting(session):
            pass
        session.commit()
        with db.only_waiting(session), hub.session() as other:
            other.get_one(Device, computer.id).name = "renamed meanwhile"
        return [before, row.name]

    with TestClient(app) as client:
        assert client.get("/names").json()[1] == "renamed meanwhile"


def _app_that_waits(hub: Hub) -> FastAPI:
    app = FastAPI()
    app.state.session_factory = hub.app.state.session_factory
    install_error_handlers(app)

    @app.get("/waits")
    def waits(session: DB, seconds: float) -> int:
        session.execute(text("select 1"))
        session.commit()
        with db.only_waiting(session):
            time.sleep(seconds)
        return session.execute(text("select 1")).scalar_one()

    return app
