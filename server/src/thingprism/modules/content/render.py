"""Exports derived from a saved, normalized document: plain text, Markdown and standalone HTML.

``files`` maps an asset ID to the path of its copy inside the export package (``assets/01-….png``).
"""

import html
import re
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from .variants import post_text

Files = Mapping[uuid.UUID, str]

_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>|])")
_MD_LINE_START = re.compile(r"^(\s*)([#>+\-]|\d+\.)(\s)", re.MULTILINE)


def _children(node: dict[str, Any]) -> list[dict[str, Any]]:
    return node.get("content", [])


def _figure(node: dict[str, Any]) -> tuple[uuid.UUID, str]:
    return uuid.UUID(node["attrs"]["assetId"]), node["attrs"].get("caption", "")


# ---------------------------------------------------------------- plain text


def to_text(title: str, body: dict[str, Any]) -> str:
    lines: list[str] = [title.strip() or "未命名作品", ""]

    def inline(node: dict[str, Any]) -> str:
        return "".join(c.get("text", "\n") for c in _children(node))

    def block(node: dict[str, Any], prefix: str = "") -> None:
        kind = node["type"]
        if kind in {"paragraph", "heading"}:
            lines.append(prefix + inline(node))
            lines.append("")
        elif kind == "figure":
            _, caption = _figure(node)
            lines.append(prefix + (f"[图片：{caption}]" if caption else "[图片]"))
            lines.append("")
        elif kind == "horizontalRule":
            lines.extend([prefix + "———", ""])
        elif kind in {"bulletList", "orderedList"}:
            start = node.get("attrs", {}).get("start", 1)
            for index, item in enumerate(_children(node)):
                marker = "• " if kind == "bulletList" else f"{start + index}. "
                _list_item(item, prefix, marker)
            lines.append("")
        elif kind == "blockquote":
            for child in _children(node):
                block(child, prefix + "　")

    def _list_item(item: dict[str, Any], prefix: str, marker: str) -> None:
        for position, child in enumerate(_children(item)):
            if child["type"] in {"paragraph", "heading"}:
                lines.append(prefix + (marker if position == 0 else " " * len(marker)) + inline(child))
            else:
                block(child, prefix + " " * len(marker))

    for child in _children(body):
        block(child)
    return _squeeze("\n".join(lines))


def to_post(title: str, body: dict[str, Any], fields: dict[str, Any]) -> str:
    """A platform version as it is pasted into the platform: title, text, topics and price."""
    parts = [title.strip()] if title.strip() else []
    text = post_text(body).strip()
    if text:
        parts.append(text)
    tags = fields.get("tags") or []
    if tags:
        parts.append(" ".join(f"#{tag}" for tag in tags))
    if fields.get("price"):
        parts.append(f"售价：¥{fields['price']}")
    return "\n\n".join(parts) + "\n"


# ---------------------------------------------------------------- Markdown


def _md_escape(text: str) -> str:
    return _MD_LINE_START.sub(r"\1\\\2\3", _MD_SPECIAL.sub(r"\\\1", text))


def _md_inline(node: dict[str, Any]) -> str:
    out: list[str] = []
    for child in _children(node):
        if child["type"] == "hardBreak":
            out.append("  \n")
            continue
        text = _md_escape(child["text"])
        for mark in child.get("marks", []):
            kind = mark["type"]
            if kind == "bold":
                text = f"**{text}**"
            elif kind == "italic":
                text = f"*{text}*"
            elif kind == "strike":
                text = f"~~{text}~~"
            elif kind == "link":
                text = f"[{text}]({mark['attrs']['href'].replace(')', '%29')})"
        out.append(text)
    return "".join(out)


def _md_blocks(nodes: list[dict[str, Any]], files: Files) -> list[str]:
    lines: list[str] = []
    for node in nodes:
        lines.extend(_md_block(node, files))
    return lines


def _md_block(node: dict[str, Any], files: Files) -> list[str]:
    kind = node["type"]
    if kind == "paragraph":
        return [_md_inline(node), ""]
    if kind == "heading":
        return ["#" * node["attrs"]["level"] + " " + _md_inline(node), ""]
    if kind == "figure":
        asset_id, caption = _figure(node)
        lines = [f"![{_md_escape(caption)}]({files[asset_id]})"]
        if caption:
            lines.append(f"*{_md_escape(caption)}*")
        return [*lines, ""]
    if kind == "horizontalRule":
        return ["---", ""]
    if kind in {"bulletList", "orderedList"}:
        start = node.get("attrs", {}).get("start", 1)
        lines = []
        for index, item in enumerate(_children(node)):
            marker = "- " if kind == "bulletList" else f"{start + index}. "
            pad = " " * len(marker)
            for position, line in enumerate(_trim(_md_blocks(_children(item), files))):
                lines.append((marker if position == 0 else pad if line else "") + line)
        return [*lines, ""]
    if kind == "blockquote":
        inner = _trim(_md_blocks(_children(node), files))
        return [*("> " + line if line else ">" for line in inner), ""]
    return []


def to_markdown(title: str, body: dict[str, Any], files: Files) -> str:
    lines = [f"# {_md_escape(title.strip() or '未命名作品')}", "", *_md_blocks(_children(body), files)]
    return _squeeze("\n".join(lines))


# ---------------------------------------------------------------- HTML

_HTML_MARKS: dict[str, Callable[[dict[str, Any]], tuple[str, str]]] = {
    "bold": lambda _m: ("<strong>", "</strong>"),
    "italic": lambda _m: ("<em>", "</em>"),
    "strike": lambda _m: ("<s>", "</s>"),
    "underline": lambda _m: ("<u>", "</u>"),
    "link": lambda m: (f'<a href="{html.escape(m["attrs"]["href"])}" rel="noopener noreferrer">', "</a>"),
}

_STYLE = """
:root { color-scheme: light dark; }
body { margin: 0; font-family: system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  line-height: 1.75; color: #11142d; background: #fff; }
article { max-width: 720px; margin: 48px auto; padding: 0 20px; }
h1 { font-size: 2em; line-height: 1.3; }
figure { margin: 1.5em 0; text-align: center; }
figure img { max-width: 100%; height: auto; border-radius: 6px; }
figcaption { margin-top: .5em; color: #777e89; font-size: .9em; }
blockquote { margin: 1em 0; padding-left: 1em; border-left: 3px solid #e5eaef; color: #555; }
@media (prefers-color-scheme: dark) { body { color: #eaeff4; background: #171c23; } }
""".strip()


def _html_inline(node: dict[str, Any]) -> str:
    out: list[str] = []
    for child in _children(node):
        if child["type"] == "hardBreak":
            out.append("<br>")
            continue
        text = html.escape(child["text"])
        for mark in child.get("marks", []):
            open_tag, close_tag = _HTML_MARKS[mark["type"]](mark)
            text = open_tag + text + close_tag
        out.append(text)
    return "".join(out)


def _html_block(node: dict[str, Any], files: Files) -> str:
    kind = node["type"]
    inner = "".join(_html_block(c, files) for c in _children(node))
    if kind == "paragraph":
        return f"<p>{_html_inline(node)}</p>\n"
    if kind == "heading":
        level = node["attrs"]["level"]
        return f"<h{level}>{_html_inline(node)}</h{level}>\n"
    if kind == "figure":
        asset_id, caption = _figure(node)
        alt = html.escape(caption, quote=True)
        figcaption = f"<figcaption>{html.escape(caption)}</figcaption>" if caption else ""
        return f'<figure><img src="{html.escape(files[asset_id])}" alt="{alt}">{figcaption}</figure>\n'
    if kind == "horizontalRule":
        return "<hr>\n"
    if kind == "bulletList":
        return f"<ul>\n{inner}</ul>\n"
    if kind == "orderedList":
        start = node.get("attrs", {}).get("start", 1)
        return f'<ol start="{start}">\n{inner}</ol>\n' if start != 1 else f"<ol>\n{inner}</ol>\n"
    if kind == "listItem":
        return f"<li>{inner}</li>\n"
    if kind == "blockquote":
        return f"<blockquote>\n{inner}</blockquote>\n"
    return ""


def to_html(title: str, body: dict[str, Any], files: Files, cover: str | None = None) -> str:
    heading = html.escape(title.strip() or "未命名作品")
    meta = f'<meta property="og:image" content="{html.escape(cover)}">\n' if cover else ""
    content = "".join(_html_block(c, files) for c in _children(body))
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{heading}</title>\n{meta}<style>\n{_STYLE}\n</style>\n</head>\n"
        f"<body>\n<article>\n<h1>{heading}</h1>\n{content}</article>\n</body>\n</html>\n"
    )


# ---------------------------------------------------------------- helpers


def _trim(lines: list[str]) -> list[str]:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _squeeze(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
