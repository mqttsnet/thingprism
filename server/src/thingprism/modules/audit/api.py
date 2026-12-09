import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from thingprism.core.db import DB
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service
from .schemas import AuditGroup, AuditPage

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["audit"])
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


@router.get("/audit", operation_id="listAuditEvents")
def list_events(
    ctx: Admin,
    session: DB,
    group: AuditGroup | None = None,
    account_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditPage:
    """The workspace's audit log, newest first. Admins only."""
    return service.list_events(
        session, ctx, group=group, account_id=account_id, actor_id=actor_id, limit=limit, offset=offset
    )
