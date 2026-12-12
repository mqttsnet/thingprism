import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from thingprism.core.db import DB
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import InsightsOut

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.PUBLISHING))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["insights"],
)
Member = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]


@router.get("/insights", operation_id="getInsights")
def get_insights(
    ctx: Member,
    session: DB,
    days: Annotated[int, Query(ge=1, le=366)] = 30,
    platform: str | None = None,
    account_id: uuid.UUID | None = None,
    tz_offset: Annotated[int, Query(ge=-840, le=840, description="Minutes east of UTC")] = 0,
) -> InsightsOut:
    """Publishing statistics for the last ``days`` days, from ThingPrism's own records."""
    return service.overview(
        session, ctx, days=days, platform=platform, account_id=account_id, tz_offset=tz_offset
    )
