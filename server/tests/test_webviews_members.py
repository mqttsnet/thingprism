"""Pages when the people of a workspace change, and what the others get to know of them."""

import socket
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.modules.environments.models import AccountEnvironment, EnvironmentPlace
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.sharing import service as sharing
from thingprism.modules.sharing.schemas import ShareRef

from .chat_site import FAKE
from .conftest import add_member, login_as, login_owner, runs_the_server
from .hub import Hub
from .test_live import _stream, short
from .test_webviews import fake_vendor, in_app, open_in_app, open_page, shell

__all__ = ["fake_vendor", "in_app", "short"]
ANN = "ann@example.com"


def me(hub: Hub) -> uuid.UUID:
    return uuid.UUID(hub.client.get("/api/auth/me").json()["id"])


@pytest.fixture
def ann(hub: Hub) -> uuid.UUID:
    """A member who is signed in here."""
    add_member(hub.app, hub.workspace_id, ANN, "member")
    runs_the_server(hub.app, ANN)
    login_as(hub.client, ANN)
    return me(hub)


@pytest.fixture
def account(hub: Hub, ann: uuid.UUID) -> str:
    """Her own, behind a proxy that was shared with her, on a computer of the workspace."""
    with hub.session() as session:
        way = Proxy(workspace_id=hub.ws, name="p", kind="http", host="203.0.113.5", port=8080, state="ok")
        session.add(way)
        session.flush()
        sharing.give(session, hub.ws, ann, ShareRef(kind="proxy", target_id=way.id), by=None)
        way_id = way.id
    return str(hub.account("Mine", provider=FAKE.id, owner_id=ann, proxy_id=way_id))


def listens(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
    except OSError:
        return False
    return True


def change(hub: Hub, person: uuid.UUID, how: str) -> None:
    login_owner(hub.client)
    if how == "removed":
        hub.call("DELETE", f"/members/{person}")
    elif how == "disabled":
        done = hub.client.patch(f"/api/admin/users/{person}", json={"status": "disabled"})
        assert done.status_code == 200, done.text
    else:
        hub.call("PATCH", f"/members/{person}", json={"role": how})


@pytest.mark.parametrize("how", ["viewer", "removed", "disabled"])
def test_a_page_in_the_app_ends_with_the_right_to_open_one(
    hub: Hub, ann: uuid.UUID, account: str, in_app: None, how: str
) -> None:
    hub.computer().set(os="macOS 27.3")
    hub.call("PATCH", f"/accounts/{account}/environment", json={"engine": "embedded"})
    view = open_in_app(hub, account)
    port = shell(hub, "GET", f"/{view['id']}").json()["relay"]["port"]
    assert listens(port)
    change(hub, ann, how)
    assert shell(hub, "GET", f"/{view['id']}").status_code == 404 and not listens(port)


@pytest.mark.parametrize("how", ["viewer", "removed", "disabled"])
def test_a_page_on_a_computer_of_the_workspace_is_closed(
    hub: Hub, ann: uuid.UUID, account: str, how: str
) -> None:
    computer = hub.computer()
    open_page(hub, account)
    change(hub, ann, how)
    assert "close" in [c.payload.get("action") for c in computer.commands() if c.kind == "page_act"]


def test_who_still_may_keeps_their_page(hub: Hub, ann: uuid.UUID, account: str) -> None:
    computer = hub.computer()
    open_page(hub, account)
    change(hub, ann, "admin")
    assert "page_act" not in [c.kind for c in computer.commands()]


def test_nothing_is_told_of_somebody_elses_computer(hub: Hub, ann: uuid.UUID, account: str) -> None:
    shared = hub.computer()
    login_owner(hub.client)
    private = hub.computer("Private", owner_id=me(hub), embedded=False)
    login_as(hub.client, ANN)
    path = f"/accounts/{account}/environment"
    assert hub.refused("GET", f"{path}?device_id={private.id}")["code"] == "device_private"
    hub.call("GET", f"{path}?device_id={shared.id}")


def test_the_others_hear_nothing_of_the_environment_of_a_private_account(
    hub: Hub, ann: uuid.UUID, account: str, short: None
) -> None:
    computer = hub.computer()

    def heard_while_it_changes(person: str, value: str) -> list[dict[str, Any]]:
        login_as(hub.client, person)
        _, begin = _stream(hub.client, hub.workspace_id)
        with hub.session() as session:
            identity = uuid.UUID(account)
            row = session.get(AccountEnvironment, identity)
            if row is None:
                raise AssertionError("made by the first change")
            row.geolocation = value
            place = session.scalars(select(EnvironmentPlace)).first()
            if place is None:
                place = EnvironmentPlace(workspace_id=hub.ws, device_id=computer.id, identity_id=identity)
                session.add(place)
            place.exit_ip = "203.0.113.7" if value == "ask" else "203.0.113.8"
        heard, _ = _stream(hub.client, hub.workspace_id, begin)
        return [e for e in heard if e.get("id") == account or e.get("what") == "environments"]

    hub.call("PATCH", f"/accounts/{account}/environment", json={"webrtc_proxy_only": False})
    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    assert heard_while_it_changes("admin@example.com", "ask") == []
    assert {e["id"] for e in heard_while_it_changes(ANN, "deny")} == {account}
