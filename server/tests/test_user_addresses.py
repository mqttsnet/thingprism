"""A server that many share keeps out of its own network, whatever its members type in. Every way in is
tried against a real service on this machine, which must not hear a word."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from thingprism.app import create_app
from thingprism.core.config import Settings
from thingprism.integrations.llm import check_key
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.proxies.device import check_endpoint
from thingprism.integrations.toolkit.client import McpFailed, connect
from thingprism.integrations.toolkit.servers import Server
from thingprism.integrations.web import AddressRule
from thingprism.integrations.web.send import NotSent, post_json
from thingprism.modules.gateway.origin import HIDDEN, came_from

from .hub import Hub
from .proxy_fakes import Site, http_proxy, site

SHARED = AddressRule(own_network=False)
OWN = AddressRule()


@pytest.fixture
def inside() -> Iterator[Site]:
    """A service in the operator's network."""
    with site() as state:
        yield state


def test_the_setting_reaches_every_part(tmp_path: Any) -> None:
    app = create_app(Settings(data_dir=tmp_path, allow_private_addresses=False, embedded_runner=False))
    state = app.state
    for rule in (
        state.outbound.addresses, state.gateway._addresses, state.proxy_monitor._addresses,
        state.public_mcp._addresses,
    ):  # fmt: skip
        assert rule.own_network is False
    usual = create_app(Settings(data_dir=tmp_path / "own", embedded_runner=False))
    assert usual.state.outbound.addresses.own_network is True


def test_a_model_service(inside: Site, hub: Hub) -> None:
    address = f"http://127.0.0.1:{inside.port}/v1"
    provider = registry.get("custom")
    assert provider is not None and provider.gateway is not None
    custom = provider.gateway
    refused = check_key(custom, address, "sk-canary", None, addresses=SHARED)
    assert refused is not None and refused.kind == "address_refused" and refused.switches
    assert not inside.requests
    reached = check_key(custom, address, "sk-canary", None, addresses=OWN)
    assert reached is not None and reached.no_list and inside.requests, "it answers, but lists no models"

    inside.requests.clear()
    gateway = hub.app.state.gateway
    before, gateway._addresses = gateway._addresses, SHARED
    gateway._clients.clear()
    try:
        account = hub.account("Custom", provider="custom", base_url=address)
        with hub.session() as session:
            from thingprism.modules.accounts import service as accounts

            accounts.keep_key(hub.app.state.secret_box, accounts.get(session, hub.ws, account), "sk-canary")
        key = hub.call("POST", "/gateway/apps", status=201, json={"name": "x"})["key"]
        body = {"model": "m", "messages": [{"role": "user", "content": "x"}]}
        client = TestClient(hub.app)
        answer = client.post("/v1/chat/completions", json=body, headers={"authorization": f"Bearer {key}"})
        assert answer.status_code == 502
        assert answer.json()["error"]["code"] == "upstream_address_refused"
        assert not inside.requests and hub.row(account).status == "ok"  # nothing is wrong with the key
    finally:
        gateway._addresses = before
        gateway._clients.clear()


def test_an_mcp_server(inside: Site) -> None:
    server = Server(transport="http", url=f"http://127.0.0.1:{inside.port}/")
    link = connect(server, addresses=SHARED)
    with pytest.raises(McpFailed) as caught:
        link.greet(5)
    link.close()
    assert caught.value.code == "address_private" and not inside.requests


def test_a_webhook(inside: Site) -> None:
    url = f"http://127.0.0.1:{inside.port}/hook"

    def code(address: str, rule: AddressRule) -> str:
        with pytest.raises(NotSent) as caught:
            post_json(address, {"a": 1}, rule=rule)
        return caught.value.code

    assert code(url, SHARED) == "address_private" and not inside.requests
    assert post_json(url, {"a": 1}, rule=OWN) == (200, b"hello") and inside.requests[0][3] == b'{"a":1}'
    assert code("http://169.254.169.254/latest/meta-data", OWN) == "address_never"
    assert code("http://93.184.215.14/", OWN) == "not_secure"
    for wrong in (
        "",
        "ftp://x.example",
        "https://",
        "https://user:pw@x.example",
        "https://[",
        "http://x:99999/",
    ):
        assert code(wrong, OWN) == "bad_address"


def test_a_proxy(inside: Site) -> None:
    with http_proxy(inside.port) as proxy:
        endpoint = ProxyEndpoint("http", "127.0.0.1", proxy.port, addresses=SHARED)
        found = check_endpoint(endpoint, ["site.test:443"], look_up_exit=True, check_url="http://site.test/")
        assert found.error is not None and found.error.code == "proxy_not_allowed"
        assert not proxy.heads and not inside.requests
        assert "addresses" not in repr(endpoint)


# ------------------------------------------------------------------ who asks


@pytest.mark.parametrize(
    ("peer", "headers", "expected"),
    [
        ("127.0.0.1", {}, "127.0.0.1"),
        ("192.168.1.9", {}, "192.168.1.9"),
        ("203.0.113.5", {"x-forwarded-for": "203.0.113.5"}, "203.0.113.5"),  # as the server resolves it
        ("203.0.113.5", {"x-forwarded-for": "203.0.113.5:4711, 10.0.0.2"}, "203.0.113.5"),
        ("2001:db8::1", {"x-forwarded-for": "[2001:db8::1]:4711"}, "2001:db8::1"),
        ("172.17.0.1", {"x-forwarded-for": "203.0.113.5"}, HIDDEN),  # the proxy is not trusted
        ("127.0.0.1", {"x-forwarded-for": "127.0.0.1"}, HIDDEN),
        ("127.0.0.1", {"x-real-ip": "203.0.113.5"}, HIDDEN),
        ("127.0.0.1", {"cf-connecting-ip": "203.0.113.5"}, HIDDEN),
    ],
)
def test_where_a_request_comes_from(peer: str, headers: dict[str, str], expected: str) -> None:
    raw = [(name.encode(), value.encode()) for name, value in headers.items()]
    request = Request({"type": "http", "client": (peer, 5000), "headers": raw})
    assert came_from(request) == expected


def test_a_gateway_for_this_computer_does_not_answer_a_proxy(app: FastAPI, hub: Hub) -> None:
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "x"})["key"]
    client = TestClient(app, client=("127.0.0.1", 5000), headers={"x-api-key": key})
    assert client.get("/v1/models").status_code == 200
    behind = {"x-real-ip": "203.0.113.5"}
    assert client.get("/v1/models", headers=behind).status_code == 403
    hub.call("PUT", "/gateway", json={"enabled": True, "scope": "server"})
    assert client.get("/v1/models", headers=behind).status_code == 200
