"""Sources (saved pages, uploaded files, notes), the excerpts users cite, and web search.

Web pages are read only from public addresses (``integrations.web.fetch``). When a page cannot be
read, the source is still saved with the search summary and the reason, so the user can see what
happened and try again later. The assistant reads sources through ``context_for``.
"""

import uuid
from urllib.parse import urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, BadGateway, Conflict, NotFound, UnsupportedMediaType
from thingprism.integrations import documents
from thingprism.integrations.llm import InvalidBaseURL, normalize_base_url
from thingprism.integrations.web import Outbound
from thingprism.integrations.web import fetch as web_fetch
from thingprism.integrations.web import search as web_search
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Excerpt, SearchSettings, Source
from .schemas import (
    ExcerptCreate,
    ExcerptOut,
    FetchStatus,
    KeyStatus,
    LinkCreate,
    NoteCreate,
    SearchOut,
    SearchProvider,
    SearchResultOut,
    SearchSettingsIn,
    SearchSettingsOut,
    SourceContext,
    SourceKind,
    SourceOut,
    SourcePage,
    SourceSummary,
    SourceUpdate,
)

PREVIEW_LENGTH = 160
MAX_EXCERPT = 5_000
CONTEXT_CHARS = 6_000
MAX_FILE_BYTES = 20 * 1024 * 1024


class InvalidSource(AppError):
    status = 422
    code = "invalid_source"


def _context(workspace_id: uuid.UUID) -> str:
    return f"search_settings:{workspace_id}"


# ---------------------------------------------------------------- lookups and conversions


def _source(session: Session, ctx: WorkspaceContext, source_id: uuid.UUID) -> Source:
    source = session.get(Source, source_id)
    if source is None or source.workspace_id != ctx.workspace_id:
        raise NotFound("资料不存在", code="source_not_found")
    return source


def _site(url: str | None) -> str | None:
    if not url:
        return None
    host = urlsplit(url).hostname or ""
    return host.removeprefix("www.") or None


def _summary(source: Source, excerpts: int, names: dict[uuid.UUID, str]) -> SourceSummary:
    preview = " ".join((source.content or source.snippet).split())[:PREVIEW_LENGTH]
    return SourceSummary(
        id=source.id,
        kind=SourceKind(source.kind),
        title=source.title,
        url=source.url,
        site=_site(source.url),
        filename=source.filename,
        preview=preview,
        fetch_status=FetchStatus(source.fetch_status),
        fetch_error=source.fetch_error,
        fetched_at=source.fetched_at,
        char_count=len(source.content),
        excerpt_count=excerpts,
        created_at=source.created_at,
        updated_at=source.updated_at,
        created_by_name=names.get(source.created_by) if source.created_by else None,
    )


def _excerpt_out(excerpt: Excerpt) -> ExcerptOut:
    return ExcerptOut(
        id=excerpt.id,
        source_id=excerpt.source_id,
        start=excerpt.start,
        end=excerpt.end,
        text=excerpt.text,
        note=excerpt.note,
        created_at=excerpt.created_at,
    )


def _excerpts(session: Session, source_id: uuid.UUID) -> list[Excerpt]:
    return list(
        session.scalars(select(Excerpt).where(Excerpt.source_id == source_id).order_by(Excerpt.start)).all()
    )


def _out(session: Session, source: Source) -> SourceOut:
    excerpts = _excerpts(session, source.id)
    names = identity.display_names(session, [source.created_by])
    return SourceOut(
        **_summary(source, len(excerpts), names).model_dump(),
        snippet=source.snippet,
        content=source.content,
        content_truncated=source.content_truncated,
        excerpts=[_excerpt_out(e) for e in excerpts],
    )


# ---------------------------------------------------------------- sources


def list_sources(
    session: Session,
    ctx: WorkspaceContext,
    *,
    q: str | None = None,
    kind: SourceKind | None = None,
    limit: int = 50,
    offset: int = 0,
) -> SourcePage:
    query = select(Source).where(Source.workspace_id == ctx.workspace_id)
    if kind is not None:
        query = query.where(Source.kind == kind.value)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        query = query.where(
            or_(
                Source.title.ilike(pattern, escape="\\"),
                Source.url.ilike(pattern, escape="\\"),
                Source.filename.ilike(pattern, escape="\\"),
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    sources = session.scalars(query.order_by(Source.updated_at.desc()).limit(limit).offset(offset)).all()
    counts: dict[uuid.UUID, int] = {
        source_id: count
        for source_id, count in session.execute(
            select(Excerpt.source_id, func.count(Excerpt.id))
            .where(Excerpt.source_id.in_([s.id for s in sources]))
            .group_by(Excerpt.source_id)
        ).all()
    }
    names = identity.display_names(session, [s.created_by for s in sources])
    return SourcePage(items=[_summary(s, counts.get(s.id, 0), names) for s in sources], total=total)


def get_source(session: Session, ctx: WorkspaceContext, source_id: uuid.UUID) -> SourceOut:
    return _out(session, _source(session, ctx, source_id))


def _read_page(url: str, outbound: Outbound) -> tuple[str, str, bool]:
    """Fetch and extract a page: (title, text, truncated). Raises FetchError."""
    page = web_fetch.fetch_page(url, resolver=outbound.resolver, transport=outbound.transport)
    kind = documents.kind_of_media_type(page.media_type)
    if kind is None and page.media_type in {"", "application/octet-stream"}:
        kind = documents.kind_of_file(urlsplit(page.url).path, page.content[:8])
    if kind is None:
        raise web_fetch.FetchError("unsupported", "这个链接不是网页或支持的文档（PDF、DOCX、TXT）")
    try:
        extracted = documents.extract(page.content, kind)
    except documents.ExtractError as exc:
        raise web_fetch.FetchError(exc.code, exc.message) from None
    if not extracted.text:
        raise web_fetch.FetchError("no_text", "网页中没有可读取的文字，可能需要登录或由脚本生成")
    return extracted.title, extracted.text, extracted.truncated


def create_link(session: Session, ctx: WorkspaceContext, data: LinkCreate, outbound: Outbound) -> SourceOut:
    """Save a web page. A page that cannot be read is saved with the reason and the search summary."""
    try:
        url = web_fetch.check_url(data.url)
    except web_fetch.FetchError as exc:
        raise InvalidSource(exc.message, code="invalid_url") from None
    existing = session.scalars(
        select(Source).where(
            Source.workspace_id == ctx.workspace_id, Source.kind == SourceKind.LINK.value, Source.url == url
        )
    ).first()
    if existing is not None:
        return _out(session, existing)
    source = Source(
        workspace_id=ctx.workspace_id,
        kind=SourceKind.LINK.value,
        title=" ".join(data.title.split())[:300] or url[:300],
        url=url,
        snippet=" ".join(data.snippet.split()),
        created_by=ctx.user.id,
    )
    _refresh(source, outbound, first=True)
    if not data.title.strip() and source.fetch_status == FetchStatus.FAILED.value:
        source.title = _site(url) or url[:300]
    session.add(source)
    session.flush()
    return _out(session, source)


def _refresh(source: Source, outbound: Outbound, *, first: bool) -> None:
    url = source.url or ""
    now = utcnow()
    try:
        title, text, truncated = _read_page(url, outbound)
    except web_fetch.FetchError as exc:
        if exc.code in {"not_public", "invalid_url"}:
            raise InvalidSource(
                exc.message, code="url_not_public" if exc.code == "not_public" else exc.code
            ) from None
        source.fetch_status = FetchStatus.FAILED.value
        source.fetch_error = exc.message[:300]
        if first:
            source.content = source.snippet
        source.updated_at = now
        return
    if title and first and source.title == url[:300]:
        source.title = title
    source.content = text
    source.content_truncated = truncated
    source.fetch_status = FetchStatus.OK.value
    source.fetch_error = None
    source.fetched_at = now
    source.updated_at = now


def refresh_source(
    session: Session, ctx: WorkspaceContext, source_id: uuid.UUID, outbound: Outbound
) -> SourceOut:
    """Read a saved page again. On failure the last good copy stays and the reason is recorded."""
    source = _source(session, ctx, source_id)
    if source.kind != SourceKind.LINK.value:
        raise InvalidSource("只有网页资料可以重新读取", code="not_a_link")
    _refresh(source, outbound, first=False)
    session.flush()
    return _out(session, source)


def create_note(session: Session, ctx: WorkspaceContext, data: NoteCreate) -> SourceOut:
    text = documents.Extracted("text", data.text)
    if not text.text:
        raise InvalidSource("内容不能为空")
    source = Source(
        workspace_id=ctx.workspace_id,
        kind=SourceKind.NOTE.value,
        title=" ".join(data.title.split())[:300],
        content=text.text,
        content_truncated=text.truncated,
        created_by=ctx.user.id,
    )
    session.add(source)
    session.flush()
    return _out(session, source)


def create_file(session: Session, ctx: WorkspaceContext, filename: str, data: bytes) -> SourceOut:
    """An uploaded TXT, Markdown, PDF or DOCX file. Only the extracted text is kept."""
    name = " ".join(filename.replace("/", "_").replace("\\", "_").split())[:255] or "附件"
    kind = documents.kind_of_file(name, data[:8])
    if kind is None:
        raise UnsupportedMediaType("只支持 TXT、Markdown、PDF 和 DOCX 文件")
    try:
        extracted = documents.extract(data, kind)
    except documents.ExtractError as exc:
        raise InvalidSource(exc.message, code=f"file_{exc.code}") from None
    if not extracted.text:
        raise InvalidSource("文件中没有文字", code="file_no_text")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    source = Source(
        workspace_id=ctx.workspace_id,
        kind=SourceKind.FILE.value,
        title=extracted.title or stem or name,
        filename=name,
        media_type=documents.MEDIA_TYPE[kind],
        content=extracted.text,
        content_truncated=extracted.truncated,
        created_by=ctx.user.id,
    )
    session.add(source)
    session.flush()
    return _out(session, source)


def update_source(
    session: Session, ctx: WorkspaceContext, source_id: uuid.UUID, data: SourceUpdate
) -> SourceOut:
    source = _source(session, ctx, source_id)
    source.title = " ".join(data.title.split())[:300] or source.title
    source.updated_at = utcnow()
    session.flush()
    return _out(session, source)


def delete_source(session: Session, ctx: WorkspaceContext, source_id: uuid.UUID) -> None:
    """Conversations keep the title and address they cited, so deleting a source does not break them."""
    source = _source(session, ctx, source_id)
    session.delete(source)
    session.flush()


def add_excerpt(
    session: Session, ctx: WorkspaceContext, source_id: uuid.UUID, data: ExcerptCreate
) -> ExcerptOut:
    source = _source(session, ctx, source_id)
    if data.end <= data.start or data.end > len(source.content):
        raise InvalidSource("摘录的范围不正确，请重新选择", code="invalid_range")
    if data.end - data.start > MAX_EXCERPT:
        raise InvalidSource(f"单条摘录不能超过 {MAX_EXCERPT} 字", code="invalid_range")
    text = source.content[data.start : data.end]
    if not text.strip():
        raise InvalidSource("摘录的范围不正确，请重新选择", code="invalid_range")
    excerpt = Excerpt(
        workspace_id=ctx.workspace_id,
        source_id=source.id,
        start=data.start,
        end=data.end,
        text=text,
        note=data.note.strip(),
        created_by=ctx.user.id,
    )
    session.add(excerpt)
    source.updated_at = utcnow()
    session.flush()
    return _excerpt_out(excerpt)


def delete_excerpt(
    session: Session, ctx: WorkspaceContext, source_id: uuid.UUID, excerpt_id: uuid.UUID
) -> None:
    source = _source(session, ctx, source_id)
    excerpt = session.get(Excerpt, excerpt_id)
    if excerpt is None or excerpt.source_id != source.id:
        raise NotFound("摘录不存在", code="excerpt_not_found")
    session.delete(excerpt)
    session.flush()


def context_for(session: Session, ctx: WorkspaceContext, source_ids: list[uuid.UUID]) -> list[SourceContext]:
    """Sources in the given order, for the assistant. Unknown IDs are an error, not skipped."""
    if not source_ids:
        return []
    unique = list(dict.fromkeys(source_ids))
    rows = {
        s.id: s
        for s in session.scalars(
            select(Source).where(Source.workspace_id == ctx.workspace_id, Source.id.in_(unique))
        ).all()
    }
    missing = [str(i) for i in unique if i not in rows]
    if missing:
        raise NotFound("部分资料已被删除，请重新选择", code="source_not_found", details={"missing": missing})
    out: list[SourceContext] = []
    for source_id in unique:
        source = rows[source_id]
        excerpts = _excerpts(session, source.id)
        if excerpts:
            text = "\n……\n".join(e.text + (f"（备注：{e.note}）" if e.note else "") for e in excerpts)
        else:
            text = source.content or source.snippet
        out.append(
            SourceContext(
                id=source.id,
                kind=SourceKind(source.kind),
                title=source.title,
                url=source.url,
                text=text[:CONTEXT_CHARS],
                from_excerpts=bool(excerpts),
            )
        )
    return out


# ---------------------------------------------------------------- search


def _settings_row(session: Session, workspace_id: uuid.UUID) -> SearchSettings | None:
    return session.get(SearchSettings, workspace_id)


def _key_status(row: SearchSettings | None, box: SecretBox) -> KeyStatus:
    if row is None or not row.api_key_sealed:
        return KeyStatus.NONE
    try:
        box.open(row.api_key_sealed, context=_context(row.workspace_id))
    except SecretUnreadable:
        return KeyStatus.UNREADABLE
    return KeyStatus.OK


def get_search_settings(session: Session, ctx: WorkspaceContext, box: SecretBox) -> SearchSettingsOut:
    row = _settings_row(session, ctx.workspace_id)
    return SearchSettingsOut(
        provider=SearchProvider(row.provider) if row else SearchProvider.NONE,
        base_url=row.base_url if row else None,
        key_hint=row.key_hint if row else "",
        key_status=_key_status(row, box),
        updated_at=row.updated_at if row else None,
    )


def put_search_settings(
    session: Session, ctx: WorkspaceContext, data: SearchSettingsIn, box: SecretBox
) -> SearchSettingsOut:
    row = _settings_row(session, ctx.workspace_id)
    if row is None:
        row = SearchSettings(workspace_id=ctx.workspace_id)
        session.add(row)
    base_url = None
    if data.provider == SearchProvider.SEARXNG:
        if not data.base_url:
            raise InvalidSource("请填写 SearXNG 的服务地址", code="invalid_base_url")
        try:
            base_url = normalize_base_url(data.base_url)
        except InvalidBaseURL as exc:
            raise InvalidSource(str(exc), code="invalid_base_url") from None
        if urlsplit(base_url).path.endswith("/search"):
            base_url = base_url.removesuffix("/search")
    if data.api_key is not None:
        key = data.api_key.strip()
        row.api_key_sealed = box.seal(key, context=_context(ctx.workspace_id)) if key else None
        row.key_hint = key_hint(key) if key else ""
    if data.provider == SearchProvider.BRAVE and not row.api_key_sealed:
        raise InvalidSource("请填写 Brave Search 的 API Key", code="missing_api_key")
    row.provider = data.provider.value
    row.base_url = base_url
    row.updated_at = utcnow()
    row.updated_by = ctx.user.id
    session.flush()
    return get_search_settings(session, ctx, box)


def search(
    session: Session, ctx: WorkspaceContext, query: str, box: SecretBox, outbound: Outbound
) -> SearchOut:
    row = _settings_row(session, ctx.workspace_id)
    if row is None or row.provider == SearchProvider.NONE.value:
        raise Conflict(
            "还没有配置联网搜索。可以请管理员在「设置 → 联网搜索」中配置，或直接粘贴网页链接保存为资料",
            code="search_not_configured",
        )
    api_key = None
    if row.api_key_sealed:
        try:
            api_key = box.open(row.api_key_sealed, context=_context(row.workspace_id))
        except SecretUnreadable:
            raise Conflict(
                "搜索服务的密钥无法解密（服务密钥可能已更换），请让管理员重新填写",
                code="search_key_unreadable",
            ) from None
    try:
        results = web_search.search(
            row.provider,  # type: ignore[arg-type]
            query,
            base_url=row.base_url,
            api_key=api_key,
            transport=outbound.transport,
        )
    except web_search.SearchError as exc:
        raise BadGateway(
            f"{exc.message}。也可以直接粘贴网页链接保存为资料",
            code="search_failed",
            details={"reason": exc.code},
        ) from None
    urls = [r.url for r in results]
    saved: dict[str | None, uuid.UUID] = {
        url: source_id
        for url, source_id in session.execute(
            select(Source.url, Source.id).where(
                Source.workspace_id == ctx.workspace_id,
                Source.kind == SourceKind.LINK.value,
                Source.url.in_(urls),
            )
        ).all()
    }
    return SearchOut(
        provider=SearchProvider(row.provider),
        results=[
            SearchResultOut(title=r.title, url=r.url, snippet=r.snippet, saved_source_id=saved.get(r.url))
            for r in results
        ],
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
