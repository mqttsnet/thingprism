"""The address a browser ends on after signing in, pasted back by hand.

Official programs wait for it on a local port. When the user signs in in another window or on
another computer, that page cannot reach the port; the address is handed over here instead. It is
checked first, so a wrong paste gets an answer that says what is wrong, and only ever goes to the
port the official program itself named in its link.
"""

import http.client
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from thingprism.core.schemas import Reason

from ..reasons import reason

LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
MAX_REDIRECTS = 3


@dataclass(frozen=True, slots=True)
class Callback:
    """Where the program waits, read from the link it gave."""

    port: int
    path: str
    state: str | None

    @classmethod
    def from_link(cls, link: str) -> "Callback | None":
        query = parse_qs(urlsplit(link).query)
        target = urlsplit(query.get("redirect_uri", [""])[0])
        try:
            port = target.port
        except ValueError:
            return None
        if target.hostname not in LOOPBACK or port is None:
            return None
        return cls(port, target.path or "/", query.get("state", [None])[0])


def check(text: str, callback: Callback | None) -> Reason | None:
    """What is wrong with a pasted address, or None."""
    text = text.strip()
    if not text:
        return reason("paste_empty")
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return reason("paste_not_address")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return reason("paste_not_address")
    query = parse_qs(parts.query)
    if parts.path.endswith("/authorize") or "redirect_uri" in query:
        return reason("paste_first_link")
    if callback is None or parts.hostname not in LOOPBACK or port != callback.port:
        return reason("paste_wrong_address")
    if parts.path != callback.path:
        return reason("paste_not_address")
    if "error" in query:
        return reason("sign_in_declined")
    if "code" not in query:
        return reason("paste_no_code")
    if callback.state and query.get("state", [None])[0] != callback.state:
        return reason("paste_other_sign_in")
    return None


def deliver(text: str, callback: Callback, *, timeout: float = 30.0) -> Reason | None:
    """Hand a checked address to the waiting program, as the browser would have done.

    Straight to this computer, past any proxy setting. Redirects are followed while they stay on the
    same port: some programs finish only when their own "signed in" page is opened."""
    parts = urlsplit(text.strip())
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    for _ in range(MAX_REDIRECTS + 1):
        location = _get(callback.port, path, timeout)
        if location is None:
            return reason("sign_in_not_waiting")
        if not location:
            return None
        target = urlsplit(location)
        if target.hostname is not None and (
            target.hostname not in LOOPBACK or (target.port or 80) != callback.port
        ):
            return None
        path = (target.path or "/") + (f"?{target.query}" if target.query else "")
    return None


def _get(port: int, path: str, timeout: float) -> str | None:
    """The redirect target, "" for a final answer, None when nobody listens."""
    for host in ("127.0.0.1", "::1"):
        connection = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            connection.request("GET", path, headers={"Host": f"localhost:{port}"})
            response = connection.getresponse()
            response.read(65536)
            return response.getheader("Location", "") if response.status in range(300, 400) else ""
        except ConnectionRefusedError:
            continue
        except (OSError, http.client.HTTPException):
            # The program may answer by closing: it has the code, and its exit tells how it went.
            return ""
        finally:
            connection.close()
    return None
