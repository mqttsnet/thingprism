"""How a runner reaches the server: ``ServerLink``. ``HttpLink`` is the remote runner's."""

import asyncio
import base64
import json
import secrets
import threading
import uuid
from typing import Protocol

import httpx2

from thingprism.core import channel
from thingprism.core.schemas import Reason

from . import joining
from .protocol import Ask, CommandResult, Happened, Hello, OpenHere, Welcome, WindowHere, WindowsHere, Work
from .screens.join import join as join_screen
from .screens.known import ScreenId

DEVICE, REQUEST, TURN = "x-thingprism-device", "x-thingprism-request", "x-thingprism-turn"
TURN_PATH, TURN_OVER = "/turn", "turn_over"
PLACE = "/api/runner"
"""Where on the server these routes are. What a computer says to one place counts at no other."""
LARGEST = 64 * 1024 * 1024
"""Bytes of one message, either way. Whoever sends more is not one of us."""


def about_request(path: str, turn: str, request: str) -> str:
    return f"request:{path.strip('/')}:{turn}:{request}"


def about_answer(request: str, status: int) -> str:
    return f"answer:{request}:{status}"


VERSIONS = frozenset({"computer_older", "server_older"})
CERTIFICATE = "join_certificate"
STRANGER = "join_stranger"
"""Not our server, or it does not know us any more; that cannot be told apart without HTTPS."""


class ServerLink(Protocol):
    def hello(self, data: Hello) -> Welcome: ...

    def ask(self, data: Ask) -> Work: ...

    def answer(self, data: CommandResult) -> None: ...

    def happened(self, data: Happened) -> None: ...

    def join(self, number: uuid.UUID, screen: ScreenId, *, watch: bool) -> None:
        """Connect a screen to whoever wants to see it. Returns when that is over."""
        ...


class LinkError(Exception):
    """The server could not be reached or refused the request."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "",
        lasting: bool = False,
        why: Reason | None = None,
        answered: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.why = why
        """What the server said, when it said something."""
        self.answered = answered
        """Something came back, and it was no good."""
        self.lasting = lasting
        """Trying again soon will not help: the token was withdrawn, or the versions do not match."""


class HttpLink:
    """The runner protocol over HTTP. With HTTPS the token is sent along. Without it, for a server in one's
    own network, ``device_id`` is given and the token never leaves the computer: everything is sealed with
    a key made from it, so that only this server can say what is to be done here.

    Each greeting begins a turn. The server names it, and within it every request counts once, so what
    somebody has listened in on is of no use again, not even after the server was restarted."""

    def __init__(
        self,
        server: str,
        token: str,
        *,
        device_id: uuid.UUID | None = None,
        transport: httpx2.BaseTransport | None = None,
        place: str = PLACE,
        patience: float = 45.0,
    ) -> None:
        """``patience``: seconds to wait for an answer. Asking for work is answered when there is some."""
        self._key = channel.key_from(token, "runner") if device_id is not None else None
        who = {DEVICE: str(device_id)} if device_id is not None else {"Authorization": f"Bearer {token}"}
        self._server, self._who = server, who
        headers = {**who, "Content-Type": "application/json"}
        self._client = _client(server, transport, headers=headers, place=place, patience=patience)
        self._turn = ""
        self._lock = threading.Lock()

    def _post(self, path: str, body: str) -> bytes:
        if self._key is None:
            response = _send(self._client, path, body.encode())
            return _checked(response.status_code, response.content)
        try:
            return self._sealed(self._key, path, self._turn_of(self._key), body.encode())
        except LinkError as exc:
            if exc.code != TURN_OVER:
                raise
        # The server was restarted, or has had many greetings since: a new turn, and once more.
        with self._lock:
            self._turn = ""
        return self._sealed(self._key, path, self._turn_of(self._key), body.encode())

    def _turn_of(self, key: bytes) -> str:
        with self._lock:
            if not self._turn:
                self._turn = json.loads(self._sealed(key, TURN_PATH, "", b""))["turn"]
            return self._turn

    def _sealed(self, key: bytes, path: str, turn: str, body: bytes) -> bytes:
        request = secrets.token_hex(16)
        sealed = channel.seal(key, body, about=about_request(path, turn, request))
        response = _send(self._client, path, sealed, headers={REQUEST: request, TURN: turn})
        try:
            about = about_answer(request, response.status_code)
            content = channel.unseal(key, response.content, about=about)
        except channel.NotForUs:
            # Whoever answered does not have our key: another machine has this address now, or the server
            # has forgotten us. Nothing it says counts; the real one may be back later.
            raise LinkError("the answer is not from our server", code=STRANGER, lasting=True) from None
        return _checked(response.status_code, content)

    def leave(self) -> None:
        self._post("/leave", "")

    def hello(self, data: Hello) -> Welcome:
        with self._lock:
            self._turn = ""
        return Welcome.model_validate_json(self._post("/hello", data.model_dump_json()))

    def ask(self, data: Ask) -> Work:
        return Work.model_validate_json(self._post("/ask", data.model_dump_json()))

    def answer(self, data: CommandResult) -> None:
        self._post("/answer", data.model_dump_json())

    def happened(self, data: Happened) -> None:
        self._post("/happened", data.model_dump_json())

    def windows(self) -> WindowsHere:
        """Those of this computer that its owner may open."""
        return WindowsHere.model_validate_json(self._post("/windows", ""))

    def open_window(self, window_id: uuid.UUID) -> WindowHere:
        """The server starts it, as the button on its page does, or says why it does not."""
        body = OpenHere(window_id=window_id).model_dump_json()
        return WindowHere.model_validate_json(self._post("/windows/open", body))

    def join(self, number: uuid.UUID, screen: ScreenId, *, watch: bool) -> None:
        asyncio.run(join_screen(self._server, self._who, self._key, number, screen, watch=watch))

    def close(self) -> None:
        self._client.close()


# ------------------------------------------------------------------ the first time


def look(
    link: joining.JoinLink, version: str, transport: httpx2.BaseTransport | None = None
) -> joining.About:
    """Where a link leads. It can still be used afterwards."""
    asked = joining.Join(pairing=joining.name_of(link.code), version=version)
    return joining.About.model_validate_json(say_first(link, "/look", asked.model_dump_json(), transport))


def join(
    link: joining.JoinLink,
    *,
    version: str,
    name: str,
    os: str,
    transport: httpx2.BaseTransport | None = None,
) -> joining.Joined:
    asked = joining.JoinAs(pairing=joining.name_of(link.code), version=version, name=name[:80], os=os[:80])
    return joining.Joined.model_validate_json(say_first(link, "/join", asked.model_dump_json(), transport))


def say_first(
    link: joining.JoinLink,
    path: str,
    body: str,
    transport: httpx2.BaseTransport | None,
    *,
    place: str = PLACE,
) -> bytes:
    """Raises ``JoinRefused``. An answer that was not sealed with the code's key is no answer."""
    headers = {"Content-Type": "application/json"}
    with _client(link.server, transport, headers=headers, place=place) as client:
        try:
            response = _send(client, path, body.encode())
        except LinkError as exc:
            why = CERTIFICATE if exc.code == CERTIFICATE else "join_server_unreachable"
            raise joining.JoinRefused(joining.reason(why, host=link.host)) from None
        try:
            sealed = joining.Sealed.model_validate_json(_checked(response.status_code, response.content))
            return channel.unseal(
                joining.answer_key(link.code), base64.b64decode(sealed.sealed), about=joining.ANSWER
            )
        except LinkError as exc:
            raise joining.JoinRefused(exc.why or joining.reason("join_no_server", host=link.host)) from None
        except (ValueError, channel.NotForUs):
            raise joining.JoinRefused(joining.reason("join_no_server", host=link.host)) from None


# ------------------------------------------------------------------ requests


def _client(
    server: str,
    transport: httpx2.BaseTransport | None,
    *,
    headers: dict[str, str],
    place: str,
    patience: float = 45.0,
) -> httpx2.Client:
    return httpx2.Client(
        base_url=server.rstrip("/") + place,
        headers=headers,
        timeout=httpx2.Timeout(10.0, read=patience),
        transport=transport,
        follow_redirects=False,
    )


def _send(
    client: httpx2.Client, path: str, body: bytes, headers: dict[str, str] | None = None
) -> httpx2.Response:
    try:
        with client.stream("POST", path, content=body, headers=headers) as response:
            read = bytearray()
            for part in response.iter_bytes():
                read += part
                if len(read) > LARGEST:
                    raise LinkError("the answer has no end", answered=True)
            return httpx2.Response(response.status_code, content=bytes(read))
    except httpx2.HTTPError as exc:
        code = CERTIFICATE if "certificate" in str(exc).lower() else ""
        raise LinkError(f"cannot reach the server: {type(exc).__name__}", code=code) from exc


def _checked(status: int, content: bytes) -> bytes:
    if status < 400:
        return content
    why: Reason | None = None
    try:
        error = json.loads(content)["error"]
        code, message = str(error["code"]), str(error["message"])
        why = Reason(code=code, text=message[:300], params=error.get("params") or {})
    except (ValueError, KeyError, TypeError):
        code, message = "", f"HTTP {status}"
    lasting = status in (401, 403) or code in VERSIONS
    raise LinkError(message, code=code, lasting=lasting, why=why, answered=True)
