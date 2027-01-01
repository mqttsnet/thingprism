"""The servers this computer works for, as they are kept on it.

Each has a folder of its own with everything it made here: directories of accounts, windows, log lines
that wait. So one server never hears of another's windows, and one can be left without touching the
rest. The token is in that folder too, readable by this user only, and nowhere else: not in the list of
processes, not in an answer of the app.
"""

import platform
import secrets
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from thingprism import __version__
from thingprism.core.db import utcnow
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.common.files import read_json, write_json
from thingprism.integrations.web.addresses import AddressRule

from . import joining, link
from .host import Host
from .instances.locks import Busy, held
from .instances.profiles import Profiles
from .protocol import Command, Kind
from .this_computer import describe_os

FOLDER = "s"
"""Short: some tools fail on long paths of sockets, and theirs are below this."""
FILE, STATE = "connection.json", "state.json"
WORKS = "connection"
"""The lock of whoever works for a server of this computer: the runner in the background, the app, or
``runner --join`` in a terminal."""

register_reasons(
    {
        "join_windows_open": (
            "它打开的 {count} 个窗口还开着，先关掉",
            "{count} windows it opened are still open. Close them first",
        ),
        "join_stranger": (
            "那个地址上回答的不是这台服务器，或者它已经断开了这台电脑",
            "Something else answers at that address, or the server has disconnected this computer",
        ),
        "join_ended": ("服务器已经断开这台电脑", "The server has disconnected this computer"),
        "server_certificate": (
            "这台电脑不信任它的证书，可能过期了，会一直重试",
            "This computer does not trust its certificate, which may have expired. It keeps trying",
        ),
        "server_silent": ("暂时连不上，会一直重试", "Cannot be reached at the moment. It keeps trying"),
        "server_wrong": ("服务器出错了，会一直重试", "The server has a problem. It keeps trying"),
    }
)


class Connection(BaseModel):
    id: str
    server: str
    device_id: uuid.UUID
    token: str = Field(repr=False)
    workspace: str
    workspace_id: uuid.UUID
    person: str
    person_id: uuid.UUID | None = None
    """``None``: written before this was kept."""
    joined_at: datetime

    def of(self, server: str, about: joining.About) -> bool:
        """Whether it is the connection of this person with this workspace. Somebody else who connects the
        same computer begins with an empty folder: what waits in there to be sent is not theirs."""
        if self.server != server or self.workspace_id != about.workspace_id:
            return False
        if self.person_id is None:
            return self.person == about.person
        return self.person_id == about.person_id


class ConnectionState(BaseModel):
    state: Literal["connecting", "connected", "unreachable", "refused", "ended"] = "connecting"
    reason: Reason | None = None
    since: datetime = Field(default_factory=utcnow)


class Left(BaseModel):
    folder: str
    accounts: int
    kept: bool
    """The sign-ins are still in ``folder``."""
    server_told: bool
    """The server knows. Otherwise it goes on listing this computer until somebody removes it there."""


class Connections:
    def __init__(self, root: Path, *, addresses: AddressRule | None = None) -> None:
        self.root = root
        self._addresses = addresses

    # -------------------------------------------------------------- what there is

    def all(self) -> list[Connection]:
        folder = self.root / FOLDER
        found = [self.get(path.name) for path in folder.iterdir()] if folder.is_dir() else []
        return sorted((c for c in found if c is not None), key=lambda c: c.joined_at)

    def get(self, id: str) -> Connection | None:
        if not id.isalnum():
            return None
        try:
            return Connection.model_validate(read_json(self.folder(id) / FILE))
        except ValidationError:
            return None

    def folder(self, id: str) -> Path:
        return self.root / FOLDER / id

    def state(self, id: str) -> ConnectionState:
        try:
            return ConnectionState.model_validate(read_json(self.folder(id) / STATE))
        except ValidationError:
            return ConnectionState()

    def tell(self, id: str, state: ConnectionState) -> None:
        before = self.state(id)
        if (before.state, before.reason) != (state.state, state.reason):
            write_json(self.folder(id) / STATE, state.model_dump(mode="json"))

    def is_worked_for(self, id: str) -> bool:
        """Somebody on this computer does what the server asks for, at this moment."""
        run = self.folder(id) / "run"
        if not run.is_dir():
            return False
        try:
            with held(run, WORKS):
                return False
        except Busy:
            return True

    def accounts(self, id: str) -> int:
        return len(Profiles(self.folder(id)).all("account"))

    # -------------------------------------------------------------- joining

    def look(self, text: str) -> tuple[joining.JoinLink, joining.About]:
        """Where the link leads. Raises ``JoinRefused``."""
        found = joining.read_link(text)
        if found.sync:
            raise joining.JoinRefused(reason("join_link_for_sync"))
        joining.check_way(found.server, self._addresses)
        about = link.look(found, __version__)
        before = self._before(found, about)
        if before is not None and not self._over(before.id):
            raise joining.JoinRefused(reason("join_already", name=about.workspace))
        return found, about

    def _before(self, found: joining.JoinLink, about: joining.About) -> Connection | None:
        return next((known for known in self.all() if known.of(found.server, about)), None)

    def _over(self, id: str) -> bool:
        """The server does not want this computer any more, as far as can be told (``link.STRANGER``)."""
        state = self.state(id)
        return state.state == "ended" or (state.reason is not None and state.reason.code == link.STRANGER)

    def join(self, text: str, name: str = "") -> Connection:
        """A server that had disconnected this computer gets its old folder: the sign-ins that stayed there
        are what somebody comes back for."""
        found, about = self.look(text)
        before = self._before(found, about)
        name = name or platform.node().removesuffix(".local") or "computer"
        joined = link.join(found, version=__version__, name=name, os=describe_os())
        made = Connection(
            id=before.id if before is not None else secrets.token_hex(3),
            server=found.server,
            device_id=joined.device_id,
            token=joined.token,
            workspace=about.workspace,
            workspace_id=about.workspace_id,
            person=about.person,
            person_id=about.person_id,
            joined_at=utcnow(),
        )
        Profiles(self.folder(made.id)).prepare()
        write_json(self.folder(made.id) / FILE, made.model_dump(mode="json"), mode=0o600)
        (self.folder(made.id) / STATE).unlink(missing_ok=True)
        return made

    # -------------------------------------------------------------- leaving

    def leave(self, connection: Connection, *, forget: bool) -> Left:
        """Work for this server no more. ``forget``: the sign-ins made for it are deleted as well.
        Nothing may be running for it, see ``workers.py``. Raises ``JoinRefused`` while windows are open."""
        folder = self.folder(connection.id)
        host = self.check_windows(connection)
        told = self._tell_server(connection)
        (folder / FILE).unlink(missing_ok=True)
        (folder / STATE).unlink(missing_ok=True)
        if forget:
            for account in list(host.profiles.all("account")):
                host.handle(
                    Command(id=uuid.uuid4(), kind=Kind.FORGET_ACCOUNT, payload={"account_id": account}),
                    lambda *_answer, **_more: None,
                )
        left = len(host.profiles.all("account"))
        if not left:
            shutil.rmtree(folder, ignore_errors=True)
        return Left(folder=str(folder), accounts=left, kept=left > 0, server_told=told)

    def check_windows(self, connection: Connection) -> Host:
        """Raises ``JoinRefused`` while windows are open that were opened for this server."""
        host = Host(Profiles(self.folder(connection.id)))
        if still := [run for run in host.runs() if run.state != "ended"]:
            raise joining.JoinRefused(reason("join_windows_open", count=len(still)))
        return host

    def _tell_server(self, connection: Connection) -> bool:
        try:
            http = open_link(connection)
            http.leave()
        except link.LinkError as exc:
            return exc.code == "invalid_runner_token"  # it has disconnected us already
        http.close()
        return True


def open_link(connection: Connection, *, patience: float = 45.0) -> link.HttpLink:
    """Without HTTPS nothing is said openly, see ``link.HttpLink``."""
    device_id = None if joining.encrypted(connection.server) else connection.device_id
    return link.HttpLink(connection.server, connection.token, device_id=device_id, patience=patience)
