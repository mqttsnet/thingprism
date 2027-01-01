"""``thingprism runner``: this computer, on behalf of a server somewhere else."""

import json
import logging
import platform
import signal
import threading
from collections.abc import Callable
from pathlib import Path

from thingprism import __version__
from thingprism.core.reasons import reason
from thingprism.core.trace import LogEvent, set_receiver

from .agent import Agent, Watch
from .connections import WORKS, Connection, Connections, ConnectionState, open_link
from .host import Host
from .instances.locks import Busy, held
from .instances.profiles import Profiles
from .link import CERTIFICATE, STRANGER, VERSIONS, HttpLink, LinkError, ServerLink
from .outbox import Outbox

log = logging.getLogger("thingprism.runner")


def run(server: str, token: str, folder: Path | None = None) -> int:
    """With a token that was made by hand."""
    return _serve(HttpLink(server, token), folder or Path.home() / ".thingprism", server, threading.Event())


def run_connection(connections: Connections, connection: Connection, stop: threading.Event) -> int:
    """For a server this computer was connected to with a link (``joining.py``)."""
    folder = connections.folder(connection.id)

    def told(problem: LinkError | None) -> None:
        now = _state_after(problem)
        connections.tell(connection.id, now)
        if now.state == "ended":
            stop.set()

    try:
        with held(folder / "run", WORKS, wait=1.0):  # somebody may only be looking (``is_worked_for``)
            return _serve(open_link(connection), folder, connection.server, stop, told)
    except Busy:
        log.warning("This computer works for %s already", connection.server)
        return 1


def _state_after(problem: LinkError | None) -> ConnectionState:
    if problem is None:
        return ConnectionState(state="connected")
    if problem.code == "invalid_runner_token":
        return ConnectionState(state="ended", reason=reason("join_ended"))
    if problem.code == STRANGER:
        return ConnectionState(state="refused", reason=reason(STRANGER))
    if problem.code == CERTIFICATE:
        return ConnectionState(state="refused", reason=reason("server_certificate"))
    if problem.code in VERSIONS and problem.why is not None:
        return ConnectionState(state="refused", reason=problem.why)
    if problem.answered:
        return ConnectionState(state="unreachable", reason=reason("server_wrong"))
    return ConnectionState(state="unreachable", reason=reason("server_silent"))


def _serve(
    link: ServerLink,
    folder: Path,
    server: str,
    stop: threading.Event,
    told: Callable[[LinkError | None], None] = lambda _problem: None,
) -> int:
    """Until the process is told to end. Windows stay open; they are found again at the next start."""
    profiles = Profiles(folder)
    profiles.prepare()
    host = Host(profiles, server=server)
    outbox = Outbox(profiles.run / "log-outbox.jsonl")

    def keep(event: LogEvent) -> None:
        outbox.log(json.loads(event.model_dump_json()))

    set_receiver(keep)
    agent = Agent(
        link,
        host,
        name=platform.node().removesuffix(".local") or "runner",
        version=__version__,
        outbox=outbox,
        told=told,
    )
    watch = Watch(host)
    watch.listen(outbox.runs)
    for name in ("SIGTERM", "SIGINT"):
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    watch.start()
    log.info("This computer works for %s", server)
    # It may be waiting for work when we have to go. Nothing is lost: what is on the way is asked again.
    threading.Thread(target=agent.run, args=(stop,), name="agent", daemon=True).start()
    stop.wait()
    watch.stop()
    return 0
