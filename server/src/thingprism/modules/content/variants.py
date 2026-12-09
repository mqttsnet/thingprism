"""Platform versions as documents: plain lines of text plus an ordered list of pictures.

A variant is stored like any document (so drafts, revisions, history and exports work the same),
in a canonical shape: its figures first, in order, then one paragraph per line of text without
formatting. ``from_master`` turns a rich master document into that shape; ``post_text`` and
``images`` read it back.
"""

import uuid
from typing import Any

Node = dict[str, Any]


def _inline_text(node: Node) -> str:
    return "".join(c.get("text", "\n" if c["type"] == "hardBreak" else "") for c in node.get("content", ()))


def _lines(nodes: list[Node], prefix: str = "") -> list[list[str]]:
    """Blocks of lines (one block per paragraph-like node or list), figures left out."""
    blocks: list[list[str]] = []
    for node in nodes:
        kind = node["type"]
        if kind in {"paragraph", "heading"}:
            blocks.append([prefix + line for line in _inline_text(node).split("\n")])
        elif kind in {"bulletList", "orderedList"}:
            start = node.get("attrs", {}).get("start", 1)
            items: list[str] = []
            for index, item in enumerate(node.get("content", ())):
                marker = "• " if kind == "bulletList" else f"{start + index}. "
                for position, block in enumerate(_lines(item.get("content", []))):
                    for n, line in enumerate(block):
                        lead = marker if position == 0 and n == 0 else " " * len(marker)
                        items.append(prefix + lead + line)
            blocks.append(items)
        elif kind == "blockquote":
            blocks.extend(_lines(node.get("content", []), prefix))
    return blocks


def from_master(body: Node) -> Node:
    """A master document as a platform version: its pictures first, then its text as plain lines."""
    figures: list[Node] = []

    def collect(node: Node) -> None:
        if node["type"] == "figure":
            figures.append({"type": "figure", "attrs": dict(node["attrs"])})
        for child in node.get("content", ()):
            collect(child)

    collect(body)
    lines: list[str] = []
    for block in _lines(body.get("content", [])):
        if not any(line.strip() for line in block):
            continue
        if lines:
            lines.append("")
        lines.extend(block)
    return compose(lines, figures)


def compose(lines: list[str], figures: list[Node]) -> Node:
    paragraphs: list[Node] = [
        {"type": "paragraph", "content": [{"type": "text", "text": line}]} if line else {"type": "paragraph"}
        for line in lines
    ]
    return {"type": "doc", "content": [*figures, *(paragraphs or [{"type": "paragraph"}])]}


def post_text(body: Node) -> str:
    """The text of a platform version, line by line, without the pictures."""
    lines = [line for block in _lines(body.get("content", [])) for line in block]
    return "\n".join(lines).strip("\n")


def figures(body: Node) -> list[Node]:
    found: list[Node] = []

    def collect(node: Node) -> None:
        if node["type"] == "figure":
            found.append(node)
        for child in node.get("content", ()):
            collect(child)

    collect(body)
    return found


def image_ids(body: Node) -> list[uuid.UUID]:
    return [uuid.UUID(f["attrs"]["assetId"]) for f in figures(body)]


def with_text(body: Node, text: str) -> Node:
    """Keep the pictures, replace the text."""
    return compose(text.split("\n"), figures(body))
