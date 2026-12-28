"""A computer whose owner is removed from the workspace: over the network, as it is really connected."""

# ruff: noqa: F811 - ``server`` is a fixture

import threading
import time
import uuid

import pytest
from sqlalchemy import select

from thingprism.modules.accounts.models import Account
from thingprism.modules.devices import pairing, service
from thingprism.modules.devices.models import Device, DeviceCommand
from thingprism.modules.workspace import service as workspace
from thingprism.runner.link import STRANGER, HttpLink, LinkError
from thingprism.runner.protocol import Ask, CommandResult, Hello, Kind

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
    late = how == "disconnected by its owner" and told[0].code == STRANGER
    assert (late or told[0].code == "invalid_runner_token") and told[0].lasting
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


@pytest.mark.parametrize("mine", ["ask", "answer"])
@pytest.mark.parametrize("how", ["owner removed", "disconnected", "lost", "on the computer"])
def test_who_leaves_and_who_works_do_not_wait_for_each_other(hub: Hub, mine: str, how: str) -> None:
    """The computer asks for work while it is being removed. Both change its commands, so both take the
    computer first; the other way round PostgreSQL ended one of the two."""
    if hub.app.state.engine.dialect.name != "postgresql":
        pytest.skip("SQLite writes one at a time")
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    ann = next(m for m in hub.call("GET", "/members") if m["email"] == "ann@example.com")["user_id"]
    laptop = hub.computer("laptop", owner_id=uuid.UUID(ann), embedded=False)
    with hub.session() as session:
        for _ in range(3):
            service.send(session, laptop.id, Kind.DETECT, {}, None)
        first = session.scalars(select(DeviceCommand.id).order_by(DeviceCommand.id)).first()
    assert first is not None
    failed: list[BaseException] = []
    halfway, go_on = threading.Event(), threading.Event()

    def work() -> None:
        try:
            with hub.session() as session:
                service.seen(session, laptop.id)
                halfway.set()
                go_on.wait(5)
                if mine == "ask":
                    service.next_commands(session, laptop.id, Ask(wait_seconds=0))
                else:
                    service.answer(session, laptop.id, CommandResult(id=first, result={"tools": []}))
        except BaseException as exc:
            failed.append(exc)

    worker = threading.Thread(target=work)
    worker.start()
    assert halfway.wait(5)

    def remove() -> None:
        try:
            if how == "owner removed":
                hub.call("DELETE", f"/members/{ann}")
            elif how == "on the computer":
                with hub.session() as session:
                    pairing.leave(session, laptop.id)
            else:
                with hub.session() as session:
                    ctx = workspace.member_context(session, hub.ws, uuid.UUID(ann))
                    assert ctx is not None
                    service.remove(session, ctx, laptop.id, sign_out=how == "lost")
        except BaseException as exc:
            failed.append(exc)

    remover = threading.Thread(target=remove)
    remover.start()
    time.sleep(1)  # it has come as far as it can while the computer is at work
    go_on.set()
    worker.join(15)
    remover.join(15)
    assert failed == [] and not worker.is_alive() and not remover.is_alive()
    with hub.session() as session:
        assert session.get(Device, laptop.id) is None


def test_a_lost_computer_signs_out_when_it_is_online_again(hub: Hub, server: str) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    joined = join(begin(hub, server))
    mine = HttpLink(server, joined.token, device_id=joined.device_id)
    mine.hello(Hello(**HELLO))
    ours, before = hub.account("ours"), hub.account("was there before")
    with hub.session() as session:
        for number, method in ((ours, "link"), (before, "existing")):
            row = session.get_one(Account, number)
            row.device_id, row.login_method = joined.device_id, method
    hub.call("DELETE", f"/devices/{joined.device_id}?sign_out=true", status=204)
    assert joined.device_id not in {uuid.UUID(d["id"]) for d in hub.call("GET", "/devices")}
    commands = mine.ask(Ask(wait_seconds=0)).commands
    assert [(c.kind, c.payload["account_id"]) for c in commands] == [(Kind.FORGET_ACCOUNT, str(ours))]
    mine.answer(CommandResult(id=commands[0].id, ok=True))
    with pytest.raises(LinkError):
        mine.ask(Ask(wait_seconds=0))
