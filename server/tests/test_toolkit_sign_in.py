"""ThingPrism signs in at an MCP server: from the button to the tools it then shows, what is refused on
the way, and where the token goes and does not go."""

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.integrations.toolkit.servers import Server
from thingprism.integrations.toolkit.sign_in import SignIn, SignInFailed
from thingprism.integrations.web import AddressRule
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.sharing import service as sharing
from thingprism.modules.sharing.schemas import ShareRef
from thingprism.modules.toolkit import asking, merging, sign_ins
from thingprism.modules.toolkit.models import ToolkitItem, ToolkitSignIn

from .conftest import add_member, login_as
from .fake_mcp_sign_in import SignInServer, query, sign_in_server
from .hub import Hub
from .test_toolkit import Working, here, home

__all__ = ["here", "home"]

HOME = "http://127.0.0.1:8736"
BACK = f"{HOME}/api/toolkit/sign-in"


@pytest.fixture
def board() -> Iterator[SignInServer]:
    with sign_in_server() as state:
        yield state


@pytest.fixture(autouse=True)
def _address(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.state.settings, "public_url", HOME)
    sign_ins._pending.clear()


def _item(hub: Hub, url: str, **more: Any) -> str:
    server = Server(transport="http", url=url, headers={"X-Team": "canary-team"})
    with hub.session() as session:
        row = ToolkitItem(
            workspace_id=hub.ws, kind="mcp", name="board", source="team",
            spec=server.without_secrets(), digest=server.digest, **more,
        )  # fmt: skip
        session.add(row)
        session.flush()
        row.complete_sealed = merging.seal(row.id, server.as_dict())
        return str(row.id)


def _come_back(app: FastAPI, values: dict[str, str]) -> Any:
    """Another browser than the one with the page: it has no cookies."""
    return TestClient(app).get(f"/api/toolkit/sign-in?{query(values)}")


def _until(true: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + 15
    while not (found := true()):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return found


def _sign_in(hub: Hub, board: SignInServer, id: str) -> None:
    page = hub.call("POST", f"/toolkit/{id}/sign-in")["url"]
    assert _come_back(hub.app, board.approve(page)).status_code == 200


# ------------------------------------------------------------------ the whole way


def test_from_the_button_to_the_tools(
    hub: Hub, here: Working, board: SignInServer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    id = _item(hub, board.url)
    before = hub.call("POST", f"/toolkit/{id}/test")
    assert (before["status"], before["signed_in"], before["tools"]) == ("needs_login", False, [])

    page = hub.call("POST", f"/toolkit/{id}/sign-in")["url"]
    back = board.approve(page)
    answer = _come_back(hub.app, back)
    assert answer.status_code == 200 and "登录完成" in answer.text and "Signed in" in answer.text
    assert answer.headers["cache-control"] == "no-store" and back["code"] not in answer.text

    def shown() -> Any:
        item = hub.call("GET", f"/toolkit/{id}")
        return item if item["tools"] else None

    item = _until(shown)
    assert (item["status"], item["signed_in"]) == ("ok", True) and item["tools"][0]["name"] == "read"
    # The token is for this server alone: the place that gave it out does not get it back unasked.
    with_token = {path for _, path, sign_in in board.seen if sign_in}
    assert with_token == {"/mcp"}
    hub.app.state.log_keeper.flush()
    with hub.session() as session:
        kept = str(vars(session.scalars(select(ToolkitSignIn)).one()))
        logged = "".join(str(vars(row)) for row in session.scalars(select(LogEventRow)))
    for secret in (*board.access, *board.refresh, back["code"], back["state"]):
        assert secret not in kept + logged + caplog.text + json.dumps(item)
    actions = [e for e in hub.call("GET", "/audit")["items"] if e["action"] == "toolkit.updated"]
    assert any("sign_in" in json.dumps(e) for e in actions)


def test_other_applications_use_it_through_the_gateway(hub: Hub, here: Working, board: SignInServer) -> None:
    id = _item(hub, board.url, public=True)
    _sign_in(hub, board, id)
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "x", "mcp": True})["key"]
    client = TestClient(hub.app, headers={"authorization": f"Bearer {key}"})
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "board__read"}}
    answer = client.post("/mcp", json=call).json()
    assert answer["result"]["content"][0]["text"] == "a page"
    assert not any(token in json.dumps(answer) for token in board.access)
    hub.app.state.public_mcp.close()
    hub.app.state.public_mcp._closed = False


# ------------------------------------------------------------------ coming back


def test_only_who_was_sent_away_may_come_back(hub: Hub, here: Working, board: SignInServer) -> None:
    id = _item(hub, board.url)

    def start() -> dict[str, str]:
        return board.approve(hub.call("POST", f"/toolkit/{id}/sign-in")["url"])

    for changes in (
        {"state": "guessed"},
        {"state": ""},
        {"code": "guessed"},
        {"iss": "https://evil.example"},
    ):
        assert _come_back(hub.app, start() | changes).status_code == 400, changes
    refused = {"state": start()["state"], "error": "access_denied", "error_description": "<b>canary</b>"}
    answer = _come_back(hub.app, refused)
    assert answer.status_code == 400 and "canary" not in answer.text
    good = start()
    assert _come_back(hub.app, good).status_code == 200
    assert _come_back(hub.app, good).status_code == 400  # once
    early = start()
    late = start()  # a second start makes the first one worthless
    assert _come_back(hub.app, early).status_code == 400
    assert _come_back(hub.app, late).status_code == 200


def test_it_does_not_wait_for_ever(
    hub: Hub, here: Working, board: SignInServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sign_ins, "GOOD_FOR", -1.0)
    back = board.approve(hub.call("POST", f"/toolkit/{_item(hub, board.url)}/sign-in")["url"])
    assert _come_back(hub.app, back).status_code == 400 and not board.forms


# ------------------------------------------------------------------ keeping it


def _server(hub: Hub, id: str) -> Server:
    with hub.app.state.session_factory() as session:
        known = merging.unseal(session.get_one(ToolkitItem, uuid.UUID(id)))
        assert known is not None
        return sign_ins.with_sign_in(session, uuid.UUID(id), Server.from_dict(known))


def _ends_soon(hub: Hub) -> None:
    with hub.session() as session:
        session.execute(update(ToolkitSignIn).values(good_until=utcnow() + timedelta(seconds=30)))


def test_it_is_renewed_in_time_and_only_once(hub: Hub, here: Working, board: SignInServer) -> None:
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    first = _server(hub, id).headers["Authorization"]
    assert _server(hub, id).headers["X-Team"] == "canary-team"
    _ends_soon(hub)
    found: list[str] = []
    asking = [
        threading.Thread(target=lambda: found.append(_server(hub, id).headers["Authorization"]))
        for _ in range(6)
    ]
    for one in asking:
        one.start()
    for one in asking:
        one.join(20)
    # The old refresh token is good once: two at a time would have ended the sign-in.
    assert len(set(found)) == 1 and found[0] != first and len(found) == 6
    assert [form["grant_type"] for form in board.forms] == ["authorization_code", "refresh_token"]


def test_when_it_has_ended_there_only_a_person_can_begin_again(
    hub: Hub, here: Working, board: SignInServer
) -> None:
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    _until(lambda: hub.call("GET", f"/toolkit/{id}")["tools"])
    _ends_soon(hub)
    board.refresh_works = False
    assert "Authorization" not in _server(hub, id).headers
    item = hub.call("GET", f"/toolkit/{id}")
    assert (item["status"], item["signed_in"]) == ("needs_login", False)
    assert len(board.forms) == 2
    _server(hub, id)
    assert len(board.forms) == 2  # not asked again and again


def test_a_place_that_is_down_does_not_end_the_sign_in(hub: Hub, here: Working, board: SignInServer) -> None:
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    _ends_soon(hub)
    with hub.session() as session:
        row = session.scalars(select(ToolkitSignIn)).one()
        row.place = row.place | {"token": "http://127.0.0.1:1/token"}
    assert _server(hub, id).headers["Authorization"]  # still good for a moment
    assert hub.call("GET", f"/toolkit/{id}")["signed_in"] is True


def test_signing_out_takes_it_back(hub: Hub, here: Working, board: SignInServer) -> None:
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    _until(lambda: hub.call("GET", f"/toolkit/{id}")["tools"])
    (refresh,) = board.refresh
    assert hub.call("DELETE", f"/toolkit/{id}/sign-in")["signed_in"] is False
    assert board.revoked == [refresh] and "Authorization" not in _server(hub, id).headers
    assert hub.call("DELETE", f"/toolkit/{id}/sign-in")["signed_in"] is False


def test_the_token_does_not_travel_to_a_computer(
    hub: Hub, here: Working, board: SignInServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tools are read by the server itself, with every computer switched off as well."""
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    _until(lambda: hub.call("GET", f"/toolkit/{id}")["tools"])

    def never(*_: Any, **__: Any) -> Any:
        raise AssertionError("a computer was asked")

    monkeypatch.setattr(asking, "ask", never)
    monkeypatch.setattr(asking, "device_for", never)
    assert hub.call("POST", f"/toolkit/{id}/test")["status"] == "ok"
    board.access.clear()  # taken back over there
    assert hub.call("POST", f"/toolkit/{id}/test")["status"] == "needs_login"


def test_a_token_without_an_end_is_renewed_as_well(hub: Hub, here: Working, board: SignInServer) -> None:
    board.seconds = None
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    with hub.session() as session:
        assert session.scalars(select(ToolkitSignIn)).one().good_until is not None


def test_the_token_goes_to_no_other_address(hub: Hub, here: Working, board: SignInServer) -> None:
    id = _item(hub, board.url)
    _sign_in(hub, board, id)
    elsewhere = Server(transport="http", url=f"{board.base}/other")
    with hub.app.state.session_factory() as session:
        assert not sign_ins.with_sign_in(session, uuid.UUID(id), elsewhere).headers


# ------------------------------------------------------------------ who, and where from


def test_who_may_sign_in(
    app: FastAPI, client: TestClient, hub: Hub, here: Working, board: SignInServer
) -> None:
    id = _item(hub, board.url)
    local = Server(transport="stdio", command="npx")
    with hub.session() as session:
        row = ToolkitItem(
            workspace_id=hub.ws, kind="mcp", name="l", source="team", spec=local.without_secrets()
        )
        session.add(row)
        session.flush()
        local_id = str(row.id)
    assert hub.refused("POST", f"/toolkit/{local_id}/sign-in")["code"] == "toolkit_sign_in_local"
    add_member(app, hub.workspace_id, "member@example.com", "member")
    login_as(client, "member@example.com")
    assert hub.refused("POST", f"/toolkit/{id}/sign-in")["status"] == 404  # the team's own, not shared
    with hub.session() as session:
        member = uuid.UUID(client.get("/api/auth/me").json()["id"])
        sharing.give(session, hub.ws, member, ShareRef(kind="toolkit"), by=None)
    for method in ("POST", "DELETE"):  # shared: they use it, and do not sign in for everybody
        assert hub.refused(method, f"/toolkit/{id}/sign-in")["status"] == 403


def test_without_a_way_back_it_does_not_begin(
    hub: Hub, here: Working, board: SignInServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    id = _item(hub, board.url)
    monkeypatch.setattr(hub.app.state.settings, "public_url", "http://tp.lan:8736")
    assert hub.refused("POST", f"/toolkit/{id}/sign-in")["code"] == "toolkit_sign_in_needs_address"
    assert not board.clients
    monkeypatch.setattr(hub.app.state.settings, "public_url", "https://tp.example/")
    hub.call("POST", f"/toolkit/{id}/sign-in")
    assert list(board.clients.values()) == [["https://tp.example/api/toolkit/sign-in"]]


# ------------------------------------------------------------------ servers that do not fit together


def _code(board: SignInServer, rule: AddressRule | None = None, url: str | None = None) -> str:
    talk = SignIn(rule or AddressRule())
    with pytest.raises(SignInFailed) as caught:
        talk.register(talk.find(url or board.url), BACK)
    return caught.value.code


def test_what_is_refused(board: SignInServer) -> None:
    about, place = dict(board.resource_metadata or {}), dict(board.issuer_metadata)

    board.resource_metadata = about | {"resource": "https://bank.example/mcp"}
    assert _code(board) == "mcp_sign_in_wrong"  # a token for somebody else
    board.resource_metadata = about | {"resource": f"{board.base}/mc"}
    assert _code(board) == "mcp_sign_in_wrong"  # the beginning of a name is not a folder
    board.resource_metadata = about | {"authorization_servers": []}
    assert _code(board) == "mcp_no_sign_in"
    board.resource_metadata = about | {"authorization_servers": ["http://93.184.215.14"]}
    assert _code(board) == "mcp_sign_in_not_secure"
    board.resource_metadata = about | {"authorization_servers": ["http://169.254.169.254"]}
    assert _code(board) == "address_never"
    board.resource_metadata = about

    board.issuer_metadata = place | {"issuer": "https://bank.example"}
    assert _code(board) == "mcp_sign_in_wrong"  # passes itself off as another place
    board.issuer_metadata = place | {"token_endpoint": "http://169.254.169.254/token"}
    assert _code(board) == "address_never"
    board.issuer_metadata = place | {"authorization_endpoint": "javascript:alert(1)"}
    assert _code(board) == "mcp_sign_in_wrong"  # it is opened in the user's browser
    board.issuer_metadata = place | {"code_challenge_methods_supported": ["plain"]}
    assert _code(board) == "mcp_sign_in_not_secure"
    board.issuer_metadata = {k: v for k, v in place.items() if k != "registration_endpoint"}
    assert _code(board) == "mcp_sign_in_elsewhere"
    board.issuer_metadata = place
    board.register_status = 403
    assert _code(board) == "mcp_sign_in_elsewhere"
    board.issuer_metadata = {}
    assert _code(board) == "mcp_no_sign_in"
    assert _code(board, AddressRule(own_network=False)) == "address_private"
    assert _code(board, url="http://127.0.0.1:1/mcp") == "mcp_sign_in_unreachable"


def test_a_server_from_before_is_its_own_place(board: SignInServer) -> None:
    board.resource_metadata = None
    talk = SignIn(AddressRule())
    place = talk.find(board.url)
    assert (place.issuer, place.resource) == (board.base, board.url)
    assert talk.register(place, BACK).client_id in board.clients


def test_what_the_page_is_asked(board: SignInServer) -> None:
    board.resource_metadata = dict(board.resource_metadata or {}) | {"scopes_supported": ["read", "write"]}
    board.issuer_metadata |= {"authorization_endpoint": f"{board.base}/authorize?tenant=7&state=x#top"}
    talk = SignIn(AddressRule())
    place = talk.find(board.url, {"Authorization": "canary", "X-Team": "t"})
    assert not any(sign_in for _, _, sign_in in board.seen)  # an old key is not shown around
    us = talk.register(place, BACK)
    page = urlsplit(talk.page(place, us, BACK, "the-state", "the-verifier"))
    asked = parse_qs(page.query)
    assert asked["tenant"] == ["7"] and asked["state"] == ["the-state"] and not page.fragment
    assert asked["scope"] == ["read write"] and asked["resource"] == [board.url]
    assert "the-verifier" not in page.query and us.client_id == asked["client_id"][0]
