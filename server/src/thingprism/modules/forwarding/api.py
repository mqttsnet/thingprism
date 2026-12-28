import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, TooManyRequests
from thingprism.core.ratelimit import RateLimit
from thingprism.integrations.web import Outbound
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service
from .schemas import ForwardTargetIn, ForwardTargetOut, ForwardTargetUpdate

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/forwards", tags=["notifications"], responses=ERROR_RESPONSES
)
Member = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def _outbound(request: Request) -> Outbound:
    return request.app.state.outbound


def _one_try(request: Request, ctx: Member) -> None:
    """Both routes that send at once: nobody uses this server to send messages in a row."""
    limit: RateLimit = request.app.state.forward_limit
    key = str(ctx.user.id)
    if limit.wait(key):
        raise TooManyRequests("试得太多了，过几分钟再试")
    limit.hit(key)


Box = Annotated[SecretBox, Depends(_box)]
Outside = Annotated[Outbound, Depends(_outbound)]


@router.get("", operation_id="listForwards")
def list_targets(ctx: Member, session: DB) -> list[ForwardTargetOut]:
    """Your own places only; nobody sees those of others."""
    return service.list_targets(session, ctx)


@router.post(
    "", status_code=status.HTTP_201_CREATED, operation_id="addForward", dependencies=[Depends(_one_try)]
)
def add(data: ForwardTargetIn, ctx: Member, session: DB, box: Box, outbound: Outside) -> ForwardTargetOut:
    """Sends a first message right away and keeps the address only when that arrives."""
    return service.add(session, ctx, data, box, outbound)


@router.patch("/{target_id}", operation_id="updateForward")
def update(target_id: uuid.UUID, data: ForwardTargetUpdate, ctx: Member, session: DB) -> ForwardTargetOut:
    return service.update(session, ctx, target_id, data)


@router.delete("/{target_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteForward")
def remove(target_id: uuid.UUID, ctx: Member, session: DB) -> None:
    service.remove(session, ctx, target_id)


@router.post("/{target_id}/test", operation_id="testForward", dependencies=[Depends(_one_try)])
def test(target_id: uuid.UUID, ctx: Member, session: DB, box: Box, outbound: Outside) -> ForwardTargetOut:
    """Send one message now. What went wrong is in ``error``."""
    return service.test(session, ctx, target_id, box, outbound)
