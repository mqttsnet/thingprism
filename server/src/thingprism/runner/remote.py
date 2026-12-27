"""``thingprism runner``: this computer, on behalf of a server somewhere else."""

import json
import logging
import platform
import signal
import threading
from pathlib import Path

from thingprism import __version__
from thingprism.core.trace import LogEvent, set_receiver

from .agent import Agent, Watch
from .host import Host
from .instances.profiles import Profiles
from .link import HttpLink
from .outbox import Outbox

log = logging.getLogger("thingprism.runner")


def run(server: str, token: str, folder: Path | None = None) -> int:
    """Until the process is told to end. Windows stay open; they are found again at the next start."""
    profiles = Profiles(folder or Path.home() / ".thingprism")
    profiles.prepare()
    host = Host(profiles)
    outbox = Outbox(profiles.run / "log-outbox.jsonl")

    def keep(event: LogEvent) -> None:
        outbox.log(json.loads(event.model_dump_json()))

    set_receiver(keep)
    agent = Agent(
        HttpLink(server, token),
        host,
        name=platform.node().removesuffix(".local") or "runner",
        version=__version__,
        outbox=outbox,
    )
    watch = Watch(host)
    watch.listen(outbox.runs)
    stop = threading.Event()
    for name in ("SIGTERM", "SIGINT"):
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    watch.start()
    log.info("This computer works for %s", server)
    agent.run(stop)
    watch.stop()
    return 0
