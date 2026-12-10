"""The runner protocol over HTTP, for remote runners (``thingprism runner``).

A runner authenticates with ``Authorization: Bearer <token>`` (shown once when an admin adds it).
"""

import json
import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import ValidationError

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError, NotFound, Unauthorized
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import SessionHub
from thingprism.modules.media import service as media
from thingprism.modules.publishing import service as publishing
from thingprism.runner.protocol import (
    PROTOCOL,
    Ack,
    FrameAck,
    FrameMeta,
    Hello,
    NextIn,
    NextOut,
    Report,
    SessionEnd,
    Welcome,
)

from . import service

router = APIRouter(prefix="/api/runner", tags=["runner"], responses=ERROR_RESPONSES)
MAX_FRAME = 3 * 1024 * 1024
POLL_SECONDS = 1.0


def current_runner(session: DB, authorization: Annotated[str, Header()] = "") -> uuid.UUID:
    scheme, _, token = authorization.partition(" ")
    runner_id = accounts.authenticate_runner(session, token.strip()) if scheme.lower() == "bearer" else None
    if runner_id is None:
        raise Unauthorized("执行节点令牌无效", code="invalid_runner_token")
    return runner_id


RunnerID = Annotated[uuid.UUID, Depends(current_runner)]


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def _hub(request: Request) -> SessionHub:
    return request.app.state.session_hub


Box = Annotated[SecretBox, Depends(_box)]
Hub = Annotated[SessionHub, Depends(_hub)]


@router.post("/hello", operation_id="runnerHello")
def hello(runner_id: RunnerID, session: DB, data: Hello, request: Request) -> Welcome:
    if data.protocol != PROTOCOL:
        raise AppError(
            f"执行节点协议版本 {data.protocol} 与服务端（{PROTOCOL}）不一致，请升级执行节点",
            code="protocol_mismatch",
        )
    return service.hello(session, runner_id, data, request.app.state.settings.proxy_check_url)


@router.post("/next", operation_id="runnerNext")
def next_task(runner_id: RunnerID, session: DB, data: NextIn, box: Box, request: Request) -> NextOut:
    """Long poll for work: returns as soon as there is a task, or after ``wait_seconds``."""
    check_url = request.app.state.settings.proxy_check_url
    deadline = time.monotonic() + data.wait_seconds
    while True:
        task = service.next_task(session, runner_id, data, box=box, check_url=check_url)
        session.commit()
        if task is not None or time.monotonic() >= deadline:
            return NextOut(task=task)
        time.sleep(POLL_SECONDS)


@router.post("/attempts/{attempt_id}/report", operation_id="runnerReport")
def report(runner_id: RunnerID, session: DB, attempt_id: uuid.UUID, data: Report) -> Ack:
    """A step of a publish attempt. ``submitting`` is acknowledged only after it is stored."""
    return publishing.report(session, runner_id, attempt_id, data)


@router.get("/blobs/{sha256}", operation_id="runnerBlob", response_class=FileResponse)
def blob(runner_id: RunnerID, session: DB, sha256: str, request: Request) -> FileResponse:
    runner = accounts.get_runner(session, runner_id)
    if len(sha256) != 64 or not media.blob_in_workspace(session, runner.workspace_id, sha256):
        raise NotFound("文件不存在")
    store: LocalBlobStore = request.app.state.blob_store
    return FileResponse(media.blob_path(store, sha256), media_type="application/octet-stream")


@router.post("/sessions/{session_id}/frame", operation_id="runnerFrame")
async def frame(
    runner_id: RunnerID,
    session: DB,
    session_id: uuid.UUID,
    request: Request,
    hub: Hub,
    x_frame_meta: Annotated[str, Header()] = "{}",
) -> FrameAck:
    """A JPEG of the page (request body) and what it shows; returns the member's input."""
    body = await request.body()
    if len(body) > MAX_FRAME:
        raise AppError("画面太大", code="frame_too_large")
    try:
        meta = FrameMeta.model_validate(json.loads(x_frame_meta))
    except (ValueError, ValidationError):
        raise AppError("画面信息格式不正确", code="invalid_frame_meta") from None
    return await run_in_threadpool(service.frame, session, hub, runner_id, session_id, body, meta)


@router.post(
    "/sessions/{session_id}/end", operation_id="runnerEndSession", status_code=status.HTTP_204_NO_CONTENT
)
def end_session(runner_id: RunnerID, session: DB, session_id: uuid.UUID, data: SessionEnd, hub: Hub) -> None:
    service.end_session(session, hub, runner_id, session_id, data)
