"""The server's commands about pages of accounts, done on this computer."""

import uuid
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from thingprism.core.trace import trace

from ..protocol import Command, Kind
from .checking import check
from .spec import Check, PageSpec
from .windows import Environments

Reply = Callable[..., None]


class PageAct(BaseModel):
    """``hold``: the proxy went down or comes out in another country. Everything open is cut and answered
    with ``text`` until ``resume``."""

    identity_id: uuid.UUID
    action: Literal["focus", "close", "hold", "resume"]
    text: str = ""


class PageCommands:
    def __init__(self, environments: Environments) -> None:
        self.environments = environments

    def all(self) -> dict[Kind, Callable[[Command, Reply], None]]:
        return {
            Kind.PAGE_OPEN: self._open,
            Kind.PAGE_ACT: self._act,
            Kind.PAGE_CHECK: self._check,
            Kind.PAGE_FORGET: self._forget,
        }

    def _open(self, command: Command, reply: Reply) -> None:
        """Answers twice: when the page is there, and when its browser has ended."""
        spec = PageSpec.model_validate(command.payload)
        where = {"trace_id": command.trace_id, "workspace_id": command.workspace_id}
        with trace("page.device", "在这台电脑上打开网页", area="web", **where):
            window = self.environments.open(spec)
        reply({"ok": True, "state": "open"}, final=False)
        window.wait()
        why = window.why.model_dump() if window.why else None
        reply({"ok": True, "state": "closed", "reason": why})

    def _act(self, command: Command, reply: Reply) -> None:
        do = PageAct.model_validate(command.payload)
        if do.action == "focus":
            self.environments.focus(do.identity_id)
        elif do.action == "close":
            self.environments.close(do.identity_id)
        elif do.action == "hold":
            self.environments.hold(do.identity_id, do.text)
        else:
            self.environments.resume(do.identity_id)
        reply({"ok": True})

    def _check(self, command: Command, reply: Reply) -> None:
        spec = Check.model_validate(command.payload)
        machine = self.environments.machine()
        self.environments.profiles.prepare()
        reply(
            {"ok": True, "seen": check(spec, machine, self.environments.profiles.run).model_dump(mode="json")}
        )

    def _forget(self, command: Command, reply: Reply) -> None:
        identity_id = uuid.UUID(str(command.payload["identity_id"]))
        self.environments.forget(identity_id)
        reply({"ok": True})
