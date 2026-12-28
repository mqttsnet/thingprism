"""A proxy's password goes to the address it was given for, and to no other."""

from typing import Any

from .conftest import add_member, login_as
from .hub import Hub

PATH = "/proxies/{id}"


def _made(hub: Hub) -> str:
    body = {"address": "http://someone:canary-secret@proxy.example:8080", "name": "Team"}
    return hub.call("POST", "/proxies", status=201, json=body)["id"]


def test_who_changes_the_address_gives_the_password_again(hub: Hub) -> None:
    """An admin does not see it, and only the owner of the workspace takes it along in an export."""
    path = PATH.format(id=_made(hub))
    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    login_as(hub.client, "admin@example.com")
    for changed in (
        {"host": "elsewhere.example"},
        {"port": 9},
        {"address": "http://someone@elsewhere.example:8080"},
    ):
        assert hub.refused("PATCH", path, json=changed)["code"] == "proxy_address_needs_password", changed
    assert hub.call("GET", path)["host"] == "proxy.example"

    def change(**values: Any) -> str:
        return hub.call("PATCH", path, json=values)["host"]

    # The same place, or a password that comes along: nothing leaves that the person does not know.
    assert change(name="Office", kind="socks5", host="PROXY.example") == "proxy.example"
    assert change(address="http://someone:canary-secret@elsewhere.example:8080") == "elsewhere.example"
    assert change(host="third.example", password="another") == "third.example"
    assert change(host="fourth.example", password="") == "fourth.example"  # and none at all
    assert change(host="fifth.example") == "fifth.example"
