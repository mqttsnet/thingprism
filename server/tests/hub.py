"""What the tests of accounts, pools and logs share: a workspace with a computer that answers as it is
told, services that take or refuse API keys, and short ways to say what a test needs."""

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device
from thingprism.modules.environments import service as environments
from thingprism.runner.protocol import Ask, Command, CommandResult

TOOL = "codex"
"""A provider of kind ``tool`` with every ability; which one does not matter to these tests."""
OTHER_TOOL = "claude"
KEY_PROVIDER = "openai"
GOOD_KEY = "sk-good-0123456789abcdef"
BAD_KEY = "sk-bad-0123456789abcdef"


@dataclass
class Computer:
    """A computer of the workspace. It does nothing by itself: a test takes the commands and answers."""

    hub: "Hub"
    id: uuid.UUID
    taken: list[uuid.UUID] = field(default_factory=list)

    def commands(self) -> list[Command]:
        """What it is asked to do since the last look."""
        with self.hub.session() as session:
            work = devices.next_commands(session, self.id, Ask(working=self.taken))
        self.taken += [c.id for c in work.commands]
        return work.commands

    def command(self, kind: str) -> Command:
        found = [c for c in self.commands() if c.kind == kind]
        assert len(found) == 1, f"expected one {kind}, got {[c.kind for c in found]}"
        return found[0]

    def answer(self, command: Command, *, final: bool = True, ok: bool = True, **result: Any) -> None:
        with self.hub.session() as session:
            devices.answer(session, self.id, CommandResult(id=command.id, ok=ok, final=final, result=result))

    def set(self, **values: Any) -> None:
        with self.hub.session() as session:
            row = session.get_one(Device, self.id)
            for name, value in values.items():
                setattr(row, name, value)


@dataclass
class Hub:
    app: FastAPI
    client: TestClient
    workspace_id: str
    asked: list[httpx2.Request] = field(default_factory=list)
    """Requests to the services behind API keys."""

    @property
    def ws(self) -> uuid.UUID:
        return uuid.UUID(self.workspace_id)

    def session(self) -> Any:
        return self.app.state.session_factory.begin()

    # ------------------------------------------------------------ requests

    def call(
        self, method: str, path: str, *, status: int = 200, client: TestClient | None = None, **more: Any
    ) -> Any:
        response = (client or self.client).request(
            method, f"/api/workspaces/{self.workspace_id}{path}", **more
        )
        assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
        is_json = response.headers.get("content-type", "").startswith("application/json")
        return response.json() if is_json and response.content else response

    def refused(
        self, method: str, path: str, *, client: TestClient | None = None, **more: Any
    ) -> dict[str, Any]:
        """The error body of a request that must not succeed."""
        response = (client or self.client).request(
            method, f"/api/workspaces/{self.workspace_id}{path}", **more
        )
        assert response.status_code >= 400, response.text
        return {"status": response.status_code, **response.json()["error"]}

    # ------------------------------------------------------------ people and computers

    def computer(
        self, name: str = "这台电脑", *, owner_id: uuid.UUID | None = None, embedded: bool = True
    ) -> Computer:
        with self.session() as session:
            row = Device(
                workspace_id=self.ws,
                name=name,
                kind="embedded" if embedded else "runner",
                access="owner" if owner_id else "workspace",
                owner_id=owner_id,
                allow_view=True,
                allow_run=True,
                allow_manage=True,
                last_seen_at=utcnow(),
                tools=[],
                sign_ins=[],
            )
            session.add(row)
            session.flush()
            return Computer(self, row.id)

    # ------------------------------------------------------------ accounts, the short way

    def account(
        self, name: str = "工作", *, provider: str = TOOL, computer: Computer | None = None, **values: Any
    ) -> uuid.UUID:
        """An account that is signed in, without going through a sign-in. ``timezone`` and ``locale`` go to
        its environment."""
        found = accounts.provider(provider)
        region = {name: values.pop(name) for name in ("timezone", "locale") if name in values}
        with self.session() as session:
            row = Account(
                workspace_id=self.ws,
                provider=provider,
                kind=found.descriptor.kind.value,
                login_method=found.descriptor.login_methods[0].value,
                name=name,
                status="ok",
                device_id=computer.id if computer else None,
                tags=[],
                options={},
                **values,
            )
            session.add(row)
            session.flush()
            if environments.change(session, self.ws, row.identity_id, region):
                row.environment_note = row.environment_changed_at = None
            return row.id

    def quota(
        self,
        account_id: uuid.UUID,
        five: int | None = None,
        week: int | None = None,
        *,
        at: datetime | None = None,
        five_resets: timedelta | None = timedelta(hours=3),
        week_resets: timedelta | None = timedelta(days=4),
        error: Reason | None = None,
    ) -> None:
        """A reading comes in, as a computer reports it."""
        at = at or utcnow()

        def window(kind: Any, left: int, resets: timedelta | None) -> QuotaWindow:
            return QuotaWindow(kind=kind, remaining=left, resets_at=at + resets if resets else None)

        windows = [window("five_hour", five, five_resets)] if five is not None else []
        windows += [window("week", week, week_resets)] if week is not None else []
        reading = QuotaReading(windows=windows, source="test", observed_at=at, error=error)
        with self.session() as session:
            # Twice: a number that jumped up is believed only when it is confirmed.
            accounts.record_quota(session, account_id, reading, at)
            accounts.record_quota(session, account_id, reading, at)

    def row(self, account_id: uuid.UUID | str) -> Account:
        with self.app.state.session_factory() as session:
            return session.get_one(Account, uuid.UUID(str(account_id)))

    def with_session(self, work: Callable[[Session], Any]) -> Any:
        with self.session() as session:
            return work(session)

    # ------------------------------------------------------------ services behind API keys

    def serve_keys(self) -> None:
        """Every API service takes any key but ``BAD_KEY``."""

        def handle(request: httpx2.Request) -> httpx2.Response:
            self.asked.append(request)
            if BAD_KEY in json.dumps(dict(request.headers)):
                return httpx2.Response(401, json={"error": {"message": "Incorrect API key provided"}})
            return httpx2.Response(200, json={"object": "list", "data": [{"id": "model-1"}]})

        self.app.state.outbound = type(self.app.state.outbound)(transport=httpx2.MockTransport(handle))
