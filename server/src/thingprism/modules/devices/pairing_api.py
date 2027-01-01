"""Routes for connecting a computer: the page's under ``/devices/pairing``, the computer's under
``/api/runner``, where nobody is signed in yet."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, NotFound, TooManyRequests
from thingprism.core.ratelimit import RateLimit
from thingprism.core.security import current_client
from thingprism.core.site import address_of
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature
from thingprism.runner.joining import Join, JoinAs, Sealed

from . import pairing
from .runner_api import DeviceID
from .schemas import PairingOut, PairingState

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/devices/pairing",
    tags=["devices"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
computers = APIRouter(prefix="/api/runner", tags=["runner"], responses=ERROR_RESPONSES)
User = Annotated[WorkspaceContext, Depends(require_permission("instances.use"))]


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Box = Annotated[SecretBox, Depends(_box)]


@router.post("", operation_id="beginPairing", status_code=status.HTTP_201_CREATED)
def begin(ctx: User, session: DB, box: Box, request: Request) -> PairingOut:
    """A link for one computer, good once and for ten minutes. It is shown now and never again."""
    settings = request.app.state.settings
    return pairing.begin(session, ctx, box, address_of(settings, request), released=settings.released)


@router.get("/{pairing_id}", operation_id="readPairing")
def read(ctx: User, session: DB, pairing_id: uuid.UUID) -> PairingState:
    return pairing.state(session, ctx, pairing_id)


@router.delete("/{pairing_id}", operation_id="withdrawPairing", status_code=status.HTTP_204_NO_CONTENT)
def withdraw(ctx: User, session: DB, pairing_id: uuid.UUID) -> None:
    pairing.withdraw(session, ctx, pairing_id)


@computers.post("/look", operation_id="runnerLook")
def look(session: DB, box: Box, request: Request, data: Join) -> Sealed:
    """Where a link leads. It can still be used afterwards."""
    with _counted(request):
        return pairing.look(session, box, data)


@computers.post("/join", operation_id="runnerJoin")
def join(session: DB, box: Box, request: Request, data: JoinAs) -> Sealed:
    with _counted(request):
        return pairing.join(session, box, data)


@computers.post("/leave", operation_id="runnerLeave", status_code=status.HTTP_204_NO_CONTENT)
def leave(device_id: DeviceID, session: DB) -> None:
    """The computer does not want to work for this server any more. Its token is worth nothing from now."""
    pairing.leave(session, device_id)


@contextmanager
def _counted(request: Request) -> Iterator[None]:
    """Ten wrong codes per address, then a break. A code is long enough by itself; this keeps it quiet."""
    wrong: RateLimit = request.app.state.join_limit
    who = current_client().ip or ""
    if wait := wrong.wait(who):
        raise TooManyRequests("试得太多了，过几分钟再试", details={"retry_after": wait})
    try:
        yield
    except NotFound:
        wrong.hit(who)
        raise
