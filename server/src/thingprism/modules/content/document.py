"""The rich-text document format (Tiptap/ProseMirror JSON, ``schemaVersion`` 1).

The server is the gatekeeper: ``normalize`` rejects unknown node and mark types, keeps only known
attributes (with defaults), drops unsafe links and enforces size limits. Everything stored is
normalized, so exports and later migrations of the format only meet what is listed here.

Nodes: doc, paragraph, heading (level 2–3; the title is level 1), bulletList, orderedList,
listItem, blockquote, horizontalRule, hardBreak, text, and ``figure`` — an image asset with a
caption: ``{"type": "figure", "attrs": {"assetId": "<uuid>", "caption": "…"}}``.
Marks: bold, italic, strike, underline, link (http, https and mailto only).
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

from thingprism.core.errors import AppError

SCHEMA_VERSION = 1
MAX_NODES = 20_000
MAX_DEPTH = 24
MAX_TEXT = 500_000
MAX_CAPTION = 500

INLINE = frozenset({"text", "hardBreak"})
BLOCK = frozenset(
    {"paragraph", "heading", "bulletList", "orderedList", "blockquote", "horizontalRule", "figure"}
)

CHILDREN: dict[str, frozenset[str]] = {
    "doc": BLOCK,
    "paragraph": INLINE,
    "heading": INLINE,
    "bulletList": frozenset({"listItem"}),
    "orderedList": frozenset({"listItem"}),
    "listItem": BLOCK,
    "blockquote": BLOCK,
    "horizontalRule": frozenset(),
    "figure": frozenset(),
    "hardBreak": frozenset(),
}
MARKS = frozenset({"bold", "italic", "strike", "underline", "link"})
LINK_SCHEMES = ("http://", "https://", "mailto:")

EMPTY_BODY: dict[str, Any] = {"type": "doc", "content": [{"type": "paragraph"}]}


class InvalidDocument(AppError):
    status = 422
    code = "invalid_document"


@dataclass
class _Walk:
    nodes: int = 0
    text: int = 0
    asset_ids: list[uuid.UUID] = field(default_factory=list)


def normalize(body: Any) -> dict[str, Any]:
    """Return a validated, normalized copy of ``body`` or raise ``InvalidDocument``."""
    if not isinstance(body, dict) or body.get("type") != "doc":
        raise InvalidDocument("文稿格式不正确")
    walk = _Walk()
    doc = _node(body, "doc", walk, 0)
    if not doc.get("content"):
        doc["content"] = [{"type": "paragraph"}]
    return doc


def asset_ids(body: dict[str, Any]) -> list[uuid.UUID]:
    """Figure assets in document order (duplicates kept), from a normalized document."""
    found: list[uuid.UUID] = []

    def visit(node: dict[str, Any]) -> None:
        if node["type"] == "figure":
            found.append(uuid.UUID(node["attrs"]["assetId"]))
        for child in node.get("content", ()):
            visit(child)

    visit(body)
    return found


def plain_text(body: dict[str, Any]) -> str:
    """All text, blocks separated by newlines. Used for summaries and search."""
    blocks: list[str] = []

    def inline(node: dict[str, Any]) -> str:
        return "".join(
            c.get("text", "\n" if c["type"] == "hardBreak" else "") for c in node.get("content", ())
        )

    def visit(node: dict[str, Any]) -> None:
        kind = node["type"]
        if kind in {"paragraph", "heading"}:
            blocks.append(inline(node))
        elif kind == "figure":
            caption = node["attrs"].get("caption", "")
            if caption:
                blocks.append(caption)
        else:
            for child in node.get("content", ()):
                visit(child)

    visit(body)
    return "\n".join(b for b in blocks if b.strip())


def content_hash(
    title: str, body: dict[str, Any], cover_asset_id: uuid.UUID | None, fields: dict[str, Any] | None = None
) -> str:
    content: dict[str, Any] = {
        "title": title,
        "body": body,
        "cover": str(cover_asset_id) if cover_asset_id else None,
    }
    if fields:  # platform versions only, so the master's hashes stay as they were
        content["fields"] = fields
    canonical = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _node(raw: Any, expected_parent_allows: str | frozenset[str], walk: _Walk, depth: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise InvalidDocument("文稿格式不正确")
    kind = raw.get("type")
    allowed = {expected_parent_allows} if isinstance(expected_parent_allows, str) else expected_parent_allows
    if not isinstance(kind, str) or kind not in allowed:
        raise InvalidDocument(f"文稿包含不支持的内容：{kind}", details={"type": kind})
    walk.nodes += 1
    if walk.nodes > MAX_NODES or depth > MAX_DEPTH:
        raise InvalidDocument("文稿过大或嵌套过深")

    if kind == "text":
        return _text(raw, walk)

    node: dict[str, Any] = {"type": kind}
    attrs = _attrs(kind, raw.get("attrs") or {}, walk)
    if attrs:
        node["attrs"] = attrs
    children = raw.get("content") or []
    if not isinstance(children, list):
        raise InvalidDocument("文稿格式不正确")
    if children and not CHILDREN[kind]:
        raise InvalidDocument(f"{kind} 不能包含子内容")
    content = [_node(child, CHILDREN[kind], walk, depth + 1) for child in children]
    if kind in {"bulletList", "orderedList", "blockquote"} and not content:
        return {"type": "paragraph"}
    if kind == "listItem" and not content:
        content = [{"type": "paragraph"}]
    if content:
        node["content"] = content
    return node


def _attrs(kind: str, raw: Any, walk: _Walk) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise InvalidDocument("文稿格式不正确")
    if kind == "heading":
        level = raw.get("level", 2)
        if level not in (2, 3):
            raise InvalidDocument("标题级别只能是 2 或 3")
        return {"level": level}
    if kind == "orderedList":
        start = raw.get("start", 1)
        if not isinstance(start, int) or isinstance(start, bool) or not 1 <= start <= 10_000:
            start = 1
        return {"start": start} if start != 1 else {}
    if kind == "figure":
        try:
            asset_id = uuid.UUID(str(raw.get("assetId")))
        except ValueError:
            raise InvalidDocument("图片缺少素材") from None
        caption = raw.get("caption") or ""
        if not isinstance(caption, str) or len(caption) > MAX_CAPTION:
            raise InvalidDocument(f"图注不能超过 {MAX_CAPTION} 字")
        walk.asset_ids.append(asset_id)
        return {"assetId": str(asset_id), "caption": caption.strip()}
    return {}


def _text(raw: dict[str, Any], walk: _Walk) -> dict[str, Any]:
    text = raw.get("text")
    if not isinstance(text, str) or not text:
        raise InvalidDocument("文稿格式不正确")
    walk.text += len(text)
    if walk.text > MAX_TEXT:
        raise InvalidDocument(f"文稿不能超过 {MAX_TEXT} 字")
    node: dict[str, Any] = {"type": "text", "text": text}
    marks = [m for m in (_mark(m) for m in raw.get("marks") or []) if m is not None]
    if marks:
        node["marks"] = marks
    return node


def _mark(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("type") not in MARKS:
        kind = raw.get("type") if isinstance(raw, dict) else None
        raise InvalidDocument(f"文稿包含不支持的格式：{kind}", details={"type": kind})
    if raw["type"] != "link":
        return {"type": raw["type"]}
    href = str((raw.get("attrs") or {}).get("href") or "").strip()
    if not href.lower().startswith(LINK_SCHEMES) or len(href) > 2000:
        return None  # keep the text, drop a link that could run script or is unusable
    return {"type": "link", "attrs": {"href": href}}
