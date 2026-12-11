import hashlib
import uuid
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError, PayloadTooLarge, UnsupportedMediaType
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import AssetKind, AssetOut, AssetPage, AssetUpdate

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.CONTENT))],
    prefix="/api/workspaces/{workspace_id}/assets",
    tags=["media"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Editor = Annotated[WorkspaceContext, Depends(require_role(Role.EDITOR))]

UPLOAD_BODY = {
    "required": True,
    "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
}


def blob_store(request: Request) -> LocalBlobStore:
    return request.app.state.blob_store


Store = Annotated[LocalBlobStore, Depends(blob_store)]


@router.post("", status_code=201, operation_id="uploadAsset", openapi_extra={"requestBody": UPLOAD_BODY})
async def upload_asset(
    request: Request,
    ctx: Editor,
    store: Store,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
) -> AssetOut:
    """Upload one file as the raw request body. Images (PNG, JPEG, GIF, WebP) and videos (MP4, MOV, WebM)."""
    settings: Settings = request.app.state.settings
    limit = settings.max_upload_mb * 1024 * 1024
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise PayloadTooLarge(f"文件超过 {settings.max_upload_mb} MB 上限")
    temp = store.new_temp()
    try:
        sha256, size, head = await _receive(request, temp, limit, settings.max_upload_mb)
        media_type = service.sniff_media_type(head)
        if media_type is None:
            raise UnsupportedMediaType("只支持 PNG、JPEG、GIF、WebP 图片和 MP4、MOV、WebM 视频")
        return await run_in_threadpool(
            _register, request, store, ctx, filename, temp, sha256, size, media_type
        )
    finally:
        temp.unlink(missing_ok=True)


async def _receive(request: Request, temp: Path, limit: int, limit_mb: int) -> tuple[str, int, bytes]:
    """Stream the body to ``temp`` while hashing it. An interrupted upload leaves nothing behind."""
    digest = hashlib.sha256()
    size = 0
    head = b""
    async with await anyio.open_file(temp, "wb") as out:
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise PayloadTooLarge(f"文件超过 {limit_mb} MB 上限")
            if len(head) < service.SNIFF_BYTES:
                head += chunk[: service.SNIFF_BYTES - len(head)]
            digest.update(chunk)
            await out.write(chunk)
    if size == 0:
        raise AppError("文件是空的", code="empty_file")
    return digest.hexdigest(), size, head


def _register(
    request: Request,
    store: LocalBlobStore,
    ctx: WorkspaceContext,
    filename: str,
    temp: Path,
    sha256: str,
    size: int,
    media_type: str,
) -> AssetOut:
    with request.app.state.session_factory.begin() as session:
        return service.create_asset(
            session, store, ctx, name=filename, temp=temp, sha256=sha256, size=size, media_type=media_type
        )


@router.get("", operation_id="listAssets")
def list_assets(
    ctx: Viewer,
    session: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    kind: AssetKind | None = None,
    archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AssetPage:
    return service.list_assets(session, ctx, q=q, kind=kind, archived=archived, limit=limit, offset=offset)


@router.get("/{asset_id}", operation_id="getAsset")
def get_asset(asset_id: uuid.UUID, ctx: Viewer, session: DB) -> AssetOut:
    return service.get_asset(session, ctx, asset_id)


@router.patch("/{asset_id}", operation_id="updateAsset")
def update_asset(asset_id: uuid.UUID, body: AssetUpdate, ctx: Editor, session: DB) -> AssetOut:
    return service.update_asset(session, ctx, asset_id, body)


@router.delete("/{asset_id}", status_code=204, operation_id="deleteAsset")
def delete_asset(asset_id: uuid.UUID, ctx: Editor, session: DB, store: Store) -> None:
    service.delete_asset(session, store, ctx, asset_id)


@router.get(
    "/{asset_id}/content",
    operation_id="getAssetContent",
    response_class=FileResponse,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
def asset_content(
    asset_id: uuid.UUID,
    ctx: Viewer,
    session: DB,
    store: Store,
    v: str | None = None,
    download: bool = False,
) -> FileResponse:
    """The file itself. Supports Range requests (video seeking)."""
    path, asset = service.asset_path(session, store, ctx, asset_id)
    cache = (
        "private, max-age=31536000, immutable" if v and asset.sha256.startswith(v) else "private, no-cache"
    )
    return FileResponse(
        path,
        media_type=asset.media_type,
        filename=asset.name,
        content_disposition_type="attachment" if download else "inline",
        headers={
            "Cache-Control": cache,
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
