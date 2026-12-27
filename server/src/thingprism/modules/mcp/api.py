"""MCP for applications: ``/mcp`` beside the gateway's ``/v1``, with the same key.

An application gets one key for both. It obeys the gateway's switch and its setting of where requests may
come from, and asks for its key itself: no session of a browser counts here.
"""

import json
from typing import Any
from urllib.parse import urlsplit

import anyio.to_thread
from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse, Response

from thingprism.modules.gateway.service import Refused, came_from, key_of

from .callers import of_app
from .rpc import Conversation

door = APIRouter(tags=["mcp"])
"""At the root, and in the gateway's door for the network."""

MAX_BODY = 4 * 1024 * 1024


def _same_origin(request: Request, origin: str | None) -> bool:
    """Browsers send ``Origin``; a page on another site must not drive the endpoint (DNS rebinding)."""
    if not origin or origin == "null":
        return origin is None
    return urlsplit(origin).netloc == request.headers.get("host", "")


def _respond(answer: Any) -> Response:
    if answer is None:
        return Response(status_code=status.HTTP_202_ACCEPTED)
    return JSONResponse(answer)


@door.post("/mcp", include_in_schema=False)
async def door_mcp(request: Request) -> Response:
    """Whatever is no key of an application is refused like a wrong one."""
    if not _same_origin(request, request.headers.get("origin")):
        return _refuse(403, "origin_refused", "不接受来自其他网站的请求")
    try:
        app = await request.app.state.gateway.caller(key_of(request), came_from(request))
        payload = await _payload(request)
    except Refused as exc:
        return _refuse(exc.status, exc.reason.code, exc.reason.text, exc.retry_after)
    if payload is None:
        return _refuse(400, "bad_request", "请求的内容不是 JSON，或者太大")

    def work() -> Response:
        # Not ``begin()``: what is done so far is committed before other servers are asked, which may
        # take a while, and the next question goes on in the same session.
        with request.app.state.session_factory() as session:
            answer = Conversation(session, of_app(session, app), request.app.state.public_mcp).answer(payload)
            session.commit()
            return _respond(answer)

    try:
        return await anyio.to_thread.run_sync(work)
    except Refused as exc:
        return _refuse(exc.status, exc.reason.code, exc.reason.text, exc.retry_after)


@door.get("/mcp", include_in_schema=False)
@door.delete("/mcp", include_in_schema=False)
def door_other() -> Response:
    """Clients ask whether there is a stream to listen to, or a session to end. There is neither."""
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED, headers={"Allow": "POST"})


async def _payload(request: Request) -> Any:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BODY:
            return None
    try:
        return json.loads(data)
    except ValueError:
        return None


def _refuse(status_code: int, code: str, message: str, retry_after: int | None = None) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else {}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse({"error": {"code": code, "message": message}}, status_code, headers)
