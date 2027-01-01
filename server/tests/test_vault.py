"""The server that keeps somebody's locked list (modules/vault) and the way to it (runner/keeping.py): who
may fetch and replace a box, how much one person may leave here, and what the server knows of it."""

import base64
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations.sync.boxes import MAX_BOX, MAX_COMPUTERS
from thingprism.models import Base
from thingprism.modules.audit.models import SecurityEvent
from thingprism.modules.identity.models import User
from thingprism.modules.vault import service as vault
from thingprism.modules.vault.models import SyncComputer, SyncPairing, SyncVault
from thingprism.runner import joining, keeping
from thingprism.runner.joining import JoinRefused
from thingprism.runner.keeping import KeepingLink
from thingprism.runner.link import HttpLink, LinkError
from thingprism.runner.protocol import Ask

from .conftest import add_member
from .served import served
from .test_devices import add_device
from .together import at_once, person

ANN, BOB = "ann@example.com", "bob@example.com"
STRANGER = ("vault_stranger", "join_stranger")
"""Without HTTPS a computer cannot tell whether the server has forgotten it or is another one."""
BOX, OTHER_BOX = b"\x89a locked box" * 1000, b"another"


@dataclass
class Server:
    """As a computer reaches it: ``https`` through the app itself, ``http`` over a real connection."""

    app: FastAPI
    client: TestClient
    address: str
    transport: httpx2.BaseTransport | None
    made: list[KeepingLink] = field(default_factory=list)

    def link(self, client: TestClient | None = None) -> joining.JoinLink:
        """From the page of whoever is signed in there."""
        answer = (client or self.client).post("/api/vault/links")
        assert answer.status_code == 201, answer.text
        code = joining.read_link(answer.json()["link"])
        assert code == joining.read_link(answer.json()["app_link"]) and code.sync
        return joining.JoinLink(self.address, code.code, sync=True)

    def join(self, found: joining.JoinLink) -> KeepingLink:
        number = uuid.uuid4()
        return self.computer(number, keeping.join(found, number, self.transport))

    def computer(self, number: uuid.UUID, token: str) -> KeepingLink:
        made = KeepingLink(self.address, token, number, transport=self.transport)
        made.number = number  # type: ignore[attr-defined]
        self.made.append(made)
        return made


@pytest.fixture(params=["https", "http"])
def server(app: FastAPI, client: TestClient, workspace_id: str, request: Any) -> Iterator[Server]:
    app.state.join_limit.reset()
    app.state.vault_writes.reset()
    app.state.vault_tries.reset()
    if request.param == "https":
        outside = TestClient(app, base_url="https://sync.example.com")

        def carry(asked: httpx2.Request) -> httpx2.Response:
            said = outside.request(asked.method, str(asked.url), content=asked.read(), headers=asked.headers)
            return httpx2.Response(said.status_code, content=said.content)

        yield Server(app, client, "https://sync.example.com", httpx2.MockTransport(carry))
        return
    with served(app) as port:
        yield Server(app, client, f"http://127.0.0.1:{port}", None)


def refused(work: Any) -> str:
    with pytest.raises((JoinRefused, LinkError)) as failed:
        work()
    found = failed.value
    return found.reason.code if isinstance(found, JoinRefused) else found.code


# ---------------------------------------------------------------- the box


def test_a_box_goes_from_one_computer_to_another(server: Server) -> None:
    about = keeping.look(first := server.link(), server.transport)
    assert (about.person, about.holds, about.asks_computer) == ("Owner", False, False)
    a = server.join(first)
    assert a.read(0) == (0, None)
    a.write(0, 1, BOX)
    assert a.read(0) == (1, BOX) and a.read(1) == (1, None)
    second = server.link()
    assert keeping.look(second, server.transport).holds
    b = server.join(second)
    assert b.read(0) == (1, BOX)
    b.write(1, 5, OTHER_BOX)  # the number is the computers' affair, as long as it grows
    assert a.read(1) == (5, OTHER_BOX)
    shown = server.client.get("/api/vault").json()
    assert (shown["allowed"], shown["computers"], shown["size"]) == (True, 2, len(OTHER_BOX))


def test_a_box_made_from_an_old_one_is_not_taken(server: Server) -> None:
    a, b = server.join(server.link()), server.join(server.link())
    a.write(0, 1, BOX)
    for after, number in ((0, 2), (3, 4), (1, 1), (2, 1)):
        assert (
            refused(lambda after=after, number=number: b.write(after, number, OTHER_BOX)) == "vault_moved_on"
        )
    assert a.read(0) == (1, BOX)


@pytest.mark.parametrize("before", [0, 1])
def test_of_two_at_the_same_moment_one_is_taken(server: Server, before: int) -> None:
    a, b = server.join(server.link()), server.join(server.link())
    if before:
        a.write(0, before, b"before")
    found = at_once(lambda: a.write(before, 2, b"from a"), lambda: b.write(before, 2, b"from b"))
    lost = [f for f in found if f is not None]
    assert [type(f) for f in lost] == [LinkError] and lost[0].code == "vault_moved_on"
    assert a.read(0) == (2, b"from a" if found[0] is None else b"from b")


def test_whoever_waits_hears_of_it_at_once(server: Server) -> None:
    a, b = server.join(server.link()), server.join(server.link())
    began = time.monotonic()
    heard, _ = at_once(lambda: b.read(0, wait_seconds=25), lambda: (time.sleep(0.5), a.write(0, 1, BOX)))
    assert heard == (1, BOX) and time.monotonic() - began < 20
    assert b.read(1, wait_seconds=0.3) == (1, None)


# ---------------------------------------------------------------- who may


def test_a_link_works_once_and_not_for_long(server: Server) -> None:
    link = server.link()
    server.join(link)
    assert refused(lambda: server.join(link)) == "vault_link_gone"
    before = server.link()
    late = server.link()  # the one before is over
    assert refused(lambda: keeping.look(before, server.transport)) == "vault_link_gone"
    with server.app.state.session_factory.begin() as session:
        for row in session.scalars(select(SyncPairing)):
            row.expires_at = utcnow() - timedelta(seconds=1)
    assert refused(lambda: server.join(late)) == "vault_link_gone"


def test_two_computers_with_one_link(server: Server) -> None:
    link = server.link()
    found = at_once(lambda: server.join(link), lambda: server.join(link))
    assert sorted(type(f).__name__ for f in found) == ["JoinRefused", "KeepingLink"]
    assert server.client.get("/api/vault").json()["computers"] == 1


def test_the_page_hears_whether_the_link_was_used(server: Server) -> None:
    made = server.client.post("/api/vault/links").json()
    path = f"/api/vault/links/{made['id']}"
    assert server.client.get(path).json() == {"state": "waiting"}
    code = joining.read_link(made["link"]).code
    server.join(joining.JoinLink(server.address, code, sync=True))
    assert server.client.get(path).json() == {"state": "used"}


def test_wrong_codes_are_not_tried_for_long(server: Server) -> None:
    def wrong() -> str:
        link = joining.JoinLink(server.address, joining.new_code(), sync=True)
        return refused(lambda: keeping.look(link, server.transport))

    found = [wrong() for _ in range(11)]
    assert found == ["vault_link_gone"] * 10 + ["too_many_requests"]


def test_nobody_reaches_the_box_of_somebody_else(server: Server, workspace_id: str) -> None:
    for email in (ANN, BOB):
        add_member(server.app, workspace_id, email, "member")
    ann, bob = person(server.app, ANN), person(server.app, BOB)
    a, b = server.join(server.link(ann)), server.join(server.link(bob))
    a.write(0, 1, BOX)
    assert b.read(0) == (0, None)
    b.write(0, 1, OTHER_BOX)
    assert (a.read(0), b.read(0)) == ((1, BOX), (1, OTHER_BOX))
    b.remove(a.number)  # type: ignore[attr-defined]
    assert a.read(1) == (1, None)
    assert bob.delete("/api/vault").status_code == 204
    assert a.read(0) == (1, BOX) and refused(lambda: b.read(0)) in STRANGER
    assert ann.get("/api/vault").json()["computers"] == 1
    assert TestClient(server.app).get("/api/vault").status_code == 401


def test_somebody_who_was_locked_out_gets_nothing(server: Server, workspace_id: str) -> None:
    add_member(server.app, workspace_id, ANN, "member")
    ann = person(server.app, ANN)
    a, waiting = server.join(server.link(ann)), server.link(ann)
    a.write(0, 1, BOX)
    with server.app.state.session_factory.begin() as session:
        session.scalars(select(User).where(User.email == ANN)).one().status = "disabled"
    assert refused(lambda: a.read(0)) in STRANGER
    assert refused(lambda: server.join(waiting)) == "vault_link_gone"
    with server.app.state.session_factory.begin() as session:
        session.delete(session.scalars(select(User).where(User.email == ANN)).one())
    with server.app.state.session_factory.begin() as session:
        assert [session.scalar(select(m)) for m in (SyncVault, SyncComputer, SyncPairing)] == [None] * 3


def test_a_number_somebody_has_is_not_given_again(server: Server) -> None:
    a = server.join(server.link())
    number = a.number  # type: ignore[attr-defined]
    assert refused(lambda: keeping.join(server.link(), number, server.transport)) == "vault_number_taken"
    a.write(0, 1, BOX)


def test_its_number_does_not_make_it_a_computer_that_starts_windows(
    server: Server, workspace_id: str
) -> None:
    """The computers here choose their numbers themselves, and could choose that of somebody's computer."""
    device = uuid.UUID(str(add_device(server.app, workspace_id, "owner@example.com", "laptop")))
    token = keeping.join(server.link(), device, server.transport)
    server.computer(device, token).write(0, 1, BOX)
    for device_id in (device, None):
        posing = HttpLink("http://x", token, device_id=device_id, transport=_plain(server))
        assert refused(lambda posing=posing: posing.ask(Ask(wait_seconds=0))) in (
            "join_stranger",
            "invalid_runner_token",
        )
    real = KeepingLink("https://x", "token-laptop", device, transport=_plain(server))
    assert refused(lambda: real.read(0)) == "vault_stranger"


def _plain(server: Server) -> httpx2.BaseTransport:
    inside = TestClient(server.app)

    def carry(asked: httpx2.Request) -> httpx2.Response:
        said = inside.request(asked.method, asked.url.path, content=asked.read(), headers=asked.headers)
        return httpx2.Response(said.status_code, content=said.content)

    return httpx2.MockTransport(carry)


# ---------------------------------------------------------------- how much


def test_what_one_person_may_leave_here(server: Server) -> None:
    computers = [server.join(server.link()) for _ in range(MAX_COMPUTERS)]
    link = server.link()
    assert refused(lambda: server.join(link)) == "vault_full"
    computers[0].remove(computers[1].number)  # type: ignore[attr-defined]
    server.join(link)  # it was not used up
    computers[0].write(0, 1, b"x" * MAX_BOX)
    assert len(computers[0].read(0)[1] or b"") == MAX_BOX
    more = keeping.VaultWrite.model_construct(after=1, number=2, box="A" * (keeping.MAX_TEXT + 4))
    assert refused(lambda: computers[0]._say("/write", more)) == "validation_error"
    assert refused(lambda: computers[1].read(0)) in STRANGER


def test_not_too_often(server: Server) -> None:
    a, b = server.join(server.link()), server.join(server.link())
    for n in range(10):
        a.write(n, n + 1, BOX)
    assert refused(lambda: a.write(10, 11, BOX)) == "vault_busy"
    b.write(10, 11, OTHER_BOX)  # each for itself


def test_tries_that_come_to_nothing_count_too(server: Server) -> None:
    a = server.join(server.link())
    a.write(0, 1, BOX)
    found = [refused(lambda: a.write(0, 2, BOX)) for _ in range(40)]
    assert found == ["vault_moved_on"] * 39 + ["vault_busy"]


def test_nobody_can_use_up_the_numbers(server: Server) -> None:
    a = server.join(server.link())
    now = keeping.HIGHEST - 10**9
    a.write(0, now, BOX)  # the first one says where it begins: the box may have been lost here
    assert refused(lambda: a.write(now, now + keeping.JUMP + 1, BOX)) == "vault_number_too_high"
    a.write(now, now + keeping.JUMP, OTHER_BOX)
    assert a.read(0) == (now + keeping.JUMP, OTHER_BOX)


# ---------------------------------------------------------------- letters between two computers


def _invited(server: Server, a: KeepingLink) -> tuple[joining.JoinLink, uuid.UUID]:
    link = joining.JoinLink(server.address, joining.new_code(), sync=True)
    return link, a.invite(link).id


def test_a_computer_lets_another_one_in(server: Server) -> None:
    a = server.join(server.link())
    link, invitation = _invited(server, a)
    assert keeping.look(link, server.transport).asks_computer
    assert a.hand_over(invitation, None) is None
    b = server.join(link)
    assert b.ask_for_key("question") is None
    assert a.hand_over(invitation, None) == "question"
    assert a.hand_over(invitation, "answer") == "question"
    assert b.ask_for_key(None) == "answer"


def test_letters_are_for_the_two_only(server: Server) -> None:
    a, stranger = server.join(server.link()), server.join(server.link())
    link, invitation = _invited(server, a)
    b = server.join(link)
    b.ask_for_key("question")
    assert refused(lambda: stranger.hand_over(invitation, "false")) == "vault_link_gone"
    assert refused(lambda: b.hand_over(invitation, "false")) == "vault_link_gone"
    assert stranger.ask_for_key("false") is None  # it came with a link of the page: nobody reads this
    assert a.hand_over(invitation, None) == "question" and b.ask_for_key(None) is None
    with server.app.state.session_factory.begin() as session:
        session.get_one(SyncPairing, invitation).expires_at = utcnow()
    assert refused(lambda: b.ask_for_key(None)) == "vault_link_gone"
    with server.app.state.session_factory.begin() as session:
        vault.sweep(session, utcnow() + timedelta(hours=2))
        assert session.scalar(select(SyncPairing)) is None


# ---------------------------------------------------------------- another number, and going


def test_a_computer_gets_another_number(server: Server) -> None:
    a = server.join(server.link())
    a.write(0, 1, BOX)
    number = uuid.uuid4()
    copy = server.computer(number, a.again(number, replaces=False))
    assert copy.read(0) == a.read(0) == (1, BOX)
    last = uuid.uuid4()
    restored = server.computer(last, a.again(last, replaces=True))
    assert restored.read(0) == (1, BOX)
    assert refused(lambda: a.read(0)) in STRANGER


def test_leaving_and_taking_the_box_along(server: Server) -> None:
    a, b = server.join(server.link()), server.join(server.link())
    a.write(0, 1, BOX)
    assert refused(lambda: a.go(erase=True)) == "vault_not_last"
    a.go(erase=False)
    assert b.read(0) == (1, BOX)
    b.go(erase=True)
    assert server.client.get("/api/vault").json() == {
        "allowed": True,
        "computers": 0,
        "size": 0,
        "changed_at": None,
    }


def test_a_server_that_does_not_offer_it(server: Server, workspace_id: str) -> None:
    a, link = server.join(server.link()), server.link()
    a.write(0, 1, BOX)
    add_member(server.app, workspace_id, ANN, "admin")
    assert person(server.app, ANN).put("/api/vault/allowed", json={"allowed": False}).status_code == 403
    switched = server.client.put("/api/vault/allowed", json={"allowed": False}).json()
    assert switched == {"allowed": False, "people": 1, "size": len(BOX)}
    assert server.client.get("/api/admin/system").json()["sync"] == switched
    for work in (lambda: a.read(0), lambda: a.write(1, 2, BOX), lambda: keeping.look(link, server.transport)):
        assert refused(work) == "vault_not_allowed"
    assert server.client.post("/api/vault/links").status_code == 403
    server.client.put("/api/vault/allowed", json={"allowed": True})
    assert a.read(0) == (1, BOX)  # nothing was lost


# ---------------------------------------------------------------- what the server knows


def test_no_code_token_or_letter_can_be_found_here(server: Server, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    a = server.join(first := server.link())
    link, invitation = _invited(server, a)
    number = uuid.uuid4()
    token = keeping.join(link, number, server.transport)
    server.computer(number, token).write(0, 1, BOX)
    a.hand_over(invitation, "x")
    secrets = [first.code, joining.written(first.code), link.code, joining.written(link.code), token]
    secrets += [base64.b64encode(joining.answer_key(c.code)).decode() for c in (first, link)]
    with server.app.state.engine.connect() as conn:
        tables = [conn.execute(select(t)) for t in Base.metadata.sorted_tables]
        rows = [str(tuple(row)) for found in tables for row in found]
    everything = "\n".join([*rows, caplog.text])
    assert BOX.hex()[:20] not in everything and len(rows) > 5
    assert [s for s in secrets if s in everything] == []


def test_the_security_log_names_no_computer(server: Server) -> None:
    a = server.join(server.link())
    b = server.join(server.link())
    a.remove(b.number)  # type: ignore[attr-defined]
    server.client.delete("/api/vault")
    with server.app.state.session_factory.begin() as session:
        events = session.scalars(select(SecurityEvent).order_by(SecurityEvent.id)).all()
        found = [(e.action, e.email, e.details) for e in events if e.action.startswith("sync.")]
    assert [action for action, *_ in found] == ["sync.computer_added"] * 2 + [
        "sync.computer_removed",
        "sync.erased",
    ]
    assert {email for _, email, _ in found} == {"owner@example.com"} and found[-1][2] == {"computers": 1}


# ---------------------------------------------------------------- the links


def test_a_link_for_sync_does_not_connect_a_computer() -> None:
    link = joining.JoinLink("https://sync.example.com", joining.new_code(), sync=True)
    for form in (link.page, link.app):
        assert joining.read_link(form) == link
    other = joining.JoinLink(link.server, link.code)
    assert [joining.read_link(f).sync for f in (other.page, other.app)] == [False, False]


def test_nonsense_from_a_server_is_no_answer() -> None:
    for content in (b"", b"[]", b'{"number":1,"box":"%%"}', b'{"number":"x"}'):
        transport = httpx2.MockTransport(lambda _, content=content: httpx2.Response(200, content=content))
        link = KeepingLink("https://sync.example.com", "t", uuid.uuid4(), transport=transport)
        with pytest.raises(LinkError) as failed:
            link.read(0)
        assert failed.value.answered and not failed.value.lasting
