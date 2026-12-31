"""Requests of computers that reach this server without HTTPS (``core/channel.py``, ``runner/link.py``).

Such a computer does not send its token: it names itself, and seals what it says with a key made from the
token. Reading it proves who wrote it. The answer is sealed for that very request, so nobody else can give
one, or an old one again, and a request counts once (``Turns``). The routes behind know nothing of this.
"""

import json
import secrets
import threading
import uuid
from collections.abc import Callable
from typing import Any

from fastapi.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from thingprism.core import channel
from thingprism.runner.link import (
    DEVICE,
    LARGEST,
    PLACE,
    REQUEST,
    TURN,
    TURN_OVER,
    TURN_PATH,
    about_answer,
    about_request,
)

KeyOf = Callable[[uuid.UUID], bytes | None]


class SealedRequests:
    def __init__(self, app: ASGIApp, *, key_of: KeyOf, place: str = PLACE) -> None:
        """``place``: the routes it is for. ``key_of`` knows only the computers that belong there."""
        self._app = app
        self._key_of = key_of
        self._place = f"{place}/"
        self._turns = Turns()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self._place):
            return await self._app(scope, receive, send)
        headers = Headers(scope=scope)
        if DEVICE not in headers:
            return await self._app(scope, receive, send)
        nonce, turn = headers.get(REQUEST, ""), headers.get(TURN, "")
        opened = await self._opened(headers[DEVICE], turn, nonce, scope, receive)
        if opened is None:
            return await _refuse(send)
        device_id, key, body = opened
        if scope["path"].removeprefix(self._place) == TURN_PATH.strip("/"):
            return await _say(send, key, nonce, 200, {"turn": self._turns.begin(device_id)})
        if not self._turns.take(device_id, turn, nonce):
            return await _say(send, key, nonce, 409, _error(TURN_OVER, "请再打一次招呼"))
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
        self, device: str, turn: str, nonce: str, scope: Scope, receive: Receive
    ) -> tuple[uuid.UUID, bytes, bytes] | None:
        try:
            device_id = uuid.UUID(device)
        except ValueError:
            return None
        key = await run_in_threadpool(self._key_of, device_id)
        if key is None or not nonce.isascii():
            return None
        parts, more, size = [], True, 0
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return None
            parts.append(message.get("body", b""))
            size += len(parts[-1])
            if size > LARGEST:
                return None
            more = message.get("more_body", False)
        try:
            about = about_request(scope["path"].removeprefix(self._place), turn, nonce)
            return device_id, key, channel.unseal(key, b"".join(parts), about=about)
        except channel.NotForUs:
            return None


class Turns:
    """Which requests have been heard. A turn begins with every greeting of a computer; what belongs to
    none we know, or was heard before, is not from the computer but from somebody who listened. Kept in
    memory only: after a restart all turns are over, and the computers begin new ones by themselves."""

    KEPT = 4
    """Turns per computer: requests of the one before may still be on the way."""
    HEARD = 20_000

    def __init__(self) -> None:
        self._of: dict[uuid.UUID, dict[str, set[str]]] = {}
        self._lock = threading.Lock()

    def begin(self, device_id: uuid.UUID) -> str:
        turn = secrets.token_hex(16)
        with self._lock:
            mine = self._of.setdefault(device_id, {})
            mine[turn] = set()
            while len(mine) > self.KEPT:
                del mine[next(iter(mine))]
        return turn

    def take(self, device_id: uuid.UUID, turn: str, request: str) -> bool:
        with self._lock:
            heard = self._of.get(device_id, {}).get(turn)
            if heard is None or not request or request in heard or len(heard) >= self.HEARD:
                return False
            heard.add(request)
            return True


async def _say(send: Send, key: bytes, nonce: str, status: int, answer: object) -> None:
    body = channel.seal(key, json.dumps(answer).encode(), about=about_answer(nonce, status))
    headers = [(b"content-type", b"application/octet-stream"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def _error(code: str, message: str) -> dict[str, object]:
    return {"error": {"code": code, "message": message, "details": None}}


async def _refuse(send: Send) -> None:
    """Not sealed: we do not know with what. The computer takes it for what it is, a hint."""
    error = _error("invalid_runner_token", "这台电脑已经断开，请重新连接")
    body = json.dumps(error, ensure_ascii=False).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": 401, "headers": headers})
    await send({"type": "http.response.body", "body": body})
