"""The server's own computer: a runner inside the server process, talking to it directly.

There is one host for the computer, and one agent for every workspace, since a computer belongs to
a workspace like everything else. Workspaces come and go while the server runs, so their agents
are started as they appear.
"""

import logging
import platform
import re
import threading
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism import __version__
from thingprism.core.config import Settings
from thingprism.core.db import utcnow
from thingprism.modules.workspace import service as workspace
from thingprism.runner.agent import Agent, Watch
from thingprism.runner.host import Host
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.protocol import Ask, CommandResult, Happened, Hello, Welcome, Work
from thingprism.runner.screens.known import ScreenId

from . import service
from .lines import lines
from .models import Device

log = logging.getLogger("thingprism.devices")
LOOK_FOR_WORKSPACES_SECONDS = 2.0


class DirectLink:
    """``ServerLink`` without HTTP in between."""

    def __init__(self, factory: sessionmaker[Session], device_id: uuid.UUID) -> None:
        self._factory = factory
        self._device_id = device_id

    def hello(self, data: Hello) -> Welcome:
        with self._factory.begin() as session:
            row = service.greet(session, self._device_id, data)
            return Welcome(device_id=row.id, workspace_id=row.workspace_id, name=row.name)

    def ask(self, data: Ask) -> Work:
        rung = service.bell.count(self._device_id)
        with self._factory.begin() as session:
            service.seen(session, self._device_id)
            work = service.next_commands(session, self._device_id, data)
        if not work.commands:
            service.bell.wait(self._device_id, rung, data.wait_seconds)
        return work

    def answer(self, data: CommandResult) -> None:
        with self._factory.begin() as session:
            service.answer(session, self._device_id, data)

    def happened(self, data: Happened) -> None:
        with self._factory.begin() as session:
            service.happened(session, self._device_id, data)

    def join(self, number: uuid.UUID, screen: ScreenId, *, watch: bool) -> None:
        """Never asked for: what runs here is looked at directly (``lines.here``)."""


def runner_folder(settings: Settings) -> Path:
    return settings.runner_dir or Path.home() / ".thingprism"


CONTAINER = re.compile(r"[0-9a-f]{12}")
"""What a container is called when nobody has named it: the number tells people nothing, and the next one
has another. ``Device.label`` says what stands there instead."""


def _own_name() -> str:
    node = platform.node().removesuffix(".local")
    return "" if CONTAINER.fullmatch(node) else node[:80]


def ensure(session: Session) -> list[uuid.UUID]:
    """A device for this computer in every workspace. New ones are scanned for tools right away."""
    have = {
        row.workspace_id: row.id
        for row in session.execute(select(Device.id, Device.workspace_id).where(Device.kind == "embedded"))
    }
    for row in session.scalars(select(Device).where(Device.kind == "embedded")):
        if CONTAINER.fullmatch(row.name):  # from before this was looked at
            row.name = _own_name()
    for workspace_id in workspace.workspace_ids(session):
        if workspace_id in have:
            continue
        row = Device(
            workspace_id=workspace_id,
            name=_own_name(),
            kind="embedded",
            access="workspace",
            allow_manage=True,
            last_seen_at=utcnow(),
        )
        session.add(row)
        session.flush()
        service.send(session, row.id, "detect", {}, None)
        have[workspace_id] = row.id
    return list(have.values())


class EmbeddedRunners:
    def __init__(
        self, factory: sessionmaker[Session], *, settings: Settings, host: Host | None = None
    ) -> None:
        self._factory = factory
        self.host = host or Host(
            Profiles(runner_folder(settings)), server=f"http://127.0.0.1:{settings.port}"
        )
        self._watch = Watch(self.host)
        lines.serve(self.host.screen)
        self._stop = threading.Event()
        self._agents: dict[uuid.UUID, threading.Thread] = {}
        self._thread = threading.Thread(target=self._run, name="this-computer", daemon=True)

    def start(self) -> None:
        self._watch.start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._watch.stop()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._factory.begin() as session:
                    device_ids = ensure(session)
                for device_id in device_ids:
                    if device_id not in self._agents or not self._agents[device_id].is_alive():
                        self._start_agent(device_id)
            except Exception:
                log.exception("the runner of this computer could not be started")
            self._stop.wait(LOOK_FOR_WORKSPACES_SECONDS)

    def _start_agent(self, device_id: uuid.UUID) -> None:
        agent = Agent(
            DirectLink(self._factory, device_id), self.host, name="this-computer", version=__version__
        )
        self._watch.listen(agent.outbox.runs)
        thread = threading.Thread(
            target=agent.run, args=(self._stop,), name=f"agent-{str(device_id)[-6:]}", daemon=True
        )
        thread.start()
        self._agents[device_id] = thread
