from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from thingprism.core.db import DB
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["diagnostics"])
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


@router.get(
    "/diagnostics",
    operation_id="exportDiagnostics",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}, "description": "The diagnostics package"}},
)
def export_diagnostics(ctx: Admin, session: DB, request: Request) -> Response:
    """A zip for maintainers: versions, settings, counts and recent errors, without user data."""
    name, data = service.export(
        session, ctx, settings=request.app.state.settings, engine=request.app.state.engine
    )
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
