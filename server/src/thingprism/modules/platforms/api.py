from typing import Annotated

from fastapi import APIRouter, Depends

from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service
from .schemas import PlatformOut

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["platforms"], responses=ERROR_RESPONSES)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]


@router.get("/platforms", operation_id="listPlatforms")
def list_platforms(_ctx: Viewer) -> list[PlatformOut]:
    """Platforms a work can have a version for, with what each accepts."""
    return service.list_platforms()
