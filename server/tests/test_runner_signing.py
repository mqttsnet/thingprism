"""Sign-ins take turns where the official program needs a fixed port, and say so."""

import threading
import uuid
from pathlib import Path
from typing import Any

import pytest

from thingprism.runner.host import Host
from thingprism.runner.protocol import Command, Kind

from .computer import Computer, wait_until


class Asked:
    """One sign-in through the host, on a thread of its own as in the runner."""

    def __init__(self, host: Host, email: str, method: str = "browser") -> None:
        self.id = uuid.uuid4()
        self.host = host
        self.answers: list[dict[str, Any]] = []
        self.over = threading.Event()
        account = {"id": str(uuid.uuid4()), "provider": "codex", "email": email}
        payload = {"sign_in_id": str(self.id), "method": method, "account": account}
        command = Command(id=uuid.uuid4(), kind=Kind.SIGN_IN, payload=payload)
        threading.Thread(target=host.handle, args=(command, self._reply), daemon=True).start()

    def _reply(self, result: dict[str, Any], *, final: bool = True, **_more: Any) -> None:
        self.answers.append(result)
        if final:
            self.over.set()

    @property
    def now(self) -> dict[str, Any]:
        return self.answers[-1] if self.answers else {}

    def cancel(self) -> None:
        command = Command(id=uuid.uuid4(), kind=Kind.SIGN_IN_CANCEL, payload={"sign_in_id": str(self.id)})
        self.host.handle(command, lambda *_result, **_more: None)


@pytest.fixture
def host(tmp_path: Path):
    computer = Computer(tmp_path)
    yield Host(computer.profiles, machine=computer.machine, supervisor=computer.supervisor,
               open_url=computer.opened.append)  # fmt: skip
    computer.close()


def test_who_waits_is_told_and_may_give_up(host: Host) -> None:
    first = Asked(host, "a@example.com")
    wait_until(lambda: first.now.get("url"))
    second = Asked(host, "b@example.com")
    wait_until(lambda: second.now)
    assert second.now["state"] == "starting" and second.now["reason"]["code"] == "sign_in_queued"
    second.cancel()
    assert second.over.wait(5), "it ends at once, and not when the first one is over"
    assert second.now["state"] == "cancelled" and not first.over.is_set()
    # The next one gets its turn as soon as the first is over.
    third = Asked(host, "c@example.com")
    wait_until(lambda: third.now)
    first.cancel()
    assert first.over.wait(10)
    wait_until(lambda: third.now.get("url"))
    assert third.now["reason"] is None
    third.cancel()
    assert third.over.wait(10)


def test_a_code_for_another_device_waits_for_nobody(host: Host) -> None:
    """It needs no port. Somebody who left their sign-in open must not hold up everybody else's."""
    first = Asked(host, "a@example.com")
    wait_until(lambda: first.now.get("url"))
    second = Asked(host, "b@example.com", "device_code")
    wait_until(lambda: second.now.get("user_code"))
    for each in (first, second):
        each.cancel()
        assert each.over.wait(10)
