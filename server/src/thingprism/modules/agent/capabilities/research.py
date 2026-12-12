"""``research.*``: web search through the configured search service, and notes in the source library."""

from typing import Any

from pydantic import Field

from thingprism.modules.research import service as research
from thingprism.modules.research.schemas import NoteCreate

from ..schemas import Risk
from .base import Args, Tool, ToolContext


class SearchArgs(Args):
    query: str = Field(min_length=1, max_length=200)


def _web_search(t: ToolContext, a: SearchArgs) -> dict[str, Any]:
    out = research.search(t.session, t.ctx, a.query, t.box, t.outbound)
    return {"results": [r.model_dump(include={"title", "url", "snippet"}) for r in out.results[:10]]}


class SaveNote(Args):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=100_000)


def _save_note(t: ToolContext, a: SaveNote) -> dict[str, Any]:
    note = research.create_note(t.session, t.ctx, NoteCreate(title=a.title, text=a.text))
    return {"source_id": note.id, "link": t.link("sources")}


CAPABILITIES = [
    Tool(
        "web_search",
        "联网搜索",
        "用管理员配置的搜索服务搜索网页（只返回搜索结果，不打开平台页面）。",
        "research.write",
        SearchArgs,
        _web_search,
        # Searching saves nothing: only who may search is the permission's.
        lower_risk=Risk.READ,
    ),
    Tool(
        "save_note",
        "保存笔记",
        "把一段文字（例如报告、复盘）保存为资料库里的笔记。",
        "research.write",
        SaveNote,
        _save_note,
    ),
]
