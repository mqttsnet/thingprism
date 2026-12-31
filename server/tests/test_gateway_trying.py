"""测试 on the pages: one answer for a key, a model or a member of a pool, by the account's own way out."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.modules.accounts import service as accounts
from thingprism.modules.gateway.models import GatewayCatalog
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.usage.models import UsageRecord

from .conftest import add_member, login_as
from .hub import Hub
from .llm_fakes import FakeService
from .test_llm_trying import LIST, calls, refuses
from .together import at_once, meeting

KEY = "sk-canary-relay-00001"


class Relay:
    """A service that speaks one format at the address somebody has typed in."""

    def __init__(self) -> None:
        self.speaks = "messages"
        self.accepts = KEY
        self.asked: list[str] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request.url.path)
        given = request.headers.get("authorization", "") + request.headers.get("x-api-key", "")
        script = refuses(404, "Not Found")
        if self.accepts not in given:
            script = refuses(401, "invalid api key")
        elif request.url.path.endswith("/models"):
            script = LIST
        elif request.url.path.endswith("/messages") and self.speaks == "messages":
            script = calls("messages")
        elif request.url.path.endswith("/chat/completions") and self.speaks == "chat":
            script = calls("chat")
        return FakeService([script]).handle(request)


@pytest.fixture
def relay(app: FastAPI) -> Iterator[Relay]:
    service = Relay()
    gateway = app.state.gateway
    gateway.transport = httpx2.MockTransport(service.handle)
    gateway._clients.clear()
    yield service
    gateway.transport = None


def add(hub: Hub, speaks: str = "chat", **values: Any) -> str:
    account_id = hub.account("Relay", provider="custom", base_url="https://relay.test/v1", **values)
    with hub.session() as session:
        row = accounts.get(session, hub.ws, account_id)
        accounts.keep_key(hub.app.state.secret_box, row, KEY)
        row.options = {"speaks": speaks}
    return str(account_id)


def tried(hub: Hub, **asked: Any) -> dict[str, Any]:
    return hub.call("POST", "/gateway/models/test", json=asked)


def account(hub: Hub, id: str) -> dict[str, Any]:
    return next(a for a in hub.call("GET", "/accounts") if a["id"] == id)


def test_the_wrong_format_is_found_and_changed(hub: Hub, relay: Relay) -> None:
    id = add(hub)
    out = tried(hub, account_id=id)
    assert out["works"] and out["problem"]["code"] == "try_other_format" and out["fix"] == "format"
    assert out["format"] == "messages" and out["help"]["code"] == "hint/try_other_format"
    assert (out["account_name"], out["model"]) == ("Relay", "gpt-5.5-mini")
    assert KEY not in json.dumps(out)
    hub.call("PATCH", f"/accounts/{id}", json={"options": {"speaks": out["format"]}})
    out = tried(hub, account_id=id, model="gpt-5.5")
    assert out["works"] and out["problem"] is None and out["latency_ms"] is not None
    with hub.session() as session:
        assert len(session.get_one(GatewayCatalog, uuid.UUID(id)).models) == 3, "the list was read by the way"
        records = session.scalars(select(UsageRecord)).all()
    assert len(records) == 4 and {str(r.account_id) for r in records} == {id}, "every answer is counted"


def test_the_account_shows_what_was_found(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    relay.accepts = "another"
    assert tried(hub, account_id=id)["problem"]["code"] == "try_key_refused"
    assert account(hub, id)["status"] == "needs_login"
    relay.accepts = KEY
    assert tried(hub, account_id=id)["problem"] is None
    assert account(hub, id)["status"] == "ok"


def test_a_model_is_tried_with_who_would_answer(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    hub.call("POST", "/gateway/models/refresh")
    hub.call("POST", "/gateway/aliases", status=201, json={"name": "fast", "alias_of": "gpt-5.5-mini"})
    out = tried(hub, model="fast")
    assert (out["problem"], out["account_id"], out["model"]) == (None, id, "gpt-5.5-mini")
    nobody = tried(hub, model="nobody-has-it")
    assert nobody["problem"]["code"] == "gateway_model_unknown" and nobody["account_id"] is None
    assert hub.refused("POST", "/gateway/models/test", json={})["status"] == 422


def test_an_account_with_a_proxy_is_not_tried_without_it(hub: Hub, relay: Relay) -> None:
    with hub.session() as session:
        row = Proxy(workspace_id=hub.ws, name="Tokyo", kind="http", host="p.example", port=1080, state="down")
        session.add(row)
        session.flush()
        proxy_id = row.id
    id = add(hub, speaks="messages", proxy_id=proxy_id)
    out = tried(hub, account_id=id)
    assert not out["works"] and (out["problem"]["code"], out["fix"]) == ("proxy_down", "proxy")
    assert relay.asked == []


def test_only_who_looks_after_the_gateway_may(hub: Hub, relay: Relay, client: TestClient) -> None:
    id = add(hub)
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    login_as(client, "member@example.com")
    assert hub.refused("POST", "/gateway/models/test", json={"account_id": id})["status"] == 403
    assert relay.asked == []


def test_two_people_try_the_same_key(hub: Hub, relay: Relay) -> None:
    id = add(hub, speaks="messages")
    with meeting(hub.app, at="gateway_catalogs"):
        first, second = at_once(lambda: tried(hub, account_id=id), lambda: tried(hub, account_id=id))
    assert first["problem"] is None and second["problem"] is None
