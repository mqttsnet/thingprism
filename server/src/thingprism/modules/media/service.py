"""Blobs, assets and asset references.

Other modules reference assets through ``resolve_assets`` and ``set_references``, and read files
through ``asset_path``. An asset that any draft or revision references cannot be deleted (rule R7);
a blob is removed only when no asset and no reference uses it any more.
"""

import re
import uuid
from collections.abc import Collection
from pathlib import Path, PurePosixPath

from sqlalchemy import delete, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Asset, AssetReference, Blob
from .schemas import AssetKind, AssetOut, AssetPage, AssetRef, AssetUpdate, HolderType

# Raster images and common video containers, recognised by their first bytes. SVG and HTML are
# never accepted: assets are served from the app's own origin.
_SIGNATURES: list[tuple[int, bytes, str]] = [
    (0, b"\x89PNG\r\n\x1a\n", "image/png"),
    (0, b"\xff\xd8\xff", "image/jpeg"),
    (0, b"GIF87a", "image/gif"),
    (0, b"GIF89a", "image/gif"),
    (0, b"\x1a\x45\xdf\xa3", "video/webm"),
]
_QUICKTIME_BRANDS = {b"qt  "}
# Still images in the same ISO container as MP4 (AVIF, HEIC). Not accepted, and never taken for video.
_IMAGE_BRANDS = {b"avif", b"avis", b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"}
SNIFF_BYTES = 32
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def sniff_media_type(head: bytes) -> str | None:
    for offset, magic, media_type in _SIGNATURES:
        if head[offset : offset + len(magic)] == magic:
            return media_type
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[4:8] == b"ftyp":
        if head[8:12] in _IMAGE_BRANDS:
            return None
        return "video/quicktime" if head[8:12] in _QUICKTIME_BRANDS else "video/mp4"
    return None


def kind_of(media_type: str) -> AssetKind:
    return AssetKind.VIDEO if media_type.startswith("video/") else AssetKind.IMAGE


def clean_name(name: str) -> str:
    """Keep only the file name the user picked: no directories, no control characters."""
    base = PurePosixPath(name.replace("\\", "/")).name
    base = _CONTROL.sub("", base).strip()
    return base[:200] or "未命名"


def content_url(asset: Asset) -> str:
    # The digest in the query string changes whenever the asset's bytes change, so browsers
    # may cache each URL forever.
    return f"/api/workspaces/{asset.workspace_id}/assets/{asset.id}/content?v={asset.blob_sha256[:16]}"


def _reference_counts(session: Session, asset_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not asset_ids:
        return {}
    rows = session.execute(
        select(AssetReference.asset_id, func.count())
        .where(AssetReference.asset_id.in_(asset_ids))
        .group_by(AssetReference.asset_id)
    ).all()
    return {asset_id: count for asset_id, count in rows}


def _out(asset: Asset, references: int) -> AssetOut:
    return AssetOut(
        id=asset.id,
        name=asset.name,
        kind=AssetKind(asset.kind),
        media_type=asset.media_type,
        size=asset.size,
        sha256=asset.blob_sha256,
        archived=asset.archived_at is not None,
        reference_count=references,
        content_url=content_url(asset),
        created_at=asset.created_at,
        updated_at=asset.updated_at,
    )


def _get(session: Session, ctx: WorkspaceContext, asset_id: uuid.UUID) -> Asset:
    asset = session.get(Asset, asset_id)
    if asset is None or asset.workspace_id != ctx.workspace_id:
        raise NotFound("素材不存在", code="asset_not_found")
    return asset


def create_asset(
    session: Session,
    store: LocalBlobStore,
    ctx: WorkspaceContext,
    *,
    name: str,
    temp: Path,
    sha256: str,
    size: int,
    media_type: str,
) -> AssetOut:
    """Register a finished upload. Uploading bytes that already exist reuses (and repairs) the blob."""
    store.commit(temp, sha256)
    if session.get(Blob, sha256) is None:
        try:
            with session.begin_nested():
                session.add(Blob(sha256=sha256, size=size, media_type=media_type))
        except IntegrityError:  # the same bytes were registered by a concurrent upload
            pass
    asset = Asset(
        workspace_id=ctx.workspace_id,
        blob_sha256=sha256,
        name=clean_name(name),
        kind=kind_of(media_type).value,
        media_type=media_type,
        size=size,
        created_by=ctx.user.id,
    )
    session.add(asset)
    session.flush()
    return _out(asset, 0)


def list_assets(
    session: Session,
    ctx: WorkspaceContext,
    *,
    q: str | None = None,
    kind: AssetKind | None = None,
    archived: bool = False,
    limit: int = 60,
    offset: int = 0,
) -> AssetPage:
    query = select(Asset).where(Asset.workspace_id == ctx.workspace_id)
    query = query.where(Asset.archived_at.is_not(None) if archived else Asset.archived_at.is_(None))
    if kind:
        query = query.where(Asset.kind == kind.value)
    if q and q.strip():
        query = query.where(Asset.name.ilike(f"%{_escape_like(q.strip())}%", escape="\\"))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    assets = session.scalars(query.order_by(Asset.created_at.desc()).limit(limit).offset(offset)).all()
    counts = _reference_counts(session, [a.id for a in assets])
    return AssetPage(items=[_out(a, counts.get(a.id, 0)) for a in assets], total=total)


def get_asset(session: Session, ctx: WorkspaceContext, asset_id: uuid.UUID) -> AssetOut:
    asset = _get(session, ctx, asset_id)
    return _out(asset, _reference_counts(session, [asset.id]).get(asset.id, 0))


def update_asset(session: Session, ctx: WorkspaceContext, asset_id: uuid.UUID, data: AssetUpdate) -> AssetOut:
    asset = _get(session, ctx, asset_id)
    if data.name is not None:
        asset.name = clean_name(data.name)
    if data.archived is not None:
        asset.archived_at = (asset.archived_at or utcnow()) if data.archived else None
    asset.updated_at = utcnow()
    session.flush()
    return _out(asset, _reference_counts(session, [asset.id]).get(asset.id, 0))


def delete_asset(session: Session, store: LocalBlobStore, ctx: WorkspaceContext, asset_id: uuid.UUID) -> None:
    asset = _get(session, ctx, asset_id)
    rows = session.execute(
        select(AssetReference.holder_type, func.count())
        .where(AssetReference.asset_id == asset.id)
        .group_by(AssetReference.holder_type)
    ).all()
    if rows:
        by_type = {holder: count for holder, count in rows}
        raise Conflict(
            "素材仍被作品的草稿、修订或发布任务引用，不能删除。可以改为归档。",
            code="asset_in_use",
            details={
                "drafts": by_type.get(HolderType.DRAFT.value, 0),
                "revisions": by_type.get(HolderType.REVISION.value, 0),
                "snapshots": by_type.get(HolderType.SNAPSHOT.value, 0),
            },
        )
    sha256 = asset.blob_sha256
    session.delete(asset)
    session.flush()
    _collect_blob(session, store, sha256)


def _collect_blob(session: Session, store: LocalBlobStore, sha256: str) -> None:
    """Drop a blob that nothing uses any more. The file goes only after the transaction commits."""
    for model in (Asset, AssetReference):
        if session.scalar(select(func.count()).select_from(model).where(model.blob_sha256 == sha256)):
            return
    session.execute(delete(Blob).where(Blob.sha256 == sha256))

    @event.listens_for(session, "after_commit", once=True)
    def _remove_file(_session: Session) -> None:
        store.delete(sha256)


def asset_path(
    session: Session, store: LocalBlobStore, ctx: WorkspaceContext, asset_id: uuid.UUID
) -> tuple[Path, AssetOut]:
    asset = _get(session, ctx, asset_id)
    path = store.path(asset.blob_sha256)
    if not path.is_file():
        raise NotFound("素材文件缺失，请重新上传同一文件来恢复", code="blob_missing")
    return path, _out(asset, 0)


def blob_path(store: LocalBlobStore, sha256: str) -> Path:
    """File of a referenced blob, for exports. Raises when the file has gone missing."""
    path = store.path(sha256)
    if not path.is_file():
        raise NotFound(
            "素材文件缺失，请重新上传同一文件来恢复", code="blob_missing", details={"sha256": sha256}
        )
    return path


def blob_in_workspace(session: Session, workspace_id: uuid.UUID, sha256: str) -> bool:
    """Whether the workspace uses this blob (a runner may download only those)."""
    for model in (Asset, AssetReference):
        if session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.blob_sha256 == sha256, model.workspace_id == workspace_id)
        ):
            return True
    return False


def resolve_assets(
    session: Session, workspace_id: uuid.UUID, asset_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, AssetRef]:
    """Look up assets another module is about to reference. Unknown or foreign IDs are rejected."""
    wanted = set(asset_ids)
    if not wanted:
        return {}
    assets = session.scalars(
        select(Asset).where(Asset.id.in_(wanted), Asset.workspace_id == workspace_id)
    ).all()
    found = {
        a.id: AssetRef(
            id=a.id, name=a.name, kind=AssetKind(a.kind), media_type=a.media_type, sha256=a.blob_sha256
        )
        for a in assets
    }
    missing = sorted(str(i) for i in wanted - found.keys())
    if missing:
        raise AppError("引用的素材不存在", code="unknown_asset", details={"asset_ids": missing})
    return found


def set_references(
    session: Session,
    workspace_id: uuid.UUID,
    holder_type: HolderType,
    holder_id: uuid.UUID,
    assets: Collection[AssetRef],
) -> None:
    """Replace the set of assets one holder references."""
    session.execute(
        delete(AssetReference).where(
            AssetReference.holder_type == holder_type.value, AssetReference.holder_id == holder_id
        )
    )
    for ref in {a.id: a for a in assets}.values():
        session.add(
            AssetReference(
                holder_type=holder_type.value,
                holder_id=holder_id,
                asset_id=ref.id,
                workspace_id=workspace_id,
                blob_sha256=ref.sha256,
            )
        )
    session.flush()


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
