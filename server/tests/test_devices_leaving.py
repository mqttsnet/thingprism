"""A computer whose owner is removed from the workspace: over the network, as it is really connected."""

# ruff: noqa: F811 - ``server`` is a fixture

import threading
import time
import uuid

import pytest
from sqlalchemy import select

from thingprism.modules.devices import service
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.runner.link import STRANGER, HttpLink, LinkError
from thingprism.runner.protocol import Ask, Hello, Kind

from .conftest import add_member, login_as, login_owner
from .hub import Hub
from .test_connecting import HELLO, begin, join
from .test_runner_remote import server  # noqa: F401


@pytest.mark.parametrize("how", ["removed", "a viewer now", "disconnected by its owner"])
def test_it_is_out_at_once_and_gets_nothing_that_was_waiting(hub: Hub, server: str, how: str) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    ann = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    joined = join(begin(hub, server))
    mine = HttpLink(server, joined.token, device_id=joined.device_id)
    mine.hello(Hello(**HELLO))
    told: list[LinkError] = []

    def wait_for_work() -> None:
        try:
            while True:
                mine.ask(Ask(wait_seconds=20))
        except LinkError as exc:
            told.append(exc)

    waiting = threading.Thread(target=wait_for_work, daemon=True)
    waiting.start()
    time.sleep(1)
    begun = time.monotonic()
    if how == "removed":
        login_owner(hub.client)
        hub.call("DELETE", f"/members/{ann}")
    elif how == "a viewer now":
        login_owner(hub.client)
        hub.call("PATCH", f"/members/{ann}", json={"role": "viewer"})
    else:
        hub.call("DELETE", f"/devices/{joined.device_id}", status=204)
    waiting.join(10)
    assert not waiting.is_alive() and time.monotonic() - begun < 10, "its open request ends with the reason"
    # A computer whose owner disconnected it is forgotten at that moment. A request that comes a little later
    # cannot be answered under its key any more; for the computer both mean the same.
    known = {"invalid_runner_token", STRANGER} if how == "disconnected by its owner" else {"invalid_runner_token"}
    assert told[0].code in known and told[0].lasting
    # Whoever comes back with what it had is nobody the server knows.
    again = HttpLink(server, joined.token, device_id=joined.device_id)
    with pytest.raises(LinkError) as caught:
        again.ask(Ask(wait_seconds=0))
    assert caught.value.code == STRANGER
    with hub.session() as session:
        assert session.scalars(select(Device).where(Device.id == joined.device_id)).all() == []


def test_a_command_with_a_secret_is_not_handed_out_any_more(hub: Hub, server: str) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    ann = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    joined = join(begin(hub, server))
    mine = HttpLink(server, joined.token, device_id=joined.device_id)
    mine.hello(Hello(**HELLO))
    mine.ask(Ask(wait_seconds=0))
    seat = {"provider": "codex", "account_id": str(uuid.uuid4())}
    with hub.session() as session:
        service.send(session, joined.device_id, Kind.DETECT, {"api_key": "canary"}, None)
        due = service.send(session, joined.device_id, Kind.FORGET_ACCOUNT, seat, None)
    login_owner(hub.client)
    left = hub.call("DELETE", f"/members/{ann}")["left_to_do"]
    assert [todo["what"]["code"] for todo in left] == ["device_leaving"]
    with hub.session() as session:
        gone = session.scalars(select(DeviceCommand).where(DeviceCommand.kind == Kind.DETECT)).all()
        assert all(command.state == "failed" and not command.payload_sealed for command in gone)
    commands = mine.ask(Ask(wait_seconds=0)).commands
    assert [command.id for command in commands] == [due], "only what still has to come off"


def test_who_may_do_more_keeps_the_computer(hub: Hub, server: str) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    ann = hub.client.get("/api/auth/me").json()["id"]
    joined = join(begin(hub, server))
    mine = HttpLink(server, joined.token, device_id=joined.device_id)
    login_owner(hub.client)
    hub.call("PATCH", f"/members/{ann}", json={"role": "admin"})
    assert mine.hello(Hello(**HELLO)).device_id == joined.device_id
