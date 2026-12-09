"""Bringing the old app's records into a workspace (see the package docstring)."""

import hashlib
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations.storage import LocalBlobStore
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountIn
from thingprism.modules.audit import service as audit
from thingprism.modules.content import service as content
from thingprism.modules.content.schemas import DocumentKind, VariantCreate, WorkCreate
from thingprism.modules.media import service as media
from thingprism.modules.media.schemas import AssetKind
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.publishing.schemas import HistoryIn, JobStatus, Phase
from thingprism.modules.workspace.service import WorkspaceContext

from .models import LegacyImport
from .reader import KINDS, LegacyData, Record
from .schemas import ImportReport

ACCOUNT_NOTE = "从旧版内容工作台导入。登录状态没有带过来，需要重新登录。"
UNSENT = "旧版里还没执行的任务，导入时没有继续发布；需要的话请从作品重新发布。"
UNCHECKED = "旧版里还没核对结果：请先到平台的作品管理里看是否已经发出，再在这里记录。"
OPTIONS = {"visibility": "visibility", "allowDownload": "allow_download", "declaration": "declaration"}
TITLE_MAX = 200


def run(
    session: Session,
    ctx: WorkspaceContext,
    store: LocalBlobStore,
    data: LegacyData,
    *,
    embedded: bool,
    dry_run: bool = False,
    commit: Callable[[], None] | None = None,
) -> ImportReport:
    """Import everything not imported before. ``commit`` runs after each record, so an interrupted
    import keeps what it finished and the next run continues from there."""
    return _Import(session, ctx, store, data, embedded=embedded, dry_run=dry_run, commit=commit).run()


class _Import:
    def __init__(
        self,
        session: Session,
        ctx: WorkspaceContext,
        store: LocalBlobStore,
        data: LegacyData,
        *,
        embedded: bool,
        dry_run: bool,
        commit: Callable[[], None] | None,
    ) -> None:
        self.session = session
        self.ctx = ctx
        self.store = store
        self.data = data
        self.embedded = embedded
        self.dry_run = dry_run
        self.commit = commit or session.flush
        self.report = ImportReport(dry_run=dry_run, left_behind=data.left_behind)
        self.ids: dict[str, dict[str, uuid.UUID]] = {kind: {} for kind in KINDS}
        for row in session.scalars(select(LegacyImport).where(LegacyImport.workspace_id == ctx.workspace_id)):
            self.ids[row.kind][row.legacy_id] = row.target_id
        self.kinds: dict[uuid.UUID, AssetKind | None] = {}
        self.old_platform = {str(a["id"]): str(a.get("platform", "")) for a in data.records["accounts"]}
        self.problems: Counter[str] = Counter()
        self.examples: dict[str, list[str]] = {}

    def run(self) -> ImportReport:
        if self.data.unreadable:
            self.report.notes.append(f"旧版数据里有 {self.data.unreadable} 条记录读不出来，已跳过")
        self._assets()
        self._accounts()
        self._drafts()
        self._jobs()
        for problem, count in self.problems.items():
            names = "、".join(self.examples.get(problem, [])[:5])
            more = " 等" if count > 5 else ""
            self.report.notes.append(
                f"{problem}：{count} 项（{names}{more}）" if names else f"{problem}：{count} 项"
            )
        if not self.dry_run:
            audit.record(
                self.session,
                self.ctx,
                "legacy.imported",
                details={kind: r.imported for kind, r in self.report.kinds.items()},
            )
            self.commit()
        return self.report

    # ------------------------------------------------------------ bookkeeping

    def _pending(self, kind: str) -> Iterable[tuple[str, Record]]:
        report = self.report.kinds[kind]
        for record in self.data.records[kind]:
            report.found += 1
            legacy_id = str(record["id"])
            if legacy_id in self.ids[kind]:
                report.already += 1
                continue
            yield legacy_id, record

    def _skip(self, kind: str, problem: str, name: str = "") -> None:
        self.report.kinds[kind].skipped += 1
        self._note(problem, name)

    def _note(self, problem: str, name: str = "") -> None:
        self.problems[problem] += 1
        if name:
            self.examples.setdefault(problem, []).append(f"「{name[:30]}」")

    def _done(self, kind: str, legacy_id: str, target_id: uuid.UUID) -> None:
        self.session.add(
            LegacyImport(
                workspace_id=self.ctx.workspace_id, kind=kind, legacy_id=legacy_id, target_id=target_id
            )
        )
        self.ids[kind][legacy_id] = target_id
        self.report.kinds[kind].imported += 1
        self.commit()

    def _guarded(self, kind: str, name: str, step: Callable[[], uuid.UUID | None], legacy_id: str) -> None:
        """Run one record's import in a savepoint; a record the new rules refuse is skipped and named."""
        try:
            with self.session.begin_nested():
                target = step()
        except AppError as exc:
            self._skip(kind, f"没有导入的{_LABELS[kind]}（{exc.message}）", name)
            return
        if target is not None:
            self._done(kind, legacy_id, target)

    # ------------------------------------------------------------ materials

    def _assets(self) -> None:
        for legacy_id, asset in self._pending("assets"):
            name = str(asset.get("name") or "")
            path = self.data.media_path(asset)
            if path is None or not path.is_file():
                self._skip("assets", "素材文件已经不在旧版的 media 文件夹里", name)
                continue
            with path.open("rb") as file:
                media_type = media.sniff_media_type(file.read(media.SNIFF_BYTES))
            if media_type is None:
                self._skip("assets", "素材格式不支持（例如 AVIF、HEIC 图片）", name)
                continue
            if self.dry_run:
                self.report.kinds["assets"].imported += 1
                continue
            temp = self.store.new_temp()
            digest = hashlib.sha256()
            size = 0
            with path.open("rb") as src, temp.open("wb") as dst:
                while chunk := src.read(1 << 20):
                    digest.update(chunk)
                    dst.write(chunk)
                    size += len(chunk)
            out = media.create_asset(
                self.session,
                self.store,
                self.ctx,
                name=name or path.name,
                temp=temp,
                sha256=digest.hexdigest(),
                size=size,
                media_type=media_type,
            )
            self.kinds[out.id] = out.kind
            self._done("assets", legacy_id, out.id)

    def _kind(self, asset_id: uuid.UUID) -> AssetKind | None:
        if asset_id not in self.kinds:
            try:
                ref = media.resolve_assets(self.session, self.ctx.workspace_id, [asset_id])[asset_id]
                self.kinds[asset_id] = ref.kind
            except AppError:  # deleted here after an earlier import
                self.kinds[asset_id] = None
        return self.kinds[asset_id]

    def _media(self, legacy_ids: Any) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
        """Imported images and videos, in the old order; ones not imported are left out."""
        images: list[uuid.UUID] = []
        videos: list[uuid.UUID] = []
        for legacy_id in legacy_ids if isinstance(legacy_ids, list) else []:
            asset_id = self.ids["assets"].get(str(legacy_id))
            kind = self._kind(asset_id) if asset_id else None
            if kind == AssetKind.IMAGE:
                images.append(asset_id)  # type: ignore[arg-type]
            elif kind == AssetKind.VIDEO:
                videos.append(asset_id)  # type: ignore[arg-type]
        return list(dict.fromkeys(images)), list(dict.fromkeys(videos))

    def _image(self, legacy_id: Any) -> uuid.UUID | None:
        images, _ = self._media([legacy_id] if legacy_id else [])
        return images[0] if images else None

    # ------------------------------------------------------------ accounts

    def _accounts(self) -> None:
        for legacy_id, account in self._pending("accounts"):
            name = str(account.get("name") or "").strip()[:80] or "旧版账号"
            platform = str(account.get("platform") or "")
            if not _known_platform(platform):
                self._skip("accounts", "账号的平台不认识", name)
                continue
            if self.dry_run:
                self.report.kinds["accounts"].imported += 1
                continue

            def create(platform: str = platform, name: str = name) -> uuid.UUID:
                data = AccountIn(platform=platform, name=name, notes=ACCOUNT_NOTE)
                return accounts.create_account(self.session, self.ctx, data, embedded=self.embedded).id

            self._guarded("accounts", name, create, legacy_id)
        if self.report.kinds["accounts"].imported and not self.dry_run:
            self.report.notes.append("导入的平台账号都需要在「平台账号」里重新登录，登录状态没有带过来")

    # ------------------------------------------------------------ drafts

    def _drafts(self) -> None:
        for legacy_id, draft in self._pending("drafts"):
            title = _title(draft.get("title")) or "未命名草稿"
            if self.dry_run:
                self.report.kinds["drafts"].imported += 1
                continue
            self._guarded(
                "drafts", title, lambda draft=draft, title=title: self._draft(draft, title), legacy_id
            )

    def _draft(self, draft: Record, title: str) -> uuid.UUID:
        if len(str(draft.get("title") or "").strip()) > TITLE_MAX:
            self._note(f"标题超过 {TITLE_MAX} 字的草稿，只保留了前 {TITLE_MAX} 字", title)
        work = content.create_work(self.session, self.ctx, WorkCreate(title=title))
        master = next(d for d in work.documents if d.kind == DocumentKind.MASTER)
        images, videos = self._media(draft.get("assetIds"))
        cover = self._image(draft.get("coverId"))
        text = str(draft.get("body") or "")
        content.import_document(
            self.session, self.ctx, master.id, title=title, body=_doc(text, images), cover_asset_id=cover
        )
        if len(videos) > 1:
            self._note("有多个视频的草稿只把第一个视频放进了平台稿，其余的在素材库里", title)
        overrides = _record(draft.get("platformOverrides"))
        asset_overrides = draft.get("assetOverrides")
        if isinstance(asset_overrides, dict) and asset_overrides:
            self._note("按单个视频设置的标题和正文没有导入，平台稿用的是草稿本身的内容", title)
        if any(not _known_platform(key) for key in overrides):
            self._note("按单个账号设置的标题和正文没有导入，平台稿按平台设置", title)

        wanted = [self.old_platform.get(str(a), "") for a in draft.get("accountIds") or []]
        wanted += list(overrides)
        targets = list(dict.fromkeys(p for p in wanted if _known_platform(p)))
        if not targets:
            return work.id
        detail = content.create_variants(self.session, self.ctx, work.id, VariantCreate(platforms=targets))
        kind = str(draft.get("type") or "video")
        for doc in detail.documents:
            if doc.kind != DocumentKind.VARIANT or doc.platform is None:
                continue
            own = _record(overrides.get(doc.platform))
            fmt = _format(doc.platform, kind)
            fields: dict[str, Any] = {"format": fmt, **_options(draft, own)}
            if fmt == "video" and videos:
                fields["video_asset_id"] = str(videos[0])
            price = str(own.get("xianyuPrice") or draft.get("xianyuPrice") or "").strip()
            if price:
                fields["price"] = price
            content.import_document(
                self.session,
                self.ctx,
                doc.id,
                title=_title(own.get("title")) or title,
                body=_doc(
                    str(own["body"]) if "body" in own else text, [] if fmt == "video" else images, lines=True
                ),
                cover_asset_id=self._image(own.get("coverId")) or cover,
                fields=fields,
            )
        return work.id

    # ------------------------------------------------------------ publish history

    def _jobs(self) -> None:
        existing = set(accounts.account_names(self.session, list(self.ids["accounts"].values())))
        positions: Counter[str] = Counter()
        for legacy_id, job in self._pending("jobs"):
            title = _title(job.get("title")) or "未命名作品"
            platform = str(job.get("platform") or "")
            if not _known_platform(platform):
                self._skip("jobs", "发布记录的平台不认识", title)
                continue
            status, message, phase = _outcome(job)
            if status is None:
                self._skip("jobs", "发布记录的状态不认识", title)
                continue
            if self.dry_run:
                self.report.kinds["jobs"].imported += 1
                continue
            batch = str(job.get("batchId") or legacy_id)
            account_id = self.ids["accounts"].get(str(job.get("accountId")))
            fmt = _format(platform, str(job.get("type") or "video"))
            images, videos = self._media(job.get("assetIds"))
            created = _time(job.get("createdAt")) or utcnow()
            completed_by = job.get("completedBy") if job.get("completedBy") in {"platform", "user"} else None
            item = HistoryIn(
                batch_key=batch,
                position=positions[batch],
                work_title=title,
                account_id=account_id if account_id in existing else None,
                account_name=str(job.get("accountName") or "旧版账号"),
                platform=platform,
                format=fmt,
                title=title,
                text=str(job.get("body") or ""),
                cover_asset_id=self._image(job.get("coverId")),
                image_asset_ids=[] if fmt == "video" else images,
                video_asset_id=videos[0] if fmt == "video" and videos else None,
                options=_options(job),
                price=str(job.get("xianyuPrice") or "").strip() or None,
                status=status,
                phase=phase,
                completed_by=completed_by or ("platform" if status == JobStatus.SUCCEEDED else None),
                message=message,
                scheduled_at=_time(job.get("scheduledAt")),
                attempts=_int(job.get("attempts")),
                created_at=created,
                updated_at=_time(job.get("updatedAt")) or created,
            )
            positions[batch] += 1
            self._guarded(
                "jobs",
                title,
                lambda item=item: publishing.import_history(self.session, self.ctx, item),
                legacy_id,
            )
            if status == JobStatus.AWAITING_CONFIRMATION:
                self._note(
                    "旧版里等待核对的发布，导入后在「发布任务 → 需要处理」里，请到平台确认后记录结果", title
                )


_LABELS = {"assets": "素材", "accounts": "账号", "drafts": "草稿", "jobs": "发布记录"}


def _record(value: Any) -> Record:
    return value if isinstance(value, dict) else {}


def _known_platform(platform_id: str) -> bool:
    try:
        platforms.platform(platform_id)
    except AppError:
        return False
    return True


def _format(platform_id: str, kind: str) -> str:
    """The new format closest to the old content type: video, pictures (图文) or a listing."""
    offered = [f.kind.value for f in platforms.platform(platform_id).formats]
    if kind == "video" and "video" in offered:
        return "video"
    return "gallery" if "gallery" in offered else offered[0]


def _options(*layers: Record) -> dict[str, str]:
    found: dict[str, str] = {}
    for layer in layers:
        for old, new in OPTIONS.items():
            value = layer.get(old)
            if isinstance(value, str) and value:
                found[new] = value
    return found


def _outcome(job: Record) -> tuple[JobStatus | None, str, Phase]:
    """How an old job is recorded: as it ended, or stopped. Nothing is queued again."""
    status = str(job.get("status") or "")
    message = str(job.get("message") or "")
    raw_phase = str(job.get("submissionPhase") or "ready")
    phase = Phase(raw_phase) if raw_phase in {p.value for p in Phase} else Phase.UNKNOWN
    if status in {"succeeded", "failed", "cancelled"}:
        return JobStatus(status), message, phase
    if status == "awaiting_confirmation":
        return JobStatus.AWAITING_CONFIRMATION, message or UNCHECKED, phase
    if status in {"scheduled", "queued"}:
        return JobStatus.CANCELLED, UNSENT, Phase.READY
    return None, message, phase


def _title(value: Any) -> str:
    return " ".join(str(value or "").split())[:TITLE_MAX]


def _int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _doc(text: str, images: list[uuid.UUID], *, lines: bool = False) -> dict[str, Any]:
    """Old plain text as a document. Masters: a paragraph per line, pictures after the text.
    Platform versions (``lines``): pictures first, then every line, blank ones included."""
    rows = text.replace("\r\n", "\n").split("\n")
    if not lines:
        rows = [row for row in rows if row.strip()]
    paragraphs = [
        {"type": "paragraph", "content": [{"type": "text", "text": row}]} if row else {"type": "paragraph"}
        for row in rows
    ]
    figures = [{"type": "figure", "attrs": {"assetId": str(i), "caption": ""}} for i in images]
    blocks = [*figures, *paragraphs] if lines else [*paragraphs, *figures]
    return {"type": "doc", "content": blocks or [{"type": "paragraph"}]}
