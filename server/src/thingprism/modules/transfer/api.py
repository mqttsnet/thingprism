import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response, status

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB, utcnow
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import moving, service
from .schemas import (
    AccountCheck,
    LockedFile,
    MoveOut,
    TransferCheck,
    TransferExport,
    TransferImport,
    TransferImported,
    TransferMove,
    TransferPreview,
)

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/transfer",
    tags=["transfer"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Manager = Annotated[WorkspaceContext, Depends(require_permission("accounts.manage"))]
Starter = Annotated[WorkspaceContext, Depends(require_permission("accounts.read"))]
"""``moving.get`` asks who began it. That is enough also when they may export nothing any more: their own
sign-in must not get lost for it. The file is another matter: it has the keys of the workspace in it."""
Exporter = Annotated[WorkspaceContext, Depends(require_permission("accounts.export"))]


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Box = Annotated[SecretBox, Depends(_box)]
TPX: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/octet-stream": {}}, "description": "A ``.tpx`` file, locked"}
}


@router.post("/export", operation_id="exportToFile", response_class=Response, responses=TPX)
def export_to_file(data: TransferExport, ctx: Exporter, session: DB, box: Box) -> Response:
    """The accounts with their proxies, pools, API keys and settings, locked with the password. Without
    their sign-ins: over there each is signed in once. Whoever knows the password can read the keys, so
    only owners may do it, and the other owners are told."""
    return _file(service.export(session, ctx, box, data))


def _file(content: bytes) -> Response:
    return Response(
        content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{service.file_name(f"{utcnow():%Y%m%d-%H%M}")}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/moves", status_code=status.HTTP_201_CREATED, operation_id="startMove")
def start_move(data: TransferMove, ctx: Exporter, session: DB, box: Box) -> MoveOut:
    """As an export, and the sign-ins go along. Their computers set them aside at once, so from now on they
    are used nowhere; the file is there when the state is ``ready``."""
    return moving.out(session, moving.start(session, ctx, box, data))


@router.get("/moves", operation_id="listMoves")
def list_moves(ctx: Starter, session: DB) -> list[MoveOut]:
    """The member's own moves that are not over."""
    return moving.open_ones(session, ctx)


@router.get("/moves/{move_id}", operation_id="getMove")
def get_move(move_id: uuid.UUID, ctx: Starter, session: DB) -> MoveOut:
    return moving.out(session, moving.get(session, ctx, move_id))


@router.post("/moves/{move_id}/file", operation_id="fetchMove", response_class=Response, responses=TPX)
def fetch_move(move_id: uuid.UUID, ctx: Exporter, session: DB) -> Response:
    """The file. With this the sign-ins have left; it can be fetched again until it is too old to use."""
    return _file(moving.fetch(session, ctx, move_id))


@router.post("/moves/{move_id}/arrived", operation_id="finishMove")
def finish_move(move_id: uuid.UUID, ctx: Starter, session: DB) -> MoveOut:
    """It works over there: what was set aside on the old computer is deleted. Cannot be undone."""
    return moving.arrived(session, ctx, move_id)


@router.post("/moves/{move_id}/back", operation_id="takeMoveBack")
def take_move_back(move_id: uuid.UUID, ctx: Starter, session: DB) -> MoveOut:
    """The sign-ins return to where they were: before the file was fetched, or once it is too old."""
    return moving.back(session, ctx, move_id)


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
