"""``content.*``: works, platform drafts and sources, read; works written as suggestions.

Text never replaces a document directly: it becomes a suggestion the member accepts in the editor.
"""

import uuid
from typing import Any

from pydantic import Field

from thingprism.modules.ai import service as ai
from thingprism.modules.content import service as content
from thingprism.modules.content.schemas import WorkCreate
from thingprism.modules.research import service as research

from .base import Args, Tool, ToolContext, cut, when


class ListWorks(Args):
    query: str = Field(default="", max_length=100, description="按标题或摘要搜索；留空列出最近修改的")
    limit: int = Field(default=20, ge=1, le=50)


def _list_works(t: ToolContext, a: ListWorks) -> dict[str, Any]:
    page = content.list_works(t.session, t.ctx, q=a.query or None, limit=a.limit)
    return {
        "total": page.total,
        "works": [
            {
                "id": w.id,
                "title": w.title or "（无标题）",
                "summary": w.summary,
                "updated_at": when(w.updated_at),
                "link": t.link(f"works/{w.id}/edit"),
            }
            for w in page.items
        ],
    }


class WorkRef(Args):
    work_id: uuid.UUID


def _get_work(t: ToolContext, a: WorkRef) -> dict[str, Any]:
    work = content.get_work(t.session, t.ctx, a.work_id)
    draft = content.get_draft(t.session, t.ctx, work.master_document_id)
    return {
        "id": work.id,
        "title": work.title or "（无标题）",
        "master_document_id": work.master_document_id,
        "text": cut(content.plain_text(draft.body)),
        "variants": [
            {"variant_id": d.id, "platform": d.platform, "title": d.title, "format": d.format}
            for d in work.documents
            if d.platform
        ],
        "link": t.link(f"works/{work.id}/edit"),
    }


class ListVariants(Args):
    platform: str = Field(default="", description="平台 ID，例如 xiaohongshu；留空表示全部")
    needs_attention: bool = Field(default=False, description="只看有错误或母稿已更新的平台稿")
    query: str = Field(default="", max_length=100)
    limit: int = Field(default=20, ge=1, le=50)


def _list_variants(t: ToolContext, a: ListVariants) -> dict[str, Any]:
    page = content.list_variants(
        t.session,
        t.ctx,
        platform=a.platform or None,
        attention=a.needs_attention,
        q=a.query or None,
        limit=a.limit,
    )
    return {
        "total": page.total,
        "variants": [
            {
                "variant_id": v.document_id,
                "work_id": v.work_id,
                "work_title": v.work_title,
                "platform": v.platform,
                "format": v.format,
                "title": v.title,
                "errors": v.errors,
                "warnings": v.warnings,
                "master_changed": v.behind,
                "link": t.link(f"works/{v.work_id}/variants/{v.document_id}"),
            }
            for v in page.items
        ],
    }


class VariantRef(Args):
    variant_id: uuid.UUID


def _get_variant(t: ToolContext, a: VariantRef) -> dict[str, Any]:
    v = content.variant_review(t.session, t.ctx, a.variant_id)
    return {
        **v.model_dump(mode="json", exclude={"text", "issues"}),
        "text": cut(v.text),
        "issues": [{"level": i.level, "field": i.field, "message": i.message} for i in v.issues],
        "link": t.link(f"works/{v.work_id}/variants/{v.document_id}"),
    }


class ListSources(Args):
    query: str = Field(default="", max_length=100)
    limit: int = Field(default=20, ge=1, le=50)


def _list_sources(t: ToolContext, a: ListSources) -> dict[str, Any]:
    page = research.list_sources(t.session, t.ctx, q=a.query or None, limit=a.limit)
    return {
        "total": page.total,
        "sources": [
            {"id": s.id, "kind": s.kind, "title": s.title, "url": s.url, "preview": s.preview[:200]}
            for s in page.items
        ],
    }


class SourceRef(Args):
    source_id: uuid.UUID


def _read_source(t: ToolContext, a: SourceRef) -> dict[str, Any]:
    src = research.get_source(t.session, t.ctx, a.source_id)
    return {
        "id": src.id,
        "title": src.title,
        "url": src.url,
        "text": cut(src.content),
        "link": t.link("sources"),
    }


class CreateWork(Args):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(
        default="",
        max_length=50_000,
        description="正文（可用简单 Markdown）。会作为建议放进作品，成员在编辑器里确认后才写入",
    )


def _create_work(t: ToolContext, a: CreateWork) -> dict[str, Any]:
    work = content.create_work(t.session, t.ctx, WorkCreate(title=a.title))
    out: dict[str, Any] = {
        "work_id": work.id,
        "master_document_id": work.master_document_id,
        "link": t.link(f"works/{work.id}/edit"),
    }
    if a.text.strip():
        ai.propose(
            t.session,
            t.ctx,
            work.master_document_id,
            instruction=f"初稿：{a.title}",
            text=a.text,
            author=t.origin,
        )
        out["text"] = "正文已作为建议放进作品，等成员在编辑器里采纳"
    return out


class ProposeText(Args):
    document_id: uuid.UUID = Field(description="作品的 master_document_id，或平台稿的 variant_id")
    text: str = Field(
        min_length=1, max_length=50_000, description="正文。母稿可用简单 Markdown；平台稿用纯文本"
    )
    title: str = Field(default="", max_length=200, description="平台稿的新标题（只对平台稿有效）")
    tags: list[str] = Field(
        default_factory=list, max_length=30, description="平台稿的话题，不带 #（只对平台稿有效）"
    )
    reason: str = Field(default="", max_length=200, description="为什么这样写，一句话")


def _propose_text(t: ToolContext, a: ProposeText) -> dict[str, Any]:
    proposal = ai.propose(
        t.session,
        t.ctx,
        a.document_id,
        instruction=a.reason or "AI 任务建议的修改",
        text=a.text,
        title=a.title or None,
        tags=a.tags,
        author=t.origin,
    )
    return {
        "suggestion_id": proposal.suggestion_id,
        "status": "已作为建议放进文稿，等成员在编辑器里采纳",
        "link": t.link(f"works/{proposal.work_id}/variants/{proposal.document_id}")
        if proposal.variant
        else t.link(f"works/{proposal.work_id}/edit"),
    }


CAPABILITIES = [
    Tool("list_works", "列出作品", "列出或搜索作品（母稿）。", "content.read", ListWorks, _list_works),
    Tool(
        "get_work", "查看作品", "查看一篇作品：母稿正文和它的各平台稿。", "content.read", WorkRef, _get_work
    ),
    Tool(
        "list_variants",
        "列出平台稿",
        "列出平台稿，可以只看有问题的（平台会拒绝的错误、母稿已更新）。",
        "content.read",
        ListVariants,
        _list_variants,
    ),
    Tool(
        "get_variant",
        "查看平台稿",
        "查看一份平台稿：标题、正文、话题、图片数，以及平台规则检查出的问题。",
        "content.read",
        VariantRef,
        _get_variant,
    ),
    Tool(
        "list_sources",
        "列出资料",
        "列出或搜索资料库里的网页、文件和笔记。",
        "content.read",
        ListSources,
        _list_sources,
    ),
    Tool("read_source", "阅读资料", "读取一条资料的正文。", "content.read", SourceRef, _read_source),
    Tool(
        "create_work",
        "新建作品",
        "新建一篇作品。给了正文时，正文作为建议放进去，成员在编辑器里采纳后才写入。",
        "content.write",
        CreateWork,
        _create_work,
    ),
    Tool(
        "propose_text",
        "建议改写",
        "为母稿或平台稿写一版文字。不会直接改动文稿：它成为编辑器里的建议，成员看过差异后采纳。平台稿会替换标题、正文和话题，图片不变；母稿会在末尾加入。",
        "content.write",
        ProposeText,
        _propose_text,
    ),
]
