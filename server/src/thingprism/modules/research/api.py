import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, AppError, PayloadTooLarge
from thingprism.integrations.web import Outbound
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import (
    ExcerptCreate,
    ExcerptOut,
    LinkCreate,
    NoteCreate,
    SearchIn,
    SearchOut,
    SearchSettingsIn,
    SearchSettingsOut,
    SourceKind,
    SourceOut,
    SourcePage,
    SourceUpdate,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.CONTENT))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["research"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Editor = Annotated[WorkspaceContext, Depends(require_role(Role.EDITOR))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]

UPLOAD_BODY = {
    "required": True,
    "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
}


def outbound(request: Request) -> Outbound:
    return request.app.state.outbound


def secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Net = Annotated[Outbound, Depends(outbound)]
Box = Annotated[SecretBox, Depends(secret_box)]


@router.get("/sources", operation_id="listSources")
def list_sources(
    ctx: Viewer,
    session: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    kind: SourceKind | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SourcePage:
    return service.list_sources(session, ctx, q=q, kind=kind, limit=limit, offset=offset)


@router.post("/sources/links", status_code=201, operation_id="createLinkSource")
def create_link(body: LinkCreate, ctx: Editor, session: DB, net: Net) -> SourceOut:
    """Save a web page as a source. Only public addresses are read. If the page cannot be read, the
    source is still saved, with ``fetch_status=failed``, the reason, and the search summary as content."""
    return service.create_link(session, ctx, body, net)


@router.post("/sources/notes", status_code=201, operation_id="createNoteSource")
def create_note(body: NoteCreate, ctx: Editor, session: DB) -> SourceOut:
    return service.create_note(session, ctx, body)


@router.post(
    "/sources/files",
    status_code=201,
    operation_id="uploadSourceFile",
    openapi_extra={"requestBody": UPLOAD_BODY},
)
async def upload_file(
    request: Request,
    ctx: Editor,
    session: DB,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
) -> SourceOut:
    """Upload a TXT, Markdown, PDF or DOCX file (raw request body, at most 20 MB). Its text is kept."""
    limit = service.MAX_FILE_BYTES
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise PayloadTooLarge("附件不能超过 20 MB")
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise PayloadTooLarge("附件不能超过 20 MB")
        chunks.append(chunk)
    if size == 0:
        raise AppError("文件是空的", code="empty_file")
    return await run_in_threadpool(service.create_file, session, ctx, filename, b"".join(chunks))


@router.get("/sources/{source_id}", operation_id="getSource")
def get_source(source_id: uuid.UUID, ctx: Viewer, session: DB) -> SourceOut:
    return service.get_source(session, ctx, source_id)


@router.patch("/sources/{source_id}", operation_id="updateSource")
def update_source(source_id: uuid.UUID, body: SourceUpdate, ctx: Editor, session: DB) -> SourceOut:
    return service.update_source(session, ctx, source_id, body)


@router.delete("/sources/{source_id}", status_code=204, operation_id="deleteSource")
def delete_source(source_id: uuid.UUID, ctx: Editor, session: DB) -> None:
    service.delete_source(session, ctx, source_id)


@router.post("/sources/{source_id}/refresh", operation_id="refreshSource")
def refresh_source(source_id: uuid.UUID, ctx: Editor, session: DB, net: Net) -> SourceOut:
    """Read a saved page again. On failure the previous text stays; ``fetch_error`` says why."""
    return service.refresh_source(session, ctx, source_id, net)


@router.post("/sources/{source_id}/excerpts", status_code=201, operation_id="createExcerpt")
def create_excerpt(source_id: uuid.UUID, body: ExcerptCreate, ctx: Editor, session: DB) -> ExcerptOut:
    """Cite ``content[start:end]`` of the source. The assistant reads a source's excerpts when it has any."""
    return service.add_excerpt(session, ctx, source_id, body)


@router.delete("/sources/{source_id}/excerpts/{excerpt_id}", status_code=204, operation_id="deleteExcerpt")
def delete_excerpt(source_id: uuid.UUID, excerpt_id: uuid.UUID, ctx: Editor, session: DB) -> None:
    service.delete_excerpt(session, ctx, source_id, excerpt_id)


@router.post("/research/search", operation_id="searchWeb")
def search(body: SearchIn, ctx: Editor, session: DB, box: Box, net: Net) -> SearchOut:
    return service.search(session, ctx, body.query, box, net)


@router.get("/research/settings", operation_id="getSearchSettings")
def get_settings(ctx: Admin, session: DB, box: Box) -> SearchSettingsOut:
    return service.get_search_settings(session, ctx, box)


@router.put("/research/settings", operation_id="putSearchSettings")
def put_settings(body: SearchSettingsIn, ctx: Admin, session: DB, box: Box) -> SearchSettingsOut:
    return service.put_search_settings(session, ctx, body, box)
