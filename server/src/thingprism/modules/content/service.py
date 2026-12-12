"""Works, documents, drafts and revisions.

Autosave writes the draft, guarded by its ``version`` (optimistic lock): a stale version gets 409
with the current draft, so the client can show both sides. Checkpoints create immutable revisions;
restoring one creates a new revision. Drafts and revisions register the assets they use with media,
which then refuses to delete them (rule R7).

Platform versions (variants) are documents of the same work. Each records the master revision it
was made from; when the master moves on the version reports it, and only the user decides whether
to take the master's new text (``sync_variant``). Manual edits are never overwritten silently.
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
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.media import service as media
from thingprism.modules.media.schemas import AssetKind, AssetRef, HolderType
from thingprism.modules.platforms import service as platforms
from thingprism.modules.platforms.schemas import Issue, IssueLevel
from thingprism.modules.workspace.service import WorkspaceContext

from . import document as docformat
from . import render, variants
from .models import Document, Draft, Revision, Work
from .schemas import (
    DocumentKind,
    DocumentOut,
    DraftIn,
    DraftOut,
    ExportFormat,
    Fields,
    PostContent,
    Publication,
    RestoreIn,
    RevisionCreate,
    RevisionOut,
    RevisionReason,
    RevisionResult,
    RevisionSummary,
    SyncAction,
    Upstream,
    UpstreamCompare,
    VariantCreate,
    VariantPage,
    VariantReview,
    VariantSummary,
    VariantSync,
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


class NotAVariant(Conflict):
    code = "not_a_variant"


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
    fields: dict[str, Any]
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


def _issues(
    doc: Document,
    title: str,
    body: dict[str, Any],
    cover: uuid.UUID | None,
    fields: dict[str, Any],
    *,
    ai: bool,
) -> list[Issue]:
    if doc.kind != DocumentKind.VARIANT.value or not doc.platform or not platforms.is_known(doc.platform):
        return []
    post = platforms.Post(
        title=title,
        text=variants.post_text(body),
        images=len(variants.figures(body)),
        cover=bool(cover),
        fields=fields,
        ai=ai,
    )
    return platforms.check(doc.platform, post)


def _upstream(session: Session, doc: Document, draft: Draft) -> Upstream | None:
    if doc.kind != DocumentKind.VARIANT.value:
        return None
    master = _master(session, doc.work_id)
    head = _head(session, master.id)
    derived = session.get(Revision, doc.derived_from_revision_id) if doc.derived_from_revision_id else None
    return Upstream(
        master_document_id=master.id,
        derived_from_revision_id=derived.id if derived else None,
        derived_from_number=derived.number if derived else None,
        master_head_revision_id=head.id if head else None,
        master_head_number=head.number if head else None,
        behind=head is not None and head.id != doc.derived_from_revision_id,
        edited=draft.content_hash != doc.synced_hash,
    )


def _draft_out(session: Session, doc: Document, draft: Draft) -> DraftOut:
    head = _head(session, doc.id)
    names = identity.display_names(session, [draft.updated_by])
    ai = session.get_one(Work, doc.work_id).ai_generated
    return DraftOut(
        document_id=doc.id,
        work_id=doc.work_id,
        kind=DocumentKind(doc.kind),
        platform=doc.platform,
        version=draft.version,
        title=draft.title,
        body=draft.body,
        cover_asset_id=draft.cover_asset_id,
        fields=draft.fields or {},
        schema_version=draft.schema_version,
        base_revision_id=draft.base_revision_id,
        head_revision_id=head.id if head else None,
        saved=head is not None and head.content_hash == draft.content_hash,
        updated_at=draft.updated_at,
        updated_by_name=names.get(draft.updated_by) if draft.updated_by else None,
        issues=_issues(doc, draft.title, draft.body, draft.cover_asset_id, draft.fields or {}, ai=ai),
        upstream=_upstream(session, doc, draft),
        ai_generated=ai,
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
        ai_generated=work.ai_generated,
    )


def _clean_title(title: str) -> str:
    return " ".join(title.split())[:200]


def _prepare(
    session: Session,
    workspace_id: uuid.UUID,
    title: str,
    body: Any,
    cover_asset_id: uuid.UUID | None,
    *,
    platform: str | None = None,
    fields: Any = None,
) -> _Content:
    """Validate a title, body, cover and (platform versions) platform fields; resolve the assets used."""
    title = _clean_title(title)
    body = docformat.normalize(body)
    clean_fields = platforms.normalize_fields(platform, fields) if platform else {}
    images = [*docformat.asset_ids(body), *([cover_asset_id] if cover_asset_id else [])]
    video = platforms.video_asset_id(clean_fields) if platform else None
    refs = media.resolve_assets(session, workspace_id, [*images, *([video] if video else [])])
    for asset_id in images:
        if refs[asset_id].kind != AssetKind.IMAGE:
            raise docformat.InvalidDocument("图片位置只能使用图片素材", details={"asset_id": str(asset_id)})
    if video and refs[video].kind != AssetKind.VIDEO:
        raise docformat.InvalidDocument("视频位置只能使用视频素材", details={"asset_id": str(video)})
    return _Content(
        title=title,
        body=body,
        cover_asset_id=cover_asset_id,
        fields=clean_fields,
        assets=list(refs.values()),
        hash=docformat.content_hash(title, body, cover_asset_id, clean_fields),
    )


def _prepare_for(
    session: Session, doc: Document, title: str, body: Any, cover: uuid.UUID | None, fields: Any
) -> _Content:
    if doc.kind == DocumentKind.VARIANT.value:
        return _prepare(session, doc.workspace_id, title, body, cover, platform=doc.platform, fields=fields)
    return _prepare(session, doc.workspace_id, title, body, cover)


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
    docs = sorted(
        session.scalars(
            select(Document).where(Document.work_id == work.id).order_by(Document.created_at)
        ).all(),
        key=lambda d: d.kind != DocumentKind.MASTER.value,
    )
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
        issues = _issues(
            doc, draft.title, draft.body, draft.cover_asset_id, draft.fields or {}, ai=work.ai_generated
        )
        out.append(
            DocumentOut(
                id=doc.id,
                kind=DocumentKind(doc.kind),
                platform=doc.platform,
                title=draft.title,
                format=(draft.fields or {}).get("format"),
                cover_asset_id=draft.cover_asset_id,
                draft_version=draft.version,
                draft_updated_at=draft.updated_at,
                saved=head is not None and head.content_hash == draft.content_hash,
                head_revision=_revision_summary(head, names) if head else None,
                errors=sum(i.level == IssueLevel.ERROR for i in issues),
                warnings=sum(i.level == IssueLevel.WARNING for i in issues),
                upstream=_upstream(session, doc, draft),
            )
        )
    summary = _summary(work, master_id, revision_count)
    return WorkDetail(**summary.model_dump(), documents=out)


def clear_ai_label(session: Session, ctx: WorkspaceContext, work_id: uuid.UUID) -> WorkDetail:
    """An admin says the work has no AI-generated content after all. Recorded in the audit log;
    accepting another AI suggestion labels the work again."""
    work = _work(session, ctx, work_id)
    if work.ai_generated:
        work.ai_cleared_at = utcnow()
        work.ai_cleared_by = ctx.user.id
        audit.record(
            session,
            ctx,
            "content.ai_label_cleared",
            target_type="work",
            target_id=work.id,
            target_label=work.title,
            details={"ai_generated_at": work.ai_generated_at.isoformat() if work.ai_generated_at else None},
        )
        session.flush()
    return get_work(session, ctx, work.id)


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
                fields=content.fields,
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
    content = _prepare_for(session, doc, data.title, data.body, data.cover_asset_id, data.fields)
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
        fields=content.fields,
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
    if reason == RevisionReason.AI_ACCEPT:
        session.get_one(Work, doc.work_id).ai_generated_at = rev.created_at or utcnow()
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
    content = _prepare_for(session, doc, data.title, data.body, data.cover_asset_id, data.fields)
    draft = None
    if data.draft_version is not None:
        draft = _write_draft(session, ctx, doc, content, data.draft_version)
    rev, created = _checkpoint(session, ctx, doc, content, RevisionReason(data.reason))
    return _result(session, doc, rev, created, draft)


def import_document(
    session: Session,
    ctx: WorkspaceContext,
    document_id: uuid.UUID,
    *,
    title: str,
    body: Any,
    cover_asset_id: uuid.UUID | None = None,
    fields: Fields | None = None,
) -> RevisionResult:
    """Set a document's content brought in from another system and record it as a revision."""
    doc = _document(session, ctx, document_id)
    content = _prepare_for(session, doc, title, body, cover_asset_id, fields or {})
    draft = _write_draft(session, ctx, doc, content, _draft(session, doc).version)
    rev, created = _checkpoint(session, ctx, doc, content, RevisionReason.IMPORT)
    return _result(session, doc, rev, created, draft)


def restore_revision(
    session: Session, ctx: WorkspaceContext, revision_id: uuid.UUID, data: RestoreIn
) -> RevisionResult:
    """Make an older revision current again: the draft gets its content and a new revision records it."""
    source = _revision(session, ctx, revision_id)
    doc = _document(session, ctx, source.document_id)
    content = _prepare_for(session, doc, source.title, source.body, source.cover_asset_id, source.fields)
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
        fields=rev.fields or {},
        schema_version=rev.schema_version,
    )


# ---------------------------------------------------------------- platform versions


def _variant(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> Document:
    doc = _document(session, ctx, document_id)
    if doc.kind != DocumentKind.VARIANT.value or not doc.platform:
        raise NotAVariant("这不是平台稿", code="not_a_variant")
    return doc


def _new_variant(
    session: Session, ctx: WorkspaceContext, work: Work, base: Revision, platform: str
) -> Document:
    content = _prepare(
        session,
        ctx.workspace_id,
        base.title,
        variants.from_master(base.body),
        base.cover_asset_id,
        platform=platform,
        fields=platforms.default_fields(platform, ai=work.ai_generated),
    )
    doc = Document(
        workspace_id=ctx.workspace_id,
        work_id=work.id,
        kind=DocumentKind.VARIANT.value,
        platform=platform,
        derived_from_revision_id=base.id,
        synced_hash=content.hash,
    )
    try:
        with session.begin_nested():
            session.add(doc)
    except IntegrityError:
        raise Conflict(
            f"这篇作品已经有{platforms.platform_name(platform)}平台稿", code="variant_exists"
        ) from None
    draft = Draft(
        document_id=doc.id,
        workspace_id=ctx.workspace_id,
        version=1,
        title=content.title,
        body=content.body,
        cover_asset_id=content.cover_asset_id,
        fields=content.fields,
        schema_version=docformat.SCHEMA_VERSION,
        content_hash=content.hash,
        updated_by=ctx.user.id,
    )
    session.add(draft)
    session.flush()
    media.set_references(session, ctx.workspace_id, HolderType.DRAFT, doc.id, content.assets)
    rev, _ = _checkpoint(session, ctx, doc, content, RevisionReason.DERIVE)
    draft.base_revision_id = rev.id
    session.flush()
    return doc


def _master_checkpoint(session: Session, ctx: WorkspaceContext, work: Work) -> Revision:
    """The master's current content as a revision (recorded now if the draft has unsaved changes)."""
    master = _master(session, work.id)
    draft = _draft(session, master)
    content = _prepare(session, ctx.workspace_id, draft.title, draft.body, draft.cover_asset_id)
    rev, _ = _checkpoint(session, ctx, master, content, RevisionReason.CHECKPOINT)
    draft.base_revision_id = rev.id
    session.flush()
    return rev


def create_variants(
    session: Session, ctx: WorkspaceContext, work_id: uuid.UUID, data: VariantCreate
) -> WorkDetail:
    """Make platform versions from the master as it is now. Platforms that already have one are skipped."""
    work = _work(session, ctx, work_id)
    wanted = list(dict.fromkeys(data.platforms))
    for platform in wanted:
        platforms.platform(platform)
    existing = set(
        session.scalars(
            select(Document.platform).where(
                Document.work_id == work.id, Document.kind == DocumentKind.VARIANT.value
            )
        ).all()
    )
    todo = [p for p in wanted if p not in existing]
    if todo:
        base = _master_checkpoint(session, ctx, work)
        for platform in todo:
            _new_variant(session, ctx, work, base, platform)
        work.updated_at = utcnow()
        session.flush()
    return get_work(session, ctx, work.id)


def delete_variant(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> None:
    doc = _variant(session, ctx, document_id)
    for revision_id in session.scalars(select(Revision.id).where(Revision.document_id == doc.id)).all():
        media.set_references(session, ctx.workspace_id, HolderType.REVISION, revision_id, [])
    media.set_references(session, ctx.workspace_id, HolderType.DRAFT, doc.id, [])
    session.delete(doc)
    session.flush()


def _post(title: str, body: dict[str, Any], cover: uuid.UUID | None, *, master: bool) -> PostContent:
    source = variants.from_master(body) if master else body
    return PostContent(
        title=title, text=variants.post_text(source), images=variants.image_ids(source), cover_asset_id=cover
    )


def _proposed(
    draft: Draft, before: Revision | None, now: Revision
) -> tuple[str, dict[str, Any], uuid.UUID | None]:
    """The version after taking the master's update: its new text and pictures; a title or cover
    changed in this version since it was made is kept."""
    title = draft.title if before is None or draft.title != before.title else now.title
    cover = (
        draft.cover_asset_id
        if before is None or draft.cover_asset_id != before.cover_asset_id
        else now.cover_asset_id
    )
    return title, variants.from_master(now.body), cover


def _master_now(session: Session, doc: Document) -> Revision:
    head = _head(session, _master(session, doc.work_id).id)
    if head is None:  # pragma: no cover - making a version records the master first
        raise NotFound("母稿还没有保存过", code="master_not_saved")
    return head


def get_upstream(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> UpstreamCompare:
    doc = _variant(session, ctx, document_id)
    draft = _draft(session, doc)
    now = _master_now(session, doc)
    before = session.get(Revision, doc.derived_from_revision_id) if doc.derived_from_revision_id else None
    title, body, cover = _proposed(draft, before, now)
    upstream = _upstream(session, doc, draft)
    if upstream is None:  # pragma: no cover - _variant() only returns platform versions
        raise NotAVariant("这不是平台稿")
    return UpstreamCompare(
        upstream=upstream,
        master_before=_post(before.title, before.body, before.cover_asset_id, master=True)
        if before
        else None,
        master_now=_post(now.title, now.body, now.cover_asset_id, master=True),
        current=_post(draft.title, draft.body, draft.cover_asset_id, master=False),
        proposed=_post(title, body, cover, master=False),
    )


def sync_variant(
    session: Session, ctx: WorkspaceContext, document_id: uuid.UUID, data: VariantSync
) -> DraftOut:
    """Take the master's update into a platform version, or keep the version as it is.

    Updating records the version as it was first, then the updated content (reason ``sync``), so
    the history can bring back either one.
    """
    doc = _variant(session, ctx, document_id)
    draft = _draft(session, doc)
    if draft.version != data.draft_version:
        raise DraftConflict(
            "这篇平台稿刚在别处被修改过，请重新对照后再更新",
            details=_draft_out(session, doc, draft).model_dump(mode="json"),
        )
    now = _master_now(session, doc)
    if data.action == SyncAction.UPDATE:
        before = session.get(Revision, doc.derived_from_revision_id) if doc.derived_from_revision_id else None
        current = _prepare_for(session, doc, draft.title, draft.body, draft.cover_asset_id, draft.fields)
        _checkpoint(session, ctx, doc, current, RevisionReason.CHECKPOINT)
        title, body, cover = _proposed(draft, before, now)
        content = _prepare_for(session, doc, title, body, cover, draft.fields)
        draft = _write_draft(session, ctx, doc, content, data.draft_version)
        rev, _ = _checkpoint(session, ctx, doc, content, RevisionReason.SYNC)
        draft.base_revision_id = rev.id
    doc.derived_from_revision_id = now.id
    doc.synced_hash = draft.content_hash
    session.flush()
    return _draft_out(session, doc, draft)


def list_variants(
    session: Session,
    ctx: WorkspaceContext,
    *,
    platform: str | None = None,
    attention: bool = False,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> VariantPage:
    """Platform versions of works that are not archived, most recently edited first.

    ``attention``: only versions that need a look (the master moved on, or the platform would refuse them).
    """
    query = (
        select(Document, Draft, Work)
        .join(Draft, Draft.document_id == Document.id)
        .join(Work, Work.id == Document.work_id)
        .where(
            Document.workspace_id == ctx.workspace_id,
            Document.kind == DocumentKind.VARIANT.value,
            Work.archived_at.is_(None),
        )
    )
    if platform:
        query = query.where(Document.platform == platform)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(Draft.title.ilike(pattern, escape="\\"), Work.title.ilike(pattern, escape="\\"))
        )
    rows = session.execute(query.order_by(Draft.updated_at.desc()).limit(1000)).all()
    items: list[VariantSummary] = []
    for doc, draft, work in rows:
        issues = _issues(
            doc, draft.title, draft.body, draft.cover_asset_id, draft.fields or {}, ai=work.ai_generated
        )
        upstream = _upstream(session, doc, draft)
        errors = sum(i.level == IssueLevel.ERROR for i in issues)
        behind = bool(upstream and upstream.behind)
        if attention and not (errors or behind):
            continue
        head = _head(session, doc.id)
        text = variants.post_text(draft.body)
        items.append(
            VariantSummary(
                document_id=doc.id,
                work_id=work.id,
                work_title=work.title,
                platform=doc.platform or "",
                format=(draft.fields or {}).get("format", ""),
                title=draft.title,
                excerpt=" ".join(text.split())[:SUMMARY_LENGTH],
                cover_asset_id=draft.cover_asset_id or next(iter(variants.image_ids(draft.body)), None),
                images=len(variants.figures(draft.body)),
                errors=errors,
                warnings=sum(i.level == IssueLevel.WARNING for i in issues),
                behind=behind,
                saved=head is not None and head.content_hash == draft.content_hash,
                updated_at=draft.updated_at,
            )
        )
    return VariantPage(items=items[offset : offset + limit], total=len(items))


def variant_review(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> VariantReview:
    doc = _variant(session, ctx, document_id)
    draft = _draft(session, doc)
    work = session.get_one(Work, doc.work_id)
    fields = draft.fields or {}
    upstream = _upstream(session, doc, draft)
    head = _head(session, doc.id)
    return VariantReview(
        document_id=doc.id,
        work_id=work.id,
        work_title=work.title,
        platform=doc.platform or "",
        format=str(fields.get("format") or ""),
        title=draft.title,
        text=variants.post_text(draft.body),
        tags=list(fields.get("tags") or []),
        images=len(variants.figures(draft.body)),
        issues=_issues(doc, draft.title, draft.body, draft.cover_asset_id, fields, ai=work.ai_generated),
        behind=bool(upstream and upstream.behind),
        saved=head is not None and head.content_hash == draft.content_hash,
        ai_generated=work.ai_generated,
    )


# ---------------------------------------------------------------- export


def export_revision(
    session: Session, store: LocalBlobStore, ctx: WorkspaceContext, revision_id: uuid.UUID, fmt: ExportFormat
) -> ExportFile:
    """Plain text, or a zip with ``index.html`` / ``<title>.md`` and the images under ``assets/``."""
    rev = _revision(session, ctx, revision_id)
    doc = _document(session, ctx, rev.document_id)
    variant = doc.kind == DocumentKind.VARIANT.value and doc.platform
    label = f"-{platforms.platform_name(doc.platform)}" if variant else ""
    stem = f"{_safe_name(rev.title, 80) or '未命名作品'}{label}-v{rev.number}"
    if fmt == ExportFormat.TEXT:
        text = (
            render.to_post(rev.title, rev.body, rev.fields or {})
            if variant
            else render.to_text(rev.title, rev.body)
        )
        return ExportFile(f"{stem}.txt", "text/plain; charset=utf-8", text.encode())
    if fmt == ExportFormat.PACKAGE:
        return _package(session, store, ctx, rev, stem)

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


def _package(
    session: Session, store: LocalBlobStore, ctx: WorkspaceContext, rev: Revision, stem: str
) -> ExportFile:
    """The post as it would be published: ``文案.txt``, the numbered pictures, the cover and the video."""
    pictures = variants.image_ids(rev.body)
    video = platforms.video_asset_id(rev.fields or {})
    wanted = [*pictures, *([rev.cover_asset_id] if rev.cover_asset_id else []), *([video] if video else [])]
    refs = media.resolve_assets(session, ctx.workspace_id, list(dict.fromkeys(wanted)))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("文案.txt", render.to_post(rev.title, rev.body, rev.fields or {}))
        entries = [(f"图片/{n:02d}", asset_id) for n, asset_id in enumerate(pictures, start=1)]
        if rev.cover_asset_id:
            entries.append(("封面", rev.cover_asset_id))
        if video:
            entries.append(("视频", video))
        for name, asset_id in entries:
            ref = refs[asset_id]
            suffix = (
                "." + ref.name.rsplit(".", 1)[1].lower()
                if "." in ref.name
                else _EXTENSIONS.get(ref.media_type, "")
            )
            archive.write(
                media.blob_path(store, ref.sha256), f"{name}{suffix}", compress_type=zipfile.ZIP_STORED
            )
    return ExportFile(f"{stem}.zip", "application/zip", buffer.getvalue())


# ---------------------------------------------------------------- for other modules


def draft_hashes(
    session: Session, ctx: WorkspaceContext, document_ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """The content hash of each platform version's draft (what would be published now)."""
    out: dict[uuid.UUID, str] = {}
    for document_id in document_ids:
        doc = _variant(session, ctx, document_id)
        out[document_id] = _draft(session, doc).content_hash
    return out


def publication(session: Session, ctx: WorkspaceContext, document_id: uuid.UUID) -> Publication:
    """A platform version as it goes out. Its current content is recorded as a revision first
    (unless it already is one), so a publication always points at immutable content."""
    doc = _variant(session, ctx, document_id)
    draft = _draft(session, doc)
    content = _prepare_for(session, doc, draft.title, draft.body, draft.cover_asset_id, draft.fields)
    rev, _ = _checkpoint(session, ctx, doc, content, RevisionReason.PUBLISH)
    if draft.base_revision_id != rev.id:
        draft.base_revision_id = rev.id
        session.flush()
    work = session.get_one(Work, doc.work_id)
    fields = rev.fields or {}
    refs = {ref.id: ref for ref in content.assets}
    video = platforms.video_asset_id(fields)
    return Publication(
        document_id=doc.id,
        work_id=work.id,
        work_title=work.title,
        platform=doc.platform or "",
        revision_id=rev.id,
        revision_number=rev.number,
        title=rev.title,
        text=variants.post_text(rev.body),
        tags=list(fields.get("tags") or []),
        format=str(fields.get("format") or ""),
        cover=refs[rev.cover_asset_id] if rev.cover_asset_id else None,
        images=[refs[asset_id] for asset_id in variants.image_ids(rev.body)],
        video=refs[video] if video else None,
        fields=fields,
        issues=_issues(doc, rev.title, rev.body, rev.cover_asset_id, fields, ai=work.ai_generated),
        ai_generated=work.ai_generated,
    )


def normalize_fragment(nodes: list[Any]) -> list[dict[str, Any]]:
    """Validate block nodes as document content (raises ``InvalidDocument``)."""
    return docformat.normalize({"type": "doc", "content": nodes})["content"]


def plain_text(body: dict[str, Any]) -> str:
    return docformat.plain_text(body)


def post_text(body: dict[str, Any]) -> str:
    """The text of a platform version, line by line, without its pictures."""
    return variants.post_text(body)


def _safe_name(value: str, limit: int) -> str:
    return _UNSAFE_FILENAME.sub("_", " ".join(value.split())).strip(" ._")[:limit]


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
