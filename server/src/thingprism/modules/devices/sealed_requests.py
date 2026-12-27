"""Requests of computers that reach this server without HTTPS (``core/channel.py``, ``runner/link.py``).

Such a computer does not send its token: it names itself, and seals what it says with a key made from the
token. Reading it proves who wrote it. The answer is sealed for that very request, so nobody else can give
one, or an old one again. The routes behind know nothing of this.
"""

import base64
import json
import uuid
from collections.abc import Callable
from typing import Any

from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from thingprism.core import channel
from thingprism.runner.link import DEVICE, REQUEST, about_answer, about_request

PREFIX = "/api/runner/"
KeyOf = Callable[[uuid.UUID], bytes | None]


class SealedRequests:
    def __init__(self, app: ASGIApp, *, key_of: KeyOf) -> None:
        self._app = app
        self._key_of = key_of

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(PREFIX):
            return await self._app(scope, receive, send)
        headers = Headers(scope=scope)
        if DEVICE not in headers:
            return await self._app(scope, receive, send)
        nonce = headers.get(REQUEST, "")
        opened = await self._opened(headers[DEVICE], nonce, scope, receive)
        if opened is None:
            return await _refuse(send)
        device_id, key, body = opened
        inner = {
            **scope,
            "headers": [
                *((k, v) for k, v in scope["headers"] if k not in (b"content-type", b"content-length")),
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
            "state": {**scope.get("state", {}), "sealed_device": device_id},
        }
        started: dict[str, Any] = {}
        parts: list[bytes] = []

        async def hear() -> Message:
            return {"type": "http.request", "body": body, "more_body": False}

        async def say(message: Message) -> None:
            if message["type"] == "http.response.start":
                started.update(message)
                if started["status"] == 204:
                    started["status"] = 200  # there is a body now: the proof that it is from us
                return
            parts.append(message.get("body", b""))
            if message.get("more_body"):
                return
            about = about_answer(nonce, started["status"])
            sealed = channel.seal(key, b"".join(parts), about=about)
            kept = [
                (k, v) for k, v in started["headers"] if k.lower() not in (b"content-length", b"content-type")
            ]
            size = (b"content-length", str(len(sealed)).encode())
            kind = (b"content-type", b"application/octet-stream")
            await send({**started, "headers": [*kept, size, kind, (REQUEST.encode(), nonce.encode())]})
            await send({"type": "http.response.body", "body": sealed})

        await self._app(inner, hear, say)

    async def _opened(
        self, device: str, nonce: str, scope: Scope, receive: Receive
    ) -> tuple[uuid.UUID, bytes, bytes] | None:
        try:
            device_id = uuid.UUID(device)
        except ValueError:
            return None
        key = await run_in_threadpool(self._key_of, device_id)
        if key is None or not nonce.isascii():
            return None
        parts, more = [], True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return None
            parts.append(message.get("body", b""))
            more = message.get("more_body", False)
        try:
            about = about_request(scope["path"].removeprefix(PREFIX), nonce)
            return device_id, key, channel.unseal(key, b"".join(parts), about=about)
        except channel.NotForUs:
            return None


async def _refuse(send: Send) -> None:
    """Not sealed: we do not know with what. The computer takes it for what it is, a hint."""
    error = {"code": "invalid_runner_token", "message": "这台电脑已经断开，请重新配对", "details": None}
    body = json.dumps({"error": error}, ensure_ascii=False).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": 401, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def decoded(key: str) -> bytes:
    return base64.b64decode(key)
