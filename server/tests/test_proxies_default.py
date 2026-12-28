"""Deleting a proxy that something else points to: nobody connects directly without having said so."""

import uuid

import pytest

from .hub import Hub

KEY = "openai sk-abcdefghijklmnop12"


def _proxy(hub: Hub, name: str) -> str:
    body = {"kind": "http", "host": f"{name}.proxy.example", "port": 8080, "name": name}
    return hub.call("POST", "/proxies", status=201, json=body)["id"]


def _default(hub: Hub) -> str | None:
    return hub.call("GET", "/proxy-settings")["default_proxy_id"]


@pytest.fixture
def usual(hub: Hub) -> str:
    hub.serve_keys()
    id = _proxy(hub, "usual")
    hub.call("PUT", "/proxy-settings", json={"default_proxy_id": id})
    return id


@pytest.mark.parametrize("move_to", [None, "direct", "pause"])
def test_the_one_for_new_accounts_stays_until_another_is_chosen(
    hub: Hub, usual: str, move_to: str | None
) -> None:
    """``direct`` was said for the accounts that are there, not for those that are added later."""
    account = hub.account("Key", provider="openai", proxy_id=uuid.UUID(usual)) if move_to else None
    params = {"move_to": move_to} if move_to else {}
    refused = hub.refused("DELETE", f"/proxies/{usual}", params=params)
    assert (refused["status"], refused["code"]) == (409, "proxy_is_default") and _default(hub) == usual
    if account is not None:  # nothing was done by half
        row = hub.row(account)
        assert (str(row.proxy_id), row.paused) == (usual, False)
    added = hub.call("POST", "/accounts/import", json={"text": KEY})["created"]
    assert str(hub.row(uuid.UUID(added[0]["id"])).proxy_id) == usual

    hub.call("PUT", "/proxy-settings", json={"default_proxy_id": None})  # directly, said on purpose
    hub.call("DELETE", f"/proxies/{usual}", status=204, params={"move_to": "pause"})


def test_the_one_that_takes_its_place_is_for_new_accounts_as_well(hub: Hub, usual: str) -> None:
    other = _proxy(hub, "other")
    hub.call("DELETE", f"/proxies/{usual}", status=204, params={"move_to": other})
    assert _default(hub) == other


@pytest.mark.parametrize("replaced", [True, False])
def test_a_backup_that_goes_is_replaced_or_the_setting_says_that_there_is_none(
    hub: Hub, replaced: bool
) -> None:
    main, spare, other = (_proxy(hub, name) for name in ("main", "spare", "other"))
    for id in (main, other):
        hub.call("PATCH", f"/proxies/{id}", json={"on_down": "backup", "backup_id": spare})
    hub.call("DELETE", f"/proxies/{spare}", status=204, params={"move_to": other} if replaced else {})
    found = {id: hub.call("GET", f"/proxies/{id}") for id in (main, other)}
    said = {id: (one["on_down"], one["backup_id"]) for id, one in found.items()}
    assert said == {main: ("backup", other) if replaced else ("pause", None), other: ("pause", None)}
