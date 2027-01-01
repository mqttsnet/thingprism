"""An API key that a link offers: what adding it would mean, without adding it."""

import json
import logging
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.integrations.web import AddressRule
from thingprism.modules.accounts import offers
from thingprism.modules.accounts.models import Account
from thingprism.modules.logs.models import LogEventRow

from .conftest import add_member, login_as
from .hub import Hub

KEY = "sk-canary-offered"
SITE, INSIDE = "api.example.com", "inside.example.com"
ADDRESSES = {SITE: "93.184.216.34", "thingroute.com": "93.184.216.35", INSIDE: "10.0.0.7"}


@pytest.fixture(autouse=True)
def names(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(host: str, port: int, **_: Any) -> list[Any]:
        if host not in ADDRESSES:
            raise OSError("unknown")
        return [(0, 0, 0, "", (ADDRESSES[host], port))]

    monkeypatch.setattr(offers, "PUBLIC", AddressRule(own_network=False, resolver=resolve))


def offer(hub: Hub, address: str, **more: Any) -> dict[str, Any]:
    return hub.call("POST", "/accounts/offer", json={"address": address, "api_key": KEY} | more)


def test_whose_service_it_is_and_where_the_key_would_go(hub: Hub) -> None:
    found = offer(hub, "https://thingroute.com")
    assert found == {
        "provider": "thingroute",
        "base_url": None,
        "host": "thingroute.com",
        "options": {"speaks": "auto"},
        "known": None,
    }
    found = offer(hub, "https://api.example.com/v1", format="messages")
    assert (found["provider"], found["base_url"], found["host"]) == (
        "custom",
        "https://api.example.com/v1",
        "api.example.com",
    )
    assert found["options"] == {"speaks": "messages"}
    # A name that only looks like one of a vendor is not the vendor's.
    found = offer(hub, "https://thingroute.com.example.net")
    assert (found["provider"], found["host"]) == ("custom", "thingroute.com.example.net")
    with hub.session() as session:
        assert session.scalars(select(Account)).all() == [], "nothing is kept"


def test_what_a_page_cannot_add(hub: Hub) -> None:
    def refused(address: str, **more: Any) -> str:
        return hub.refused("POST", "/accounts/offer", json={"address": address, "api_key": KEY} | more)[
            "code"
        ]

    assert refused("http://api.example.com") in ("offer_no_https", "base_url_invalid")
    assert refused("http://192.168.1.2") == "offer_no_https"
    for inside in (
        "https://192.168.1.2",
        "https://127.0.0.1:8736",
        "https://inside.example.com",
        "https://169.254.169.254",
    ):
        assert refused(inside) == "offer_not_public", inside
    assert refused("https://api.example.com", format="telepathy") == "validation_error"
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    assert refused("https://api.example.com") == "permission_denied"


def test_one_that_is_there_already_is_named(hub: Hub) -> None:
    hub.serve_keys()
    body = {"provider": "thingroute", "name": "主力", "api_key": KEY, "options": {"speaks": "auto"}}
    hub.call("POST", "/accounts", status=201, json=body)
    assert offer(hub, "https://thingroute.com/v1")["known"] == "主力"
    assert offer(hub, "https://api.example.com")["known"] is None, (
        "the same key for another host is another one"
    )
    assert offer(hub, "https://thingroute.com", api_key="sk-other")["known"] is None


def test_the_key_is_written_down_nowhere(hub: Hub, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    offer(hub, "https://api.example.com")
    hub.refused("POST", "/accounts/offer", json={"address": "https://10.0.0.1", "api_key": KEY})
    hub.refused(
        "POST", "/accounts/offer", json={"address": "https://api.example.com", "api_key": KEY, "format": "x"}
    )
    hub.app.state.log_keeper.flush()
    with hub.session() as session:
        rows = [[str(v) for v in vars(row).values()] for row in session.scalars(select(LogEventRow))]
    assert KEY not in json.dumps(rows) + caplog.text
