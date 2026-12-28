"""Reading proxies that a user pasted, one per line, in any of the usual shapes::

    host:port
    host:port:user:password
    user:password@host:port
    user:password:host:port
    http://user:password@host:port      http, https, socks5 (also socks, socks5h)
    host port user password             spaces, tabs, commas, semicolons or bars

IPv6 hosts go in brackets. A password may contain ``:`` or ``@``. ``#`` after an address gives the
proxy a name (as in links copied from proxy programs); a line that starts with ``#`` is a comment.
"""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote

from .endpoint import ProxyEndpoint, ProxyKind

SCHEMES: dict[str, ProxyKind] = {
    "http": "http",
    "https": "https",
    "socks": "socks5",
    "socks5": "socks5",
    "socks5h": "socks5",
}
SOCKS_PORTS = {1080, 1081, 1086, 7891, 10808}
"""Ports that proxy sellers and programs use for SOCKS5, for lines that do not say the type."""

_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*)://(.*)$")
_HOST = re.compile(r"^[A-Za-z0-9._\-]+$|^[0-9A-Fa-f:.]+$")
_SEPARATORS = re.compile(r"\s*[,;|]\s*|\s+")
MAX_NAME = 80


PasteProblem = Literal["proxy_line_unreadable", "proxy_line_kind"]
"""Registered reasons: no address and port were found, or a type that nobody here speaks."""


@dataclass(frozen=True, slots=True)
class PastedProxy:
    line: int
    """Number of the line, from 1."""
    text: str
    """The line with the password blanked, for messages."""
    endpoint: ProxyEndpoint | None = None
    name: str | None = None
    kind_known: bool = False
    """Whether the line said the type; otherwise it was guessed from the port."""
    error: PasteProblem | None = None


class PasteError(ValueError):
    """The line is not a proxy. ``code`` says why."""

    def __init__(self, code: PasteProblem) -> None:
        super().__init__(code)
        self.code: PasteProblem = code


def parse_lines(text: str) -> list[PastedProxy]:
    """Every line that is not empty or a comment, in order, with what was found or why not."""
    found: list[PastedProxy] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("#", "//")):
            continue
        try:
            endpoint, name, known = parse_line(line)
        except PasteError as exc:
            found.append(PastedProxy(number, _masked(line), error=exc.code))
        else:
            shown = endpoint.address + (f" · {endpoint.username}" if endpoint.username else "")
            found.append(PastedProxy(number, shown, endpoint, name, known))
    return found


def parse_line(line: str) -> tuple[ProxyEndpoint, str | None, bool]:
    """The proxy, its name if the line gives one, and whether the line said its type."""
    rest, name = _split_name(line.strip())
    kind: ProxyKind | None = None
    encoded = False
    if match := _SCHEME.match(rest):
        kind = SCHEMES.get(match[1].lower())
        if kind is None:
            raise PasteError("proxy_line_kind")
        rest = match[2].rstrip("/")
        encoded = True
    host, port, username, password = _fields(rest)
    if not host or not _HOST.match(host):
        raise PasteError("proxy_line_unreadable")
    if not _is_port(port):
        raise PasteError("proxy_line_unreadable")
    if encoded:  # in an address, special characters of the credentials are written as %XX
        username, password = unquote(username), unquote(password)
    guessed: ProxyKind = "socks5" if int(port) in SOCKS_PORTS else "http"
    endpoint = ProxyEndpoint(kind or guessed, host.lower(), int(port), username or None, password or None)
    return endpoint, name, kind is not None


def _split_name(line: str) -> tuple[str, str | None]:
    """A trailing ``#name``. A ``#`` that is followed by an ``@`` belongs to a password instead."""
    head, mark, tail = line.rpartition("#")
    if not mark or "@" in tail or not head.strip():
        return line, None
    return head.strip(), unquote(tail).strip()[:MAX_NAME] or None


def _fields(rest: str) -> tuple[str, str, str, str]:
    """Host, port, user name and password of a line without its scheme."""
    left, at, right = rest.rpartition("@")
    if at:
        host, port = _address(right)
        credentials = left
        if not _is_port(port) and _is_port(_address(left)[1]):  # host:port@user:password
            (host, port), credentials = _address(left), right
        username, _, password = credentials.partition(":")
        return host, port, username, password
    columns = _SEPARATORS.split(rest)
    if len(columns) > 1:
        return _columns(columns)
    if rest.startswith("["):
        host, _, tail = rest[1:].partition("]")
        port, _, tail = tail.removeprefix(":").partition(":")
        username, _, password = tail.partition(":")
        return host, port, username, password
    parts = rest.split(":")
    if len(parts) == 4 and not _is_port(parts[1]) and _is_port(parts[3]):  # user:password:host:port
        return parts[2], parts[3], parts[0], parts[1]
    host, port, username = [*parts, "", "", ""][:3]
    return host, port, username, ":".join(parts[3:])


def _columns(columns: list[str]) -> tuple[str, str, str, str]:
    """``host port user password``; the first two may be one ``host:port``, the last two likewise."""
    if not _is_port(columns[1]):
        columns = [*_address(columns[0]), *columns[1:]]
    if len(columns) == 3 and ":" in columns[2]:
        columns = [*columns[:2], *columns[2].split(":", 1)]
    host, port, username, password = [*columns, "", ""][:4]
    return host.strip("[]"), port, username, password


def _address(text: str) -> tuple[str, str]:
    host, _, port = text.rpartition(":")
    return host.strip("[]"), port


def _is_port(text: str) -> bool:
    return text.isascii() and text.isdigit() and 0 < int(text) < 65536


def _masked(line: str) -> str:
    """A line nobody could read, short and without what may be a password."""
    return re.sub(r"(?<=[:@\s,;|])[^:@\s,;|/]{3,}", "•••", line[:80])
