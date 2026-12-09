"""A controllable OpenAI-compatible model and web, served through an httpx2 mock transport, and a
mailer that keeps what it sends."""

import json
import re
import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx2

from thingprism.integrations.mail import MailError, Message
from thingprism.integrations.web import Outbound


@dataclass
class Reply:
    text: str = "好的。"
    status: int = 200
    gate: threading.Event | None = None
    """When set, the stream waits for it before its last piece."""
    connect_error: bool = False


class _SSE(httpx2.SyncByteStream):
    def __init__(self, pieces: list[str], gate: threading.Event | None) -> None:
        self.pieces = pieces
        self.gate = gate

    def __iter__(self) -> Iterator[bytes]:
        for index, piece in enumerate(self.pieces):
            if self.gate is not None and index == len(self.pieces) - 1:
                self.gate.wait(10)
            event = {"choices": [{"index": 0, "delta": {"content": piece}}]}
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode()
        yield b"data: [DONE]\n\n"


@dataclass
class FakeModel:
    """Answers ``https://model.test/v1/chat/completions``; hosts named ``down.*`` refuse connections."""

    replies: list[Reply] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    keys: list[str | None] = field(default_factory=list)

    def queue(self, *replies: Reply) -> None:
        self.replies.extend(replies)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host.startswith("down."):
            raise httpx2.ConnectError("connection refused", request=request)
        body = json.loads(request.content)
        self.requests.append(body)
        self.keys.append(request.headers.get("authorization"))
        if request.headers.get("authorization") == "Bearer sk-wrong-0000":
            return httpx2.Response(401, json={"error": {"message": "invalid api key"}})
        reply = self.replies.pop(0) if self.replies else Reply()
        if reply.connect_error:
            raise httpx2.ConnectError("connection refused", request=request)
        if reply.status != 200:
            return httpx2.Response(reply.status, json={"error": {"message": "upstream says no"}})
        text = reply.text
        pieces = [text[i : i + 3] for i in range(0, len(text), 3)] or [""]
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, stream=_SSE(pieces, reply.gate)
        )


@dataclass
class FakeWeb:
    """Pages by URL, and a SearXNG-style search at ``http://search/search``. Every host resolves to a
    public address except the ones listed in ``private``."""

    pages: dict[str, tuple[int, str, bytes | str]] = field(default_factory=dict)
    search_results: list[dict[str, str]] = field(default_factory=list)
    search_status: int = 200
    private: dict[str, str] = field(default_factory=dict)
    seen: list[httpx2.Request] = field(default_factory=list)

    def resolve(self, host: str, port: int, **_: Any) -> list[tuple[Any, ...]]:
        address = self.private.get(host, "93.184.216.34")
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (address, port))]

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        if request.url.host == "search":
            if self.search_status != 200:
                return httpx2.Response(self.search_status, text="busy")
            return httpx2.Response(200, json={"results": self.search_results})
        url = f"{request.url.scheme}://{request.headers['host']}{request.url.raw_path.decode()}"
        if url not in self.pages:
            return httpx2.Response(404, text="not found")
        status, media_type, content = self.pages[url]
        headers = {"content-type": media_type}
        if 300 <= status < 400:
            headers["location"] = str(content)
            return httpx2.Response(status, headers=headers)
        return httpx2.Response(status, headers=headers, content=content)


def outbound(model: FakeModel, web: FakeWeb) -> Outbound:
    def handle(request: httpx2.Request) -> httpx2.Response:
        host = request.url.host
        if host.endswith("model.test") or host.startswith("down."):
            return model.handle(request)
        return web.handle(request)

    return Outbound(transport=httpx2.MockTransport(handle), resolver=web.resolve)


@dataclass
class FakeMailer:
    sent: list[Message] = field(default_factory=list)
    fail: MailError | None = None

    def send(self, message: Message) -> None:
        if self.fail is not None:
            raise self.fail
        self.sent.append(message)

    def code_for(self, email: str) -> str:
        """The six-digit code in the latest message to ``email``."""
        message = next(m for m in reversed(self.sent) if m.to == email)
        found = re.search(r"\b(\d{6})\b", message.text)
        assert found, message.text
        return found.group(1)
