"""How a runner reaches the server: ``ServerLink``. ``HttpLink`` is the remote runner's."""

from typing import Protocol

import httpx2

from .protocol import Ask, CommandResult, Happened, Hello, Welcome, Work


class ServerLink(Protocol):
    def hello(self, data: Hello) -> Welcome: ...

    def ask(self, data: Ask) -> Work: ...

    def answer(self, data: CommandResult) -> None: ...

    def happened(self, data: Happened) -> None: ...


class LinkError(Exception):
    """The server could not be reached or refused the request."""

    def __init__(self, message: str, *, code: str = "", lasting: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.lasting = lasting
        """Trying again soon will not help: the token was withdrawn, or the versions do not match."""


class HttpLink:
    """The runner protocol over HTTP with a bearer token."""

    def __init__(self, server: str, token: str, *, transport: httpx2.BaseTransport | None = None) -> None:
        self._client = httpx2.Client(
            base_url=server.rstrip("/") + "/api/runner",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=httpx2.Timeout(10.0, read=45.0),
            transport=transport,
            follow_redirects=False,
        )

    def _post(self, path: str, body: str) -> bytes:
        try:
            response = self._client.post(path, content=body)
        except httpx2.HTTPError as exc:
            raise LinkError(f"cannot reach the server: {type(exc).__name__}") from exc
        if response.status_code < 400:
            return response.content
        try:
            error = response.json()["error"]
            code, message = str(error["code"]), str(error["message"])
        except (ValueError, KeyError, TypeError):
            code, message = "", f"HTTP {response.status_code}"
        lasting = response.status_code in (401, 403) or code == "protocol_mismatch"
        raise LinkError(message, code=code, lasting=lasting)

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
