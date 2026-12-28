"""``/instances/defaults``: the account a folder is usually opened with. It is set by opening a window
(``remember`` of ``POST /instances``)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .schemas import FolderAccountOut

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["instances"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
User = Annotated[WorkspaceContext, Depends(require_permission("instances.use"))]
Path = Annotated[str, Query(min_length=1, max_length=1024)]
ProviderId = Annotated[str, Query(max_length=64)]


@router.get("/instances/defaults", operation_id="getFolderAccount")
def get_folder_account(
    ctx: User, session: DB, device_id: uuid.UUID, path: Path, provider: ProviderId
) -> FolderAccountOut | None:
    """``null``: nothing is remembered, or it cannot be used now."""
    return service.suggested(session, ctx, device_id, path, provider)


@router.delete(
    "/instances/defaults", operation_id="forgetFolderAccount", status_code=status.HTTP_204_NO_CONTENT
)
def forget_folder_account(
    ctx: User, session: DB, device_id: uuid.UUID, path: Path, provider: ProviderId
) -> None:
    """不再记住"""
    service.forget(session, ctx, device_id, path, provider)
