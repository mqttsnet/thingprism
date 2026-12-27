"""How a runner reaches the server: ``ServerLink``. ``HttpLink`` is the remote runner's."""

import base64
import json
import secrets
import uuid
from typing import Protocol

import httpx2

from thingprism.core import channel
from thingprism.core.schemas import Reason

from . import joining
from .protocol import Ask, CommandResult, Happened, Hello, Welcome, Work

DEVICE, REQUEST = "x-thingprism-device", "x-thingprism-request"


def about_request(path: str, request: str) -> str:
    return f"request:{path.strip('/')}:{request}"


def about_answer(request: str, status: int) -> str:
    return f"answer:{request}:{status}"


VERSIONS = frozenset({"computer_older", "server_older"})
STRANGER = "join_stranger"
"""Not our server, or it does not know us any more; that cannot be told apart without HTTPS."""


class ServerLink(Protocol):
    def hello(self, data: Hello) -> Welcome: ...

    def ask(self, data: Ask) -> Work: ...

    def answer(self, data: CommandResult) -> None: ...

    def happened(self, data: Happened) -> None: ...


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
    a key made from it, so that only this server can say what is to be done here."""

    def __init__(
        self,
        server: str,
        token: str,
        *,
        device_id: uuid.UUID | None = None,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self._key = channel.key_from(token, "runner") if device_id is not None else None
        who = {DEVICE: str(device_id)} if device_id is not None else {"Authorization": f"Bearer {token}"}
        self._client = _client(server, transport, headers={**who, "Content-Type": "application/json"})

    def _post(self, path: str, body: str) -> bytes:
        if self._key is None:
            response = _send(self._client, path, body.encode())
            return _checked(response.status_code, response.content)
        request = secrets.token_hex(16)
        sealed = channel.seal(self._key, body.encode(), about=about_request(path, request))
        response = _send(self._client, path, sealed, headers={REQUEST: request})
        try:
            about = about_answer(request, response.status_code)
            content = channel.unseal(self._key, response.content, about=about)
        except channel.NotForUs:
            # Whoever answered does not have our key: another machine has this address now, or the server
            # has forgotten us. Nothing it says counts; the real one may be back later.
            raise LinkError("the answer is not from our server", code=STRANGER, lasting=True) from None
        return _checked(response.status_code, content)

    def leave(self) -> None:
        self._post("/leave", "")

    def hello(self, data: Hello) -> Welcome:
        return Welcome.model_validate_json(self._post("/hello", data.model_dump_json()))

    def ask(self, data: Ask) -> Work:
        return Work.model_validate_json(self._post("/ask", data.model_dump_json()))

    def answer(self, data: CommandResult) -> None:
        self._post("/answer", data.model_dump_json())

    def happened(self, data: Happened) -> None:
        self._post("/happened", data.model_dump_json())

    def close(self) -> None:
        self._client.close()


# ------------------------------------------------------------------ the first time


def look(
    link: joining.JoinLink, version: str, transport: httpx2.BaseTransport | None = None
) -> joining.About:
    """Where a link leads. It can still be used afterwards."""
    asked = joining.Join(pairing=joining.name_of(link.code), version=version)
    return joining.About.model_validate_json(_first(link, "/look", asked.model_dump_json(), transport))


def join(
    link: joining.JoinLink,
    *,
    version: str,
    name: str,
    os: str,
    transport: httpx2.BaseTransport | None = None,
) -> joining.Joined:
    asked = joining.JoinAs(pairing=joining.name_of(link.code), version=version, name=name[:80], os=os[:80])
    return joining.Joined.model_validate_json(_first(link, "/join", asked.model_dump_json(), transport))


def _first(link: joining.JoinLink, path: str, body: str, transport: httpx2.BaseTransport | None) -> bytes:
    """Raises ``JoinRefused``. An answer that was not sealed with the code's key is no answer."""
    with _client(link.server, transport, headers={"Content-Type": "application/json"}) as client:
        try:
            response = _send(client, path, body.encode())
        except LinkError:
            raise joining.JoinRefused(joining.reason("join_server_unreachable", host=link.host)) from None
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


def _client(server: str, transport: httpx2.BaseTransport | None, *, headers: dict[str, str]) -> httpx2.Client:
    return httpx2.Client(
        base_url=server.rstrip("/") + "/api/runner",
        headers=headers,
        timeout=httpx2.Timeout(10.0, read=45.0),
        transport=transport,
        follow_redirects=False,
    )


def _send(
    client: httpx2.Client, path: str, body: bytes, headers: dict[str, str] | None = None
) -> httpx2.Response:
    try:
        return client.post(path, content=body, headers=headers)
    except httpx2.HTTPError as exc:
        raise LinkError(f"cannot reach the server: {type(exc).__name__}") from exc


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
