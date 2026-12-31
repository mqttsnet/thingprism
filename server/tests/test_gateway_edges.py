"""What somebody could try at the gateway who has a key, shares an address with one, or is a vendor."""

import json
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Cooldown
from thingprism.modules.gateway import reading, records, serving
from thingprism.modules.usage.models import UsageRecord

from .conftest import login_owner
from .llm_fakes import CHAT_USAGE, Script, chat_stream, messages_stream
from .served import served
from .test_gateway import DEEPSEEK, OPENAI, ROUTER, Desk, desk, vendors
from .test_gateway_stopping import _pausing
from .test_gateway_team import Team, team

__all__ = ["DEEPSEEK", "desk", "team", "vendors"]

PLAIN = "0f3c9a52-7d1e-4b86-9c55-2ad7f0b1c9e4"  # some vendors' keys look like any other ID
SAID = {"model": "gpt-5.5", "messages": [{"role": "user", "content": "x"}]}


@pytest.fixture
def ready(desk: Desk) -> tuple[Desk, dict[str, Any]]:
    desk.account("openai")
    desk.read_lists()
    return desk, desk.app()


def keep(desk: Desk, account: uuid.UUID, key: str) -> None:
    with desk.hub.session() as session:
        accounts.keep_key(desk.hub.app.state.secret_box, session.get_one(accounts.Account, account), key)


# ------------------------------------------------------------------ whose key it is


def test_a_dissolved_pool_does_not_open_every_key(team: Team) -> None:
    login_owner(team.hub.client)
    app = team.desk.app(name="Only the pool", pool_id=team.pool)
    everything = team.desk.app(name="All")
    team.hub.call("DELETE", f"/pools/{team.pool}", status=204)
    team.desk.vendors.asked.clear()
    after = team.desk.ask(app["key"], model="deepseek-flash")
    assert (after.status_code, after.json()["error"]["code"]) == (403, "gateway_pool_gone")
    assert team.desk.vendors.asked == []
    shown = {a["name"]: (a["pool_id"], a["pool_gone"]) for a in team.hub.call("GET", "/gateway/apps")}
    assert shown["Only the pool"] == (None, True) and shown["All"] == (None, False)
    assert team.desk.ask(everything["key"], model="deepseek-flash").status_code == 200
    # Every key again, but only because somebody has said so.
    team.hub.call("PATCH", f"/gateway/apps/{app['id']}", json={"name": "Renamed"})
    assert team.desk.ask(app["key"], model="deepseek-flash").status_code == 403
    team.hub.call("PATCH", f"/gateway/apps/{app['id']}", json={"pool_id": None})
    assert team.desk.ask(app["key"], model="deepseek-flash").status_code == 200


def test_who_was_disabled_is_not_answered_until_they_are_let_in_again(team: Team) -> None:
    app = team.app()
    login_owner(team.hub.client)

    def become(status: str) -> int:
        path = f"/api/admin/users/{team.member}"
        assert team.hub.client.patch(path, json={"status": status}).status_code == 200
        answer = team.desk.ask(app["key"])
        if answer.status_code != 200:
            assert answer.json()["error"]["code"] == "gateway_person_disabled"
        return answer.status_code

    assert [become("disabled"), become("active")] == [403, 200]


def test_an_answer_ends_when_its_person_is_disabled(team: Team) -> None:
    app = team.app()
    login_owner(team.hub.client)
    team.desk.vendors.script(OPENAI, _pausing("chat"))
    with served(team.hub.app) as port:
        headers = {"x-api-key": app["key"]}
        with httpx2.stream(
            "POST", f"http://127.0.0.1:{port}/v1/chat/completions", json={**SAID, "stream": True},
            headers=headers, timeout=20, trust_env=False,
        ) as answer:  # fmt: skip
            lines = answer.iter_lines()
            assert "data:" in next(lines)
            path = f"/api/admin/users/{team.member}"
            assert team.hub.client.patch(path, json={"status": "disabled"}).status_code == 200
            assert "gateway_person_disabled" in "\n".join(lines)


def test_wrong_keys_of_others_lock_nobody_out(ready: tuple[Desk, dict[str, Any]]) -> None:
    """A web page can send requests to this computer from the user's own browser. Behind a proxy of the
    server's own everybody has the same address."""
    desk, app = ready
    page = TestClient(desk.hub.app)
    for _ in range(25):
        assert page.post("/v1/chat/completions", content="x").status_code == 401  # no key is no guess
    guesses = [page.post("/v1/messages", headers={"x-api-key": f"tpg_{i}"}).status_code for i in range(25)]
    assert guesses[0] == 401 and guesses[-1] == 429
    assert desk.ask(app["key"]).status_code == 200


# ------------------------------------------------------------------ what a vendor says and sets


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("key", [PLAIN, "hello-kitty-9", "a1b2c3d4e5f60718.QwErTyUiOp12"])
def test_an_error_does_not_carry_the_accounts_key(
    desk: Desk, caplog: pytest.LogCaptureFixture, key: str, stream: bool
) -> None:
    caplog.set_level("DEBUG", logger="thingprism")
    keep(desk, desk.account("openai"), key)
    desk.read_lists()
    app = desk.app()
    for words in (f"Invalid request for {key}: temperature is out of range", "x" * 480 + f" {key}"):
        said = {"error": {"message": words, "type": "invalid_request_error"}}
        desk.vendors.script(OPENAI, Script(body=said, status=400))
        answer = desk.ask(app["key"], stream=stream)
        assert answer.status_code == 400
        for part in (key, key[:8]):
            assert part not in answer.text and part not in caplog.text
        assert "x" * 100 in answer.text or "temperature is out of range" in answer.text


def test_a_cookie_of_one_account_does_not_go_out_with_another(desk: Desk) -> None:
    first, second = desk.account("openai"), desk.account("openai")
    keep(desk, first, "sk-first-000000000001")
    keep(desk, second, "sk-second-00000000002")
    desk.read_lists()
    app = desk.app()
    cookie = {"set-cookie": "session=of-the-first-account; Path=/"}
    with served(desk.hub.app) as port, httpx2.Client(
        base_url=f"http://127.0.0.1:{port}", headers={"x-api-key": app["key"]}, trust_env=False
    ) as client:  # fmt: skip
        script = Script(chat_stream({"content": "x"}, usage=CHAT_USAGE), headers=cookie)
        desk.vendors.script(OPENAI, script)
        client.post("/v1/chat/completions", json=SAID)
        used = desk.vendors.asked[0][1].headers["authorization"]
        with desk.hub.session() as session:
            gone = first if used.endswith("0001") else second
            session.execute(update(accounts.Account).where(accounts.Account.id == gone).values(paused=True))
        client.post("/v1/chat/completions", json=SAID)
    sent = [
        (request.headers["authorization"], request.headers.get("cookie")) for _, request in desk.vendors.asked
    ]
    assert len({key for key, _ in sent}) == 2 and [cookie for _, cookie in sent] == [None, None]
    assert json.dumps(sent)


# ------------------------------------------------------------------ limits


def _head(key: str, length: int) -> bytes:
    lines = (
        "POST /v1/chat/completions HTTP/1.1",
        "Host: x",
        f"X-Api-Key: {key}",
        f"Content-Length: {length}",
    )
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def _leave_after(desk: Desk, key: str, words: bytes) -> None:
    """A client that reads until it has the words, and hangs up."""
    body = json.dumps({**SAID, "model": "deepseek-flash", "stream": True}).encode()
    with served(desk.hub.app) as port, socket.create_connection(("127.0.0.1", port)) as link:
        link.sendall(_head(key, len(body)) + body)
        got = b""
        while words not in got:
            piece = link.recv(4096)
            assert piece, got
            got += piece
    deadline = time.monotonic() + 10
    while len(desk.requests()) == 0 or desk.requests()[0]["status"] != 499:
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_who_leaves_just_before_the_end_has_used_it_all_the_same(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The count comes last. The limit of a month could be got round for ever by not waiting for it."""
    desk.account("deepseek")
    desk.read_lists()
    app = desk.app(monthly_token_limit=100)
    events = chat_stream({"content": "the whole answer"}, usage=CHAT_USAGE)
    desk.vendors.script(DEEPSEEK, Script([events[0], 0.4, *events[1:]]))
    _leave_after(desk, app["key"], b"the whole answer")
    (shown,) = desk.hub.call("GET", "/gateway/apps")
    assert shown["used_tokens"] == 120 and desk.requests()[0]["tokens"]["total"] == 120
    assert desk.ask(app["key"], model="deepseek-flash").json()["error"]["code"] == "gateway_limit_reached"

    # What takes longer is let go of, and not known. It is not guessed either.
    monkeypatch.setattr(serving, "COUNT_ON_SECONDS", 0.2)
    other = desk.app(name="Other")
    desk.vendors.script(DEEPSEEK, Script([events[0], 30.0, *events[1:]]))
    began = time.monotonic()
    _leave_after(desk, other["key"], b"the whole answer")
    assert desk.requests()[0]["tokens"] is None and time.monotonic() - began < 10


def test_one_application_does_not_take_all_the_room(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(serving, "AT_ONCE", 2)
    desk.account("deepseek")
    desk.read_lists()
    greedy, other = desk.app(name="Greedy"), desk.app(name="Other")
    slow = [Script([1.5, *chat_stream({"content": "x"}, usage=CHAT_USAGE)]) for _ in range(2)]
    desk.vendors.script(DEEPSEEK, *slow)
    first = [
        threading.Thread(target=desk.ask, args=(greedy["key"],), kwargs={"model": "deepseek-flash"})
        for _ in range(2)
    ]
    for thread in first:
        thread.start()
    deadline = time.monotonic() + 5
    while len(desk.vendors.asked) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    third = desk.ask(greedy["key"], model="deepseek-flash")
    assert (third.status_code, third.json()["error"]["code"]) == (429, "gateway_too_many_at_once")
    assert desk.ask(other["key"], model="deepseek-flash").status_code == 200
    for thread in first:
        thread.join()
    assert desk.ask(greedy["key"], model="deepseek-flash").status_code == 200


def test_many_applications_of_one_person_do_not_either(team: Team, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody limits how many applications somebody connects: twelve of them once took every connection."""
    monkeypatch.setattr(serving, "AT_ONCE_PERSON", 3)
    desk = team.desk
    members = team.app()
    login_owner(team.hub.client)
    keys = [desk.app(name=f"Mine {number}")["key"] for number in range(4)]
    desk.vendors.script(OPENAI, *[Script([1.5, *chat_stream({"content": "x"})]) for _ in range(3)])
    first = [threading.Thread(target=desk.ask, args=(key,)) for key in keys[:3]]
    for thread in first:
        thread.start()
    deadline = time.monotonic() + 5
    while len(desk.vendors.asked) < 3:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    fourth = desk.ask(keys[3])
    assert (fourth.status_code, fourth.json()["error"]["code"]) == (429, "gateway_person_too_many_at_once")
    assert fourth.headers["retry-after"]
    assert desk.ask(members["key"]).status_code == 200, "somebody else is not in the way of anybody"
    for thread in first:
        thread.join()
    assert desk.ask(keys[3]).status_code == 200


def test_no_room_here_is_not_the_accounts_fault(ready: tuple[Desk, dict[str, Any]]) -> None:
    desk, app = ready
    desk.vendors.script(OPENAI, Script(error=httpx2.PoolTimeout("full")))
    answer = desk.ask(app["key"])
    assert (answer.status_code, answer.json()["error"]["code"]) == (503, "upstream_no_room")
    with desk.hub.session() as session:
        assert session.scalars(select(Cooldown)).all() == []


def test_a_model_that_is_refused_does_not_take_the_account_from_the_others(
    ready: tuple[Desk, dict[str, Any]],
) -> None:
    desk, app = ready
    other = desk.app(name="Other")
    words = "Project `proj_1` does not have access to model `gpt-5.5-mini`"
    desk.vendors.script(OPENAI, Script(body={"error": {"message": words}}, status=403))
    assert desk.ask(app["key"], model="gpt-5.5-mini").status_code == 502
    assert desk.ask(other["key"]).status_code == 200
    desk.vendors.script(
        OPENAI, Script(body={"error": {"message": "Your country is not supported"}}, status=403)
    )
    desk.ask(app["key"])
    assert desk.ask(other["key"]).status_code != 200  # that is about all of it


@pytest.mark.parametrize(
    "wait", ["99999999999999", "1e400", "-5", "31536000", "Fri, 31 Dec 9999 23:59:59 GMT", "²"]
)
def test_nobody_is_believed_who_says_come_back_next_year(
    ready: tuple[Desk, dict[str, Any]], wait: str
) -> None:
    desk, app = ready
    headers = {"retry-after": wait} if wait.isascii() else {"retry-after-ms": "9" * 400}
    desk.vendors.script(OPENAI, Script(body={"error": {"message": "slow down"}}, status=429, headers=headers))
    assert desk.ask(app["key"]).status_code == 429
    with desk.hub.session() as session:
        rests = [row.until for row in session.scalars(select(Cooldown))]
    assert all(until is None or until < utcnow() + timedelta(days=8) for until in rests)


# ------------------------------------------------------------------ what comes in

ODD = {
    "deep": b'{"model":"gpt-5.5","messages":' + b"[" * 200_000 + b"]" * 200_000 + b"}",
    "half a character": b'{"model":"gpt-5.5","messages":[{"role":"user","content":"\\ud800"}]}',
    "half a character as a model": b'{"model":"\\ud800","messages":[]}',
    "half a character, raw": b'{"model":"gpt-5.5","messages":[{"role":"user","content":"\xed\xa0\x80"}]}',
    "not a number": b'{"model":"gpt-5.5","temperature":NaN,"messages":[{"role":"user","content":"x"}]}',
    "a long number": b'{"model":"gpt-5.5","max_tokens":' + b"9" * 6000 + b',"messages":[]}',
    "not text": b"\xff\xfe\x00",
    "a list": b"[]",
    "empty": b"",
    "very many values": b'{"model":"gpt-5.5","messages":[' + b"1," * 1_100_000 + b"1]}",
}


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/responses", "/v1/messages"])
@pytest.mark.parametrize("name", ODD)
def test_what_cannot_be_read_is_refused(ready: tuple[Desk, dict[str, Any]], name: str, path: str) -> None:
    desk, app = ready
    headers = {"x-api-key": app["key"], "content-type": "application/json"}
    assert TestClient(desk.hub.app).post(path, content=ODD[name], headers=headers).status_code == 400
    assert desk.vendors.asked == []


def test_whole_characters_go_through_however_they_are_written(ready: tuple[Desk, dict[str, Any]]) -> None:
    desk, app = ready
    body = b'{"model":"gpt-5.5","messages":[{"role":"user","content":"\\ud83d\\ude00 \xe4\xbd\xa0"}]}'
    answer = TestClient(desk.hub.app).post(
        "/v1/chat/completions", content=body, headers={"x-api-key": app["key"]}
    )
    assert answer.status_code == 200
    assert json.loads(desk.vendors.asked[-1][1].content)["messages"][0]["content"] == "\U0001f600 你"


@pytest.mark.parametrize("header", ["anthropic-version", "anthropic-beta"])
def test_an_odd_header_stays_here(desk: Desk, header: str) -> None:
    desk.account("openrouter")
    desk.read_lists()
    app = desk.app()
    headers = [(b"x-api-key", app["key"].encode()), (header.encode(), b"caf\xe9")]
    body = json.dumps({**SAID, "model": "anthropic/claude-opus-5.6", "max_tokens": 5}).encode()
    desk.vendors.script(ROUTER, Script(messages_stream({"type": "text", "text": "hallo"})))
    answer = TestClient(desk.hub.app).post("/v1/messages", content=body, headers=headers)
    assert answer.status_code == 200, answer.text
    assert all(value.isascii() for value in desk.vendors.asked[-1][1].headers.values())


def test_half_a_request_is_not_waited_for(
    ready: tuple[Desk, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reading, "QUIET_SECONDS", 0.3)
    desk, app = ready
    with served(desk.hub.app) as port, socket.create_connection(("127.0.0.1", port)) as link:
        link.sendall(_head(app["key"], 100) + b"{")
        link.settimeout(8)
        assert b" 400 " in link.recv(100)


def test_an_application_learns_nothing_of_other_pools(team: Team) -> None:
    app = team.app()
    login_owner(team.hub.client)
    there, nowhere = (
        team.desk.ask(app["key"], model=m).json()["error"] for m in ("deepseek-flash", "no-such")
    )
    assert there["code"] == nowhere["code"] == "gateway_model_unknown"
    assert there["message"].replace("deepseek-flash", "no-such") == nowhere["message"]


# ------------------------------------------------------------------ a service that means harm


@pytest.fixture
def endless(desk: Desk) -> Iterator[Callable[[str], tuple[str, list[int]]]]:
    """``endless(what)``: the key of an application that asks a service at an address of one's own, which
    sends without end, and how many bytes it got rid of."""
    servers: list[ThreadingHTTPServer] = []
    gateway = desk.hub.app.state.gateway
    kept = gateway.transport

    def make(what: str) -> tuple[str, list[int]]:
        sent = [0]

        class Service(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("content-length") or 0))
                stream = what == "one line of a stream"
                self.send_response(500 if what == "error" else 200)
                self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
                self.end_headers()
                try:
                    self.wfile.write(b"data: " if stream else b"")
                    while sent[0] < 400 * 2**20:
                        self.wfile.write(b"x" * 65536)
                        sent[0] += 65536
                except OSError:
                    pass

            def do_GET(self) -> None:
                self.do_POST()

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
        servers.append(server)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        gateway.transport = None
        gateway._clients.clear()
        desk.hub.account("Own", provider="custom", base_url=f"http://127.0.0.1:{server.server_port}/v1")
        return desk.app()["key"], sent

    yield make
    gateway.transport = kept
    gateway._clients.clear()
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("what", ["answer", "error", "one line of a stream"])
def test_an_answer_without_end_is_not_kept(
    desk: Desk, endless: Callable[[str], tuple[str, list[int]]], what: str
) -> None:
    key, sent = endless(what)
    began = time.monotonic()
    assert desk.ask(key, model="m", stream=what == "one line of a stream").status_code == 502
    assert sent[0] < 120 * 2**20 and time.monotonic() - began < 10


# ------------------------------------------------------------------ the clock


def test_a_clock_that_is_set_back_loses_no_tokens(
    ready: tuple[Desk, dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Corrected by a day while the answer is on its way: the request ends before it began."""
    desk, app = ready
    monkeypatch.setattr(records, "utcnow", lambda: utcnow() - timedelta(days=1))
    assert desk.ask(app["key"]).status_code == 200
    (kept,) = desk.requests()
    assert kept["tokens"] is not None and 0 <= kept["duration_ms"] < 60_000
    with desk.hub.session() as session:
        used = session.scalars(select(UsageRecord)).one()
        assert used.duration_ms == kept["duration_ms"]
