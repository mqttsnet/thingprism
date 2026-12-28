from typing import Annotated

from fastapi import APIRouter, Depends

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service
from .schemas import TodoOut

# Every workspace has the panel; a source whose feature the workspace lacks adds nothing to it.
router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["notifications"], responses=ERROR_RESPONSES)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]


@router.get("/todo", operation_id="listTodo")
def list_todo(ctx: Viewer, session: DB) -> list[TodoOut]:
    """What waits for me now, the most pressing first. Settled matters are gone by themselves."""
    return service.todo(session, ctx)
