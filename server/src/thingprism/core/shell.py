"""The desktop app's own way to the server it started.

The app makes up a secret at every start and hands it to the server in its environment. Whoever knows it is
the app; to everybody else, and on every other kind of installation, these routes do not exist.
"""

import hmac
import ipaddress
import threading
import time
import uuid
from typing import Annotated

from fastapi import Header, Request

from .errors import NotFound
from .security import new_token, tokens_match

CODE_SECONDS = 60.0


def not_here() -> NotFound:
    """404, as if there were nothing."""
    return NotFound("这个地址只给桌面程序用", code="shell_only")


def only_the_shell(request: Request, x_shell_token: Annotated[str, Header()] = "") -> None:
    """Dependency of every route that only the desktop app may call."""
    wanted = request.app.state.settings.shell_token
    if wanted is None or not hmac.compare_digest(wanted.get_secret_value().encode(), x_shell_token.encode()):
        raise not_here()


def on_this_computer(request: Request) -> None:
    """Dependency for what the app's own window opens, where no header can be sent."""
    try:
        here = ipaddress.ip_address(request.client.host if request.client else "").is_loopback
    except ValueError:
        here = False
    if request.app.state.settings.shell_token is None or not here:
        raise not_here()


class EntryCodes:
    """Codes with which the app's window gets in: each once and for a minute, kept in memory only."""

    def __init__(self, seconds: float = CODE_SECONDS) -> None:
        self._seconds = seconds
        self._codes: dict[str, tuple[uuid.UUID, float]] = {}
        self._lock = threading.Lock()

    def make(self, user_id: uuid.UUID) -> str:
        code, now = new_token(), time.monotonic()
        with self._lock:
            self._codes = {c: (u, until) for c, (u, until) in self._codes.items() if until > now}
            self._codes[code] = (user_id, now + self._seconds)
        return code

    def take(self, given: str) -> uuid.UUID | None:
        now = time.monotonic()
        with self._lock:
            found = next((code for code in self._codes if tokens_match(code, given)), None)
            if found is None:
                return None
            user_id, until = self._codes.pop(found)
        return user_id if until > now else None
