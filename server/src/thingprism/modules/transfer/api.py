from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB, utcnow
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .schemas import (
    AccountCheck,
    LockedFile,
    TransferCheck,
    TransferExport,
    TransferImport,
    TransferImported,
    TransferPreview,
)

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/transfer",
    tags=["transfer"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Manager = Annotated[WorkspaceContext, Depends(require_permission("accounts.manage"))]
Exporter = Annotated[WorkspaceContext, Depends(require_permission("accounts.export"))]


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Box = Annotated[SecretBox, Depends(_box)]


@router.post(
    "/export",
    operation_id="exportToFile",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "A ``.tpx`` file, locked"}},
)
def export_to_file(data: TransferExport, ctx: Exporter, session: DB, box: Box) -> Response:
    """The accounts with their proxies, pools, API keys and settings, locked with the password. Without
    their sign-ins: over there each is signed in once. Whoever knows the password can read the keys, so
    only owners may do it, and the other owners are told."""
    return Response(
        service.export(session, ctx, box, data),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{service.file_name(f"{utcnow():%Y%m%d-%H%M}")}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/preview", operation_id="previewImport")
def preview_import(data: LockedFile, ctx: Manager, session: DB, box: Box) -> TransferPreview:
    """What is in the file, and which of it is here already. Changes nothing."""
    return service.preview(session, ctx, box, data)


@router.post("/check", operation_id="checkImport")
def check_import(
    data: TransferCheck, ctx: Manager, session: DB, box: Box, request: Request
) -> list[AccountCheck]:
    """What a website saw of each account, next to what it would see here with the chosen proxy. Changes
    nothing."""
    return service.check(session, ctx, box, data, request.app.state.proxy_monitor.look)


@router.post("/import", operation_id="importFromFile")
def import_from_file(
    data: TransferImport, ctx: Manager, session: DB, box: Box, request: Request
) -> TransferImported:
    """Add the chosen accounts with their proxies and pools. What cannot be added is named with the
    reason; the rest is there."""
    out, added = service.restore(session, ctx, box, data)
    session.commit()  # the checks read the new proxies in a transaction of their own
    request.app.state.proxy_monitor.check(added)
    return out
