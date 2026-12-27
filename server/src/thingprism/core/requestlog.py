"""What the log of requests may hold: that something was asked, not with which secret.

An invitation, a sign-in that comes back from another site, a link that connects a computer: all of them
carry their secret in the address, and the web server writes every address down. It is taken out here,
for whatever comes after it (the console, a container's log, the file of the desktop app).

Not by a list of the addresses that have a secret: such a list misses the next one. Only what plainly is
none stays: words, IDs, the names of our own files. The rest becomes ``…``.
"""

import logging
import re

HIDDEN = "…"
_PLAIN = re.compile(
    r"\.?[a-z][a-z_\-]{0,40}"  # gateway, sign-in, .well-known
    r"|v?\d{1,3}"  # v1, 404
    r"|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    r"|[\w.\-]{1,80}\.(?:js|css|html|json|map|png|svg|ico|webp|woff2?|txt|webmanifest)"
)
_NOISY = ("httpx2", "httpcore2")
"""They write down the complete address of every request we make, and some hold a key."""


def shown(address: str) -> str:
    """A path with its query, as it may be written down."""
    path, mark, _ = _cut(address)
    kept = "/".join(part if not part or _PLAIN.fullmatch(part) else HIDDEN for part in path.split("/"))
    return f"{kept}?{HIDDEN}" if mark else kept


def _cut(address: str) -> tuple[str, str, str]:
    at = min((i for i in map(address.find, "?#") if i >= 0), default=-1)
    return (address, "", "") if at < 0 else (address[:at], address[at], address[at + 1 :])


class _WithoutSecrets(logging.Filter):
    """uvicorn gives the address as one of the values of its message, for WebSockets as well."""

    def filter(self, record: logging.LogRecord) -> bool:
        asked = record.name == "uvicorn.access" or "WebSocket" in str(record.msg)
        if asked and isinstance(record.args, tuple):
            record.args = tuple(
                shown(value) if isinstance(value, str) and value.startswith("/") else value
                for value in record.args
            )
        return True


_filter = _WithoutSecrets()


def install() -> None:
    """Safe to call again. A filter of a logger stays when the web server sets up its own handlers."""
    for name in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(name).addFilter(_filter)
    for name in _NOISY:
        logging.getLogger(name).setLevel(logging.WARNING)
