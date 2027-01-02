"""The channel that tells open pages what just happened (``core/live.py``, ``modules/live``)."""

import ast
import asyncio
import json
import threading
import uuid
from pathlib import Path
from typing import Any, Literal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.core import live
from thingprism.modules.live import api
from thingprism.modules.workspace import permissions

from .conftest import add_member, login_as
from .hub import Hub

PACKAGE = Path(live.__file__).parents[1]
HERE = uuid.uuid4()


def _heard(
    channel: live.Channel, after: str | None, do: Any = None, workspace: uuid.UUID = HERE
) -> live.News:
    async def listen() -> live.News:
        async with channel.listen(workspace, after) as listener:
            if do is not None:
                await asyncio.to_thread(do)
            return await channel.next(listener, 0.2)

    return asyncio.run(listen())


def _what(news: live.News) -> list[str]:
    return [sent.told.event.what for sent in news.sent if isinstance(sent.told.event, live.Changed)]


def _told(what: str, workspace: uuid.UUID = HERE) -> live.Told:
    return live.Told(workspace, live.Changed(what=what), None)


# ------------------------------------------------------------------ after the commit


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What left, in order."""
    found: list[str] = []
    monkeypatch.setattr(live.channel, "send", lambda told: found.append(told.event.what))
    return found


def _tell(session: Any, what: str) -> None:
    live.tell(session, HERE, live.Changed(what=what), permission=None)


def test_nothing_is_told_before_the_commit(app: FastAPI, sent: list[str]) -> None:
    with app.state.session_factory() as session:
        _tell(session, "a")
        assert sent == []
        session.commit()
        assert sent == ["a"]
        session.commit()
        assert sent == ["a"]


def test_a_rollback_takes_it_back(app: FastAPI, sent: list[str]) -> None:
    with app.state.session_factory() as session:
        _tell(session, "a")
        session.rollback()
        session.commit()
        _tell(session, "b")
        session.close()
        _tell(session, "c")
        session.commit()
    assert sent == ["c"]


def test_a_savepoint_is_not_the_end(app: FastAPI, sent: list[str]) -> None:
    with app.state.session_factory() as session:
        _tell(session, "outer")
        with session.begin_nested():
            _tell(session, "kept")
            with session.begin_nested():
                _tell(session, "deep")
        assert sent == []
        with pytest.raises(ZeroDivisionError), session.begin_nested():
            with session.begin_nested():
                _tell(session, "gone with the one around it")
            _tell(session, "gone")
            raise ZeroDivisionError
        session.commit()
    assert sent == ["outer", "kept", "deep"]


def test_the_same_change_is_told_once(app: FastAPI, sent: list[str]) -> None:
    with app.state.session_factory() as session:
        for id in (None, None, HERE):
            live.changed(session, HERE, "accounts", id, permission="accounts.read")
        session.commit()
    assert sent == ["accounts", "accounts"]


# ------------------------------------------------------------------ the channel


def test_events_come_from_any_thread_and_only_from_this_workspace() -> None:
    channel = live.Channel()

    def do() -> None:
        channel.send(_told("elsewhere", uuid.uuid4()))
        for what in ("a", "b"):
            channel.send(_told(what))

    assert _what(_heard(channel, None, do)) == ["a", "b"]


def test_who_comes_back_goes_on_where_it_stopped() -> None:
    channel = live.Channel()
    first = _heard(channel, None, lambda: channel.send(_told("a")))
    channel.send(_told("while away"))
    channel.send(_told("elsewhere", uuid.uuid4()))
    second = _heard(channel, first.upto)
    assert _what(second) == ["while away"] and not second.again
    assert _heard(channel, second.upto) == live.News(False, [], second.upto)


@pytest.mark.parametrize("after", ["", "0.0", "nonsense", "deadbeef.1", "1", "x.99999999999999999999999"])
def test_an_unknown_place_means_asking_again(after: str) -> None:
    channel = live.Channel()
    channel.send(_told("a"))
    news = _heard(channel, after)
    assert news.again and news.sent == []


def test_what_is_too_old_is_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    channel = live.Channel()
    monkeypatch.setattr(live, "KEEP_MOST", 3)
    start = _heard(channel, None, lambda: channel.send(_told("0"))).upto
    for number in range(1, 4):
        channel.send(_told(str(number)))
    assert _what(_heard(channel, start)) == ["1", "2", "3"]
    channel.send(_told("4"))
    assert _heard(channel, start).again


def test_a_page_that_is_far_behind_asks_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live, "WAITING_MOST", 3)
    channel = live.Channel()
    news = _heard(channel, None, lambda: [channel.send(_told(str(n))) for n in range(8)])
    assert news.again and _what(news) == ["6", "7"]


def test_many_threads_lose_nothing() -> None:
    channel = live.Channel()

    def do() -> None:
        threads = [
            threading.Thread(target=lambda n=n: [channel.send(_told(f"{n}")) for _ in range(50)])
            for n in range(8)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    news = _heard(channel, None, do)
    numbers = [sent.number for sent in news.sent]
    assert len(numbers) == 400 and numbers == sorted(set(numbers)) and not news.again


def test_a_kind_belongs_to_one_model() -> None:
    with pytest.raises(TypeError, match="already the kind"):

        class Second(live.Live):
            kind: Literal["live.again"] = "live.again"

    with pytest.raises(TypeError, match="needs a default"):

        class Nameless(live.Live):
            pass


# ------------------------------------------------------------------ the stream


def _stream(
    client: TestClient, workspace_id: str, after: str | None = None
) -> tuple[list[dict[str, Any]], str]:
    """The events until the stream ends, and the ID a browser would come back with."""
    headers = {"last-event-id": after} if after else {}
    events, last = [], after or ""
    with client.stream("GET", f"/api/workspaces/{workspace_id}/live", headers=headers) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("id: "):
                last = line[4:]
            elif line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events, last


@pytest.fixture
def short(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "STREAM_SECONDS", 0.4)
    monkeypatch.setattr(api, "BEAT_SECONDS", 0.1)


def test_each_member_hears_what_they_may(app: FastAPI, hub: Hub, client: TestClient, short: None) -> None:
    workspace_id = uuid.UUID(str(hub.workspace_id))
    me = uuid.UUID(client.get("/api/auth/me").json()["id"])
    computer = hub.computer()
    computer.set(access="owner", owner_id=me)
    mine = computer.id
    _, begin = _stream(client, str(workspace_id))  # after that: a computer tells its changes as well
    with hub.session() as session:
        for what, more in {
            "all": {"permission": None},
            "read": {"permission": "accounts.read"},
            "manage": {"permission": "logs.manage"},
            "me": {"permission": None, "user_id": me},
            "somebody": {"permission": None, "user_id": uuid.uuid4()},
            "my computer": {"permission": None, "device_id": mine},
            "no computer": {"permission": None, "device_id": uuid.uuid4()},
        }.items():
            live.changed(session, workspace_id, what, **more)  # type: ignore[arg-type]
        session.commit()
    heard, last = _stream(client, str(workspace_id), begin)
    assert [e["what"] for e in heard] == ["all", "read", "manage", "me", "my computer"]
    assert _stream(client, str(workspace_id), last)[0] == []

    add_member(app, str(workspace_id), "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    heard, _ = _stream(client, str(workspace_id), begin)
    assert [e["what"] for e in heard if e["what"] in ("all", "read", "manage", "me", "my computer")] == [
        "all",
        "read",
    ]


def test_a_stranger_hears_nothing(hub: Hub, client: TestClient, short: None) -> None:
    assert client.get(f"/api/workspaces/{uuid.uuid4()}/live").status_code == 404
    client.cookies.clear()
    assert client.get(f"/api/workspaces/{hub.workspace_id}/live").status_code == 401


def test_the_stream_says_when_to_ask_again(hub: Hub, client: TestClient, short: None) -> None:
    heard, last = _stream(client, str(hub.workspace_id), "00000000.7")
    assert heard == [{"kind": "live.again"}]
    assert _stream(client, str(hub.workspace_id), last)[0] == []


def test_nothing_is_missed_between_reading_and_listening(hub: Hub, client: TestClient, short: None) -> None:
    """A page reads its lists and connects at the same time. What changes before it listens comes as well."""
    read = client.get(f"/api/workspaces/{hub.workspace_id}/accounts")
    with hub.session() as session:
        live.changed(session, uuid.UUID(str(hub.workspace_id)), "accounts", permission=None)
        session.commit()
    url = f"/api/workspaces/{hub.workspace_id}/live"

    def heard(after: str) -> list[dict[str, Any]]:
        with client.stream("GET", url, params={"after": after}) as response:
            return [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]

    assert heard(read.headers[live.POSITION_HEADER]) == [
        {"kind": "list.changed", "what": "accounts", "id": None}
    ]
    assert heard(live.channel.position()) == []
    assert heard("00000000.7") == [{"kind": "live.again"}], "of another start of the server"


def test_how_much_happens_here_is_told_to_nobody_else(hub: Hub, client: TestClient) -> None:
    assert live.POSITION_HEADER not in client.get("/api/health").headers
    client.cookies.clear()
    refused = client.get(f"/api/workspaces/{hub.workspace_id}/accounts")
    assert refused.status_code == 401 and live.POSITION_HEADER not in refused.headers


def test_every_kind_is_in_the_contract(app: FastAPI) -> None:
    schema = app.openapi()["components"]["schemas"]["LiveEvent"]
    assert sorted(schema["discriminator"]["mapping"]) == sorted(live.kinds())


def test_events_name_permissions_that_exist() -> None:
    """A misspelled one would mean that nobody ever hears the event."""
    unknown: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not ast.unparse(node.func).startswith("live."):
                continue
            for keyword in node.keywords:
                if keyword.arg == "permission" and isinstance(keyword.value, ast.Constant):
                    key = keyword.value.value
                    if key is not None and key not in permissions.BY_KEY:
                        unknown.append(f"{path.relative_to(PACKAGE)}:{node.lineno} {key}")
    assert unknown == []
