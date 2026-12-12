import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, Conflict
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.publishing import service as publishing
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import (
    DraftIn,
    DraftOut,
    ExportFormat,
    RestoreIn,
    RevisionCreate,
    RevisionOut,
    RevisionResult,
    RevisionSummary,
    UpstreamCompare,
    VariantCreate,
    VariantPage,
    VariantSync,
    WorkCreate,
    WorkDetail,
    WorkPage,
    WorkUpdate,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.CONTENT))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["content"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Editor = Annotated[WorkspaceContext, Depends(require_role(Role.EDITOR))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


def blob_store(request: Request) -> LocalBlobStore:
    return request.app.state.blob_store


@router.get("/works", operation_id="listWorks")
def list_works(
    ctx: Viewer,
    session: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WorkPage:
    return service.list_works(session, ctx, q=q, archived=archived, limit=limit, offset=offset)


@router.post("/works", status_code=201, operation_id="createWork")
def create_work(body: WorkCreate, ctx: Editor, session: DB) -> WorkDetail:
    return service.create_work(session, ctx, body)


@router.get("/works/{work_id}", operation_id="getWork")
def get_work(work_id: uuid.UUID, ctx: Viewer, session: DB) -> WorkDetail:
    return service.get_work(session, ctx, work_id)


@router.patch("/works/{work_id}", operation_id="updateWork")
def update_work(work_id: uuid.UUID, body: WorkUpdate, ctx: Editor, session: DB) -> WorkDetail:
    return service.update_work(session, ctx, work_id, body)


@router.post("/works/{work_id}/ai-label/clear", operation_id="clearWorkAiLabel")
def clear_ai_label(work_id: uuid.UUID, ctx: Admin, session: DB) -> WorkDetail:
    """Remove the 含 AI 生成内容 label (admins only; recorded in the audit log)."""
    return service.clear_ai_label(session, ctx, work_id)


@router.post("/works/{work_id}/variants", operation_id="createVariants")
def create_variants(work_id: uuid.UUID, body: VariantCreate, ctx: Editor, session: DB) -> WorkDetail:
    """Make platform versions from the master as it is now (unsaved master edits are recorded first)."""
    return service.create_variants(session, ctx, work_id, body)


@router.get("/variants", operation_id="listVariants")
def list_variants(
    ctx: Viewer,
    session: DB,
    platform: Annotated[str | None, Query(max_length=32)] = None,
    attention: bool = False,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VariantPage:
    """Platform versions across works. ``attention``: the master moved on, or the platform would refuse it."""
    return service.list_variants(
        session, ctx, platform=platform, attention=attention, q=q, limit=limit, offset=offset
    )


@router.delete("/documents/{document_id}", status_code=204, operation_id="deleteVariant")
def delete_variant(document_id: uuid.UUID, ctx: Editor, session: DB) -> None:
    """Delete a platform version with its history. The master cannot be deleted this way.

    A version with publications still to finish is kept until they are cancelled or done: each
    publishes its own snapshot and would go out anyway. Finished publications keep their record.
    """
    unfinished = publishing.unfinished_for_document(session, ctx, document_id)
    if unfinished:
        raise Conflict(
            f"这份平台稿还有 {unfinished} 条发布没有完成（定时、排队、发布中或待确认），"
            "删除后它们照样会发出。先在「发布」里取消或处理完，再删除。",
            code="variant_has_unfinished_publications",
            details={"unfinished": unfinished},
        )
    service.delete_variant(session, ctx, document_id)


@router.get("/documents/{document_id}/upstream", operation_id="getUpstream")
def get_upstream(document_id: uuid.UUID, ctx: Viewer, session: DB) -> UpstreamCompare:
    """A platform version against its master: what the master changed and what updating would give."""
    return service.get_upstream(session, ctx, document_id)


@router.post("/documents/{document_id}/sync", operation_id="syncVariant")
def sync_variant(document_id: uuid.UUID, body: VariantSync, ctx: Editor, session: DB) -> DraftOut:
    """Take the master's update (``update``) or keep this version as it is (``keep``)."""
    return service.sync_variant(session, ctx, document_id, body)


@router.get("/documents/{document_id}/draft", operation_id="getDraft")
def get_draft(document_id: uuid.UUID, ctx: Viewer, session: DB) -> DraftOut:
    return service.get_draft(session, ctx, document_id)


@router.put("/documents/{document_id}/draft", operation_id="saveDraft")
def save_draft(document_id: uuid.UUID, body: DraftIn, ctx: Editor, session: DB) -> DraftOut:
    """Autosave. A stale ``version`` gets 409 ``draft_conflict`` with the current draft in ``details``."""
    return service.save_draft(session, ctx, document_id, body)


@router.get("/documents/{document_id}/revisions", operation_id="listRevisions")
def list_revisions(document_id: uuid.UUID, ctx: Viewer, session: DB) -> list[RevisionSummary]:
    return service.list_revisions(session, ctx, document_id)


@router.post("/documents/{document_id}/revisions", operation_id="createRevision")
def create_revision(document_id: uuid.UUID, body: RevisionCreate, ctx: Editor, session: DB) -> RevisionResult:
    """Record a checkpoint. With ``draft_version`` the draft is saved in the same step."""
    return service.create_revision(session, ctx, document_id, body)


@router.get("/revisions/{revision_id}", operation_id="getRevision")
def get_revision(revision_id: uuid.UUID, ctx: Viewer, session: DB) -> RevisionOut:
    return service.get_revision(session, ctx, revision_id)


@router.post("/revisions/{revision_id}/restore", operation_id="restoreRevision")
def restore_revision(revision_id: uuid.UUID, body: RestoreIn, ctx: Editor, session: DB) -> RevisionResult:
    return service.restore_revision(session, ctx, revision_id, body)


@router.get(
    "/revisions/{revision_id}/export",
    operation_id="exportRevision",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}, "text/plain": {}}}},
)
def export_revision(
    revision_id: uuid.UUID,
    ctx: Viewer,
    session: DB,
    store: Annotated[LocalBlobStore, Depends(blob_store)],
    format: ExportFormat = ExportFormat.HTML,
) -> Response:
    """Download a saved revision. ``html`` and ``markdown`` are zips with the images; ``text`` is .txt;
    ``package`` is the post text with its pictures numbered in order (for publishing by hand)."""
    export = service.export_revision(session, store, ctx, revision_id, format)
    ascii_name = export.filename.encode("ascii", "replace").decode().replace("?", "_").replace('"', "_")
    disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(export.filename)}"
    return Response(
        export.content, media_type=export.media_type, headers={"Content-Disposition": disposition}
    )
