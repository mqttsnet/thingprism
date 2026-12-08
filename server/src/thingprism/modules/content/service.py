"""Works, documents, drafts and revisions.

Autosave writes the draft, guarded by its ``version`` (optimistic lock): a stale version gets 409
with the current draft, so the client can show both sides. Checkpoints create immutable revisions;
restoring one creates a new revision. Drafts and revisions register the assets they use with media,
which then refuses to delete them (rule R7).
"""

import io
import re
import uuid
import zipfile
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, NotFound
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.identity import service as identity
from thingprism.modules.media import service as media
from thingprism.modules.media.schemas import AssetKind, AssetRef, HolderType
from thingprism.modules.workspace.service import WorkspaceContext

from . import document as docformat
from . import render
from .models import Document, Draft, Revision, Work
from .schemas import (
    DocumentKind,
    DocumentOut,
    DraftIn,
    DraftOut,
    ExportFormat,
    RestoreIn,
    RevisionCreate,
    RevisionOut,
    RevisionReason,
    RevisionResult,
    RevisionSummary,
    WorkCreate,
    WorkDetail,
    WorkPage,
    WorkSummary,
    WorkUpdate,
)

SUMMARY_LENGTH = 120
_UNSAFE_FILENAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}


class DraftConflict(Conflict):
    code = "draft_conflict"


@dataclass(frozen=True, slots=True)
class ExportFile:
    filename: str
    media_type: str
    content: bytes


@dataclass(frozen=True, slots=True)
class _Content:
    title: str
    body: dict[str, Any]
    cover_asset_id: uuid.UUID | None
    assets: list[AssetRef]
    hash: str


# ---------------------------------------------------------------- lookups


def _work(session: Session, ctx: WorkspaceContext, work_id: uuid.UUID) -> Work:
    work = session.get(Work, work_id)
    if work is None or work.workspace_id != ctx.workspace_id:
        raise NotFound("作品不存在", code="work_not_found")
    return work


def _document(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> Document:
    doc = session.get(Document, document_id)
    if doc is None or doc.workspace_id != ctx.workspace_id:
        raise NotFound("文稿不存在", code="document_not_found")
    return doc


def _revision(session: Session, ctx: WorkspaceContext, revision_id: uuid.UUID) -> Revision:
    rev = session.get(Revision, revision_id)
    if rev is None or rev.workspace_id != ctx.workspace_id:
        raise NotFound("修订不存在", code="revision_not_found")
    return rev


def _draft(session: Session, doc: Document, *, refresh: bool = False) -> Draft:
    draft = session.get(Draft, doc.id, populate_existing=refresh)
    if draft is None:  # pragma: no cover - every document is created with its draft
        raise NotFound("文稿不存在", code="document_not_found")
    return draft


def _head(session: Session, document_id: uuid.UUID) -> Revision | None:
    """The current revision: the latest one that is not a conflict copy.

    A conflict copy keeps the side of a conflict the user did not choose. It stays in the history
    but never becomes what the work shows, exports by default or compares the draft against.
    """
    return session.scalars(
        select(Revision)
        .where(Revision.document_id == document_id, Revision.reason != RevisionReason.CONFLICT.value)
        .order_by(Revision.number.desc())
        .limit(1)
    ).first()


def _latest(session: Session, document_id: uuid.UUID) -> Revision | None:
    """The revision with the highest number, conflict copies included."""
    return session.scalars(
        select(Revision).where(Revision.document_id == document_id).order_by(Revision.number.desc()).limit(1)
    ).first()


def _master(session: Session, work_id: uuid.UUID) -> Document:
    return session.scalars(
        select(Document).where(Document.work_id == work_id, Document.kind == DocumentKind.MASTER.value)
    ).one()


# ---------------------------------------------------------------- conversions


def _revision_summary(rev: Revision, names: dict[uuid.UUID, str]) -> RevisionSummary:
    return RevisionSummary(
        id=rev.id,
        document_id=rev.document_id,
        number=rev.number,
        reason=RevisionReason(rev.reason),
        title=rev.title,
        parent_id=rev.parent_id,
        restored_from_id=rev.restored_from_id,
        created_at=rev.created_at,
        created_by_name=names.get(rev.created_by) if rev.created_by else None,
    )


def _draft_out(session: Session, doc: Document, draft: Draft) -> DraftOut:
    head = _head(session, doc.id)
    names = identity.display_names(session, [draft.updated_by])
    return DraftOut(
        document_id=doc.id,
        work_id=doc.work_id,
        version=draft.version,
        title=draft.title,
        body=draft.body,
        cover_asset_id=draft.cover_asset_id,
        schema_version=draft.schema_version,
        base_revision_id=draft.base_revision_id,
        head_revision_id=head.id if head else None,
        saved=head is not None and head.content_hash == draft.content_hash,
        updated_at=draft.updated_at,
        updated_by_name=names.get(draft.updated_by) if draft.updated_by else None,
    )


def _summary(work: Work, master_id: uuid.UUID, revision_count: int) -> WorkSummary:
    return WorkSummary(
        id=work.id,
        title=work.title,
        summary=work.summary,
        cover_asset_id=work.cover_asset_id,
        archived=work.archived_at is not None,
        master_document_id=master_id,
        revision_count=revision_count,
        created_at=work.created_at,
        updated_at=work.updated_at,
    )


def _clean_title(title: str) -> str:
    return " ".join(title.split())[:200]


def _prepare(
    session: Session, workspace_id: uuid.UUID, title: str, body: Any, cover_asset_id: uuid.UUID | None
) -> _Content:
    """Validate a title, body and cover, and resolve the assets they use."""
    title = _clean_title(title)
    body = docformat.normalize(body)
    figures = docformat.asset_ids(body)
    refs = media.resolve_assets(
        session, workspace_id, [*figures, *([cover_asset_id] if cover_asset_id else [])]
    )
    for asset_id in [*figures, *([cover_asset_id] if cover_asset_id else [])]:
        if refs[asset_id].kind != AssetKind.IMAGE:
            raise docformat.InvalidDocument("图片位置只能使用图片素材", details={"asset_id": str(asset_id)})
    return _Content(
        title=title,
        body=body,
        cover_asset_id=cover_asset_id,
        assets=list(refs.values()),
        hash=docformat.content_hash(title, body, cover_asset_id),
    )


# ---------------------------------------------------------------- works


def create_work(session: Session, ctx: WorkspaceContext, data: WorkCreate) -> WorkDetail:
    content = _prepare(session, ctx.workspace_id, data.title, docformat.EMPTY_BODY, None)
    work = Work(workspace_id=ctx.workspace_id, title=content.title, created_by=ctx.user.id)
    session.add(work)
    session.flush()
    doc = Document(workspace_id=ctx.workspace_id, work_id=work.id, kind=DocumentKind.MASTER.value)
    session.add(doc)
    session.flush()
    session.add(
        Draft(
            document_id=doc.id,
            workspace_id=ctx.workspace_id,
            version=1,
            title=content.title,
            body=content.body,
            cover_asset_id=None,
            schema_version=docformat.SCHEMA_VERSION,
            content_hash=content.hash,
            updated_by=ctx.user.id,
        )
    )
    session.flush()
    return get_work(session, ctx, work.id)


def list_works(
    session: Session,
    ctx: WorkspaceContext,
    *,
    q: str | None = None,
    archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> WorkPage:
    revisions = select(func.count(Revision.id)).where(Revision.document_id == Document.id).scalar_subquery()
    query = (
        select(Work, Document.id, revisions)
        .join(Document, (Document.work_id == Work.id) & (Document.kind == DocumentKind.MASTER.value))
        .where(Work.workspace_id == ctx.workspace_id)
        .where(Work.archived_at.is_not(None) if archived else Work.archived_at.is_(None))
    )
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(Work.title.ilike(pattern, escape="\\"), Work.summary.ilike(pattern, escape="\\"))
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.execute(query.order_by(Work.updated_at.desc()).limit(limit).offset(offset)).all()
    return WorkPage(items=[_summary(work, master_id, count) for work, master_id, count in rows], total=total)


def get_work(session: Session, ctx: WorkspaceContext, work_id: uuid.UUID) -> WorkDetail:
    work = _work(session, ctx, work_id)
    docs = session.scalars(
        select(Document).where(Document.work_id == work.id).order_by(Document.created_at)
    ).all()
    out: list[DocumentOut] = []
    master_id = docs[0].id
    revision_count = 0
    for doc in docs:
        draft = _draft(session, doc)
        head = _head(session, doc.id)
        names = identity.display_names(session, [head.created_by] if head else [])
        if doc.kind == DocumentKind.MASTER.value:
            master_id = doc.id
            latest = _latest(session, doc.id)
            revision_count = latest.number if latest else 0
        out.append(
            DocumentOut(
                id=doc.id,
                kind=DocumentKind(doc.kind),
                platform=doc.platform,
                draft_version=draft.version,
                draft_updated_at=draft.updated_at,
                saved=head is not None and head.content_hash == draft.content_hash,
                head_revision=_revision_summary(head, names) if head else None,
            )
        )
    summary = _summary(work, master_id, revision_count)
    return WorkDetail(**summary.model_dump(), documents=out)


def update_work(session: Session, ctx: WorkspaceContext, work_id: uuid.UUID, data: WorkUpdate) -> WorkDetail:
    work = _work(session, ctx, work_id)
    if data.archived is not None:
        work.archived_at = (work.archived_at or utcnow()) if data.archived else None
    session.flush()
    return get_work(session, ctx, work.id)


# ---------------------------------------------------------------- drafts


def get_draft(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> DraftOut:
    doc = _document(session, ctx, document_id)
    return _draft_out(session, doc, _draft(session, doc))


def _write_draft(
    session: Session, ctx: WorkspaceContext, doc: Document, content: _Content, expected_version: int
) -> Draft:
    """Replace the draft if it is still at ``expected_version``; otherwise raise DraftConflict."""
    now = utcnow()
    result = cast(
        CursorResult[Any],
        session.execute(
            update(Draft)
            .where(Draft.document_id == doc.id, Draft.version == expected_version)
            .values(
                version=Draft.version + 1,
                title=content.title,
                body=content.body,
                cover_asset_id=content.cover_asset_id,
                schema_version=docformat.SCHEMA_VERSION,
                content_hash=content.hash,
                updated_at=now,
                updated_by=ctx.user.id,
            )
            .execution_options(synchronize_session=False)
        ),
    )
    draft = _draft(session, doc, refresh=True)
    if result.rowcount != 1:
        raise DraftConflict(
            "这篇文稿已在另一个窗口或由其他成员保存过，请先对照两边的内容",
            details=_draft_out(session, doc, draft).model_dump(mode="json"),
        )
    media.set_references(session, ctx.workspace_id, HolderType.DRAFT, doc.id, content.assets)
    _mirror_to_work(session, doc, content, now)
    return draft


def _mirror_to_work(session: Session, doc: Document, content: _Content, now: datetime) -> None:
    if doc.kind != DocumentKind.MASTER.value:
        return
    work = session.get(Work, doc.work_id)
    if work is None:  # pragma: no cover - documents are deleted with their work
        raise NotFound("作品不存在", code="work_not_found")
    figures = docformat.asset_ids(content.body)
    work.title = content.title
    work.summary = " ".join(docformat.plain_text(content.body).split())[:SUMMARY_LENGTH]
    work.cover_asset_id = content.cover_asset_id or (figures[0] if figures else None)
    work.updated_at = now


def save_draft(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID, data: DraftIn) -> DraftOut:
    doc = _document(session, ctx, document_id)
    content = _prepare(session, ctx.workspace_id, data.title, data.body, data.cover_asset_id)
    draft = _write_draft(session, ctx, doc, content, data.version)
    return _draft_out(session, doc, draft)


# ---------------------------------------------------------------- revisions


def _checkpoint(
    session: Session,
    ctx: WorkspaceContext,
    doc: Document,
    content: _Content,
    reason: RevisionReason,
    restored_from: uuid.UUID | None = None,
) -> tuple[Revision, bool]:
    """Record an immutable revision, unless the content equals the current one.

    A conflict copy is also skipped when it repeats the latest revision (a retried request).
    """
    head = _head(session, doc.id)
    if head is not None and head.content_hash == content.hash:
        return head, False
    latest = _latest(session, doc.id)
    if reason == RevisionReason.CONFLICT and latest is not None and latest.content_hash == content.hash:
        return latest, False
    rev = Revision(
        workspace_id=ctx.workspace_id,
        document_id=doc.id,
        number=latest.number + 1 if latest else 1,
        parent_id=head.id if head else None,
        restored_from_id=restored_from,
        reason=reason.value,
        title=content.title,
        body=content.body,
        cover_asset_id=content.cover_asset_id,
        schema_version=docformat.SCHEMA_VERSION,
        content_hash=content.hash,
        created_by=ctx.user.id,
    )
    try:
        with session.begin_nested():
            session.add(rev)
    except IntegrityError:
        raise Conflict("另一个保存正在进行，请重试", code="revision_conflict") from None
    media.set_references(session, ctx.workspace_id, HolderType.REVISION, rev.id, content.assets)
    return rev, True


def _result(
    session: Session, doc: Document, rev: Revision, created: bool, draft: Draft | None
) -> RevisionResult:
    if draft is not None:
        draft.base_revision_id = rev.id
        session.flush()
    names = identity.display_names(session, [rev.created_by])
    return RevisionResult(
        revision=_revision_summary(rev, names),
        created=created,
        draft=_draft_out(session, doc, draft) if draft is not None else None,
    )


def create_revision(
    session: Session, ctx: WorkspaceContext, document_id: uuid.UUID, data: RevisionCreate
) -> RevisionResult:
    doc = _document(session, ctx, document_id)
    content = _prepare(session, ctx.workspace_id, data.title, data.body, data.cover_asset_id)
    draft = None
    if data.draft_version is not None:
        draft = _write_draft(session, ctx, doc, content, data.draft_version)
    rev, created = _checkpoint(session, ctx, doc, content, RevisionReason(data.reason))
    return _result(session, doc, rev, created, draft)


def restore_revision(
    session: Session, ctx: WorkspaceContext, revision_id: uuid.UUID, data: RestoreIn
) -> RevisionResult:
    """Make an older revision current again: the draft gets its content and a new revision records it."""
    source = _revision(session, ctx, revision_id)
    doc = _document(session, ctx, source.document_id)
    content = _prepare(session, ctx.workspace_id, source.title, source.body, source.cover_asset_id)
    draft = _write_draft(session, ctx, doc, content, data.draft_version)
    rev, created = _checkpoint(session, ctx, doc, content, RevisionReason.RESTORE, restored_from=source.id)
    return _result(session, doc, rev, created, draft)


def list_revisions(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> list[RevisionSummary]:
    doc = _document(session, ctx, document_id)
    revisions = session.scalars(
        select(Revision).where(Revision.document_id == doc.id).order_by(Revision.number.desc()).limit(500)
    ).all()
    names = identity.display_names(session, [r.created_by for r in revisions])
    return [_revision_summary(r, names) for r in revisions]


def get_revision(session: Session, ctx: WorkspaceContext, revision_id: uuid.UUID) -> RevisionOut:
    rev = _revision(session, ctx, revision_id)
    names = identity.display_names(session, [rev.created_by])
    return RevisionOut(
        **_revision_summary(rev, names).model_dump(),
        body=rev.body,
        cover_asset_id=rev.cover_asset_id,
        schema_version=rev.schema_version,
    )


# ---------------------------------------------------------------- export


def export_revision(
    session: Session, store: LocalBlobStore, ctx: WorkspaceContext, revision_id: uuid.UUID, fmt: ExportFormat
) -> ExportFile:
    """Plain text, or a zip with ``index.html`` / ``<title>.md`` and the images under ``assets/``."""
    rev = _revision(session, ctx, revision_id)
    stem = f"{_safe_name(rev.title, 80) or '未命名作品'}-v{rev.number}"
    if fmt == ExportFormat.TEXT:
        return ExportFile(
            f"{stem}.txt", "text/plain; charset=utf-8", render.to_text(rev.title, rev.body).encode()
        )

    ordered: list[uuid.UUID] = []
    for asset_id in [*docformat.asset_ids(rev.body), *([rev.cover_asset_id] if rev.cover_asset_id else [])]:
        if asset_id not in ordered:
            ordered.append(asset_id)
    refs = media.resolve_assets(session, ctx.workspace_id, ordered)
    files: dict[uuid.UUID, str] = {}
    for index, asset_id in enumerate(ordered, start=1):
        ref = refs[asset_id]
        name = _safe_name(ref.name.rsplit(".", 1)[0], 40) or "image"
        files[asset_id] = f"assets/{index:02d}-{name}{_EXTENSIONS.get(ref.media_type, '')}"

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        if fmt == ExportFormat.HTML:
            cover = files.get(rev.cover_asset_id) if rev.cover_asset_id else None
            archive.writestr("index.html", render.to_html(rev.title, rev.body, files, cover))
        else:
            archive.writestr(f"{stem}.md", render.to_markdown(rev.title, rev.body, files))
        for asset_id, path in files.items():
            archive.write(
                media.blob_path(store, refs[asset_id].sha256), path, compress_type=zipfile.ZIP_STORED
            )
    return ExportFile(f"{stem}.zip", "application/zip", buffer.getvalue())


# ---------------------------------------------------------------- for other modules


def normalize_fragment(nodes: list[Any]) -> list[dict[str, Any]]:
    """Validate block nodes as document content (raises ``InvalidDocument``)."""
    return docformat.normalize({"type": "doc", "content": nodes})["content"]


def plain_text(body: dict[str, Any]) -> str:
    return docformat.plain_text(body)


def _safe_name(value: str, limit: int) -> str:
    return _UNSAFE_FILENAME.sub("_", " ".join(value.split())).strip(" ._")[:limit]


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
