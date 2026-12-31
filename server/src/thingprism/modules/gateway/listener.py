"""The door for the same network.

The desktop app's server listens on this computer only, and that stays so: opening it to the network
would show the whole product to it. When the user lets the network in, a second, small server opens
that answers nothing but ``/v1``, ``/v1beta`` and ``/mcp``, all of which ask for a key.
"""

import logging
import socket
import threading
import time
from collections.abc import Sequence

import uvicorn
from fastapi import APIRouter, FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.errors import install_error_handlers
from thingprism.core.security import ClientMiddleware

from .models import GatewaySettings

log = logging.getLogger("thingprism.gateway")

START_SECONDS = 5.0


class GatewayListener:
    def __init__(
        self,
        app: FastAPI,
        port: int,
        routers: Sequence[APIRouter],
        *,
        host: str = "0.0.0.0",  # noqa: S104 - see above
    ) -> None:
        """``routers`` is everything the network gets to see. Each of them asks for a key."""
        self.port = port
        self.routers = tuple(routers)
        self.host = host
        self.failed = False
        """The port could not be opened."""
        self._app = app
        self._lock = threading.Lock()
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self) -> None:
        """At the start of the server: open the door if a workspace has asked for it."""
        with self._app.state.session_factory() as session:
            self.adjust(session)

    def adjust(self, session: Session) -> None:
        """Open or close according to the settings of all workspaces."""
        wanted = (
            session.scalar(
                select(GatewaySettings.workspace_id).where(
                    GatewaySettings.enabled.is_(True), GatewaySettings.scope == "lan"
                )
            )
            is not None
        )
        if wanted:
            self._open()
        else:
            self.stop()

    def _open(self) -> None:
        with self._lock:
            if self._server is not None:
                return
            try:
                sock = socket.create_server((self.host, self.port))
            except OSError:
                self.failed = True
                log.warning("The gateway's port %s is in use; the local network cannot connect.", self.port)
                return
            self.failed = False
            config = uvicorn.Config(
                self._small_app(), log_level="warning", access_log=False, lifespan="off", server_header=False
            )
            server = uvicorn.Server(config)
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, name="gateway-listener", daemon=True
            )
            thread.start()
            deadline = time.monotonic() + START_SECONDS
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            self._server, self._thread = server, thread

    def _small_app(self) -> FastAPI:
        small = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        small.state = self._app.state
        install_error_handlers(small)
        small.add_middleware(ClientMiddleware)
        for router in self.routers:
            small.include_router(router)
        return small

    def stop(self) -> None:
        with self._lock:
            server, thread = self._server, self._thread
            self._server = self._thread = None
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(3)


def lan_address() -> str | None:
    """This computer's address in its network. Nothing is sent: connecting a datagram socket only asks
    the system which address it would use."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))
            address = sock.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith("127.") else address
