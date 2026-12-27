from typing import Annotated

from fastapi import APIRouter, Depends, Query

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .schemas import ActivityOut

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["activity"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("usage.read"))]


@router.get("/activity", operation_id="getActivity")
def get_activity(ctx: Reader, session: DB, tz: Annotated[str, Query(max_length=64)] = "UTC") -> ActivityOut:
    """What is going on now. After that, ``activity.*`` events say what changes; ``live.again`` means that
    this has to be asked once more."""
    return service.activity(session, ctx, tz)
