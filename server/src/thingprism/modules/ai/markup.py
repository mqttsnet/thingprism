"""Turn a model reply (plain text or light Markdown) into document nodes.

Only what the document format supports is produced: paragraphs, level 2–3 headings, bullet and
ordered lists, quotes, rules, and bold / italic / link marks. Anything else stays as text.
"""

import re
from typing import Any

Node = dict[str, Any]

_FENCE = re.compile(r"^\s*```")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET = re.compile(r"^\s*[-*+•]\s+(.*)$")
_ORDERED = re.compile(r"^\s*(\d{1,4})[.、)）]\s*(.+)$")
_QUOTE = re.compile(r"^\s*>\s?(.*)$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_INLINE = re.compile(
    r"\*\*(?P<b>.+?)\*\*"
    r"|__(?P<b2>.+?)__"
    r"|\[(?P<lt>[^\]]+)\]\((?P<lu>https?://[^)\s]+)\)"
    r"|`(?P<code>[^`]+)`"
    r"|(?<![*\w])\*(?P<i>[^*\s](?:[^*]*[^*\s])?)\*(?!\*)"
)


def clean_reply(text: str) -> str:
    """Drop a code fence wrapped around the whole reply and surrounding blank lines."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n")
    if len(lines) >= 2 and _FENCE.match(lines[0]) and _FENCE.match(lines[-1]):
        lines = lines[1:-1]
    return "\n".join(lines).strip()


def inline_nodes(text: str) -> list[Node]:
    """Inline content for a selection inside one paragraph: lines joined by hard breaks."""
    nodes: list[Node] = []
    lines = [_strip_block_markers(line) for line in clean_reply(text).split("\n")]
    lines = [line for line in lines if line.strip()]
    for index, line in enumerate(lines):
        if index:
            nodes.append({"type": "hardBreak"})
        nodes.extend(_inline(line.strip()))
    return nodes


def block_nodes(text: str) -> list[Node]:
    blocks: list[Node] = []
    current_list: Node | None = None
    quote: Node | None = None

    def close() -> None:
        nonlocal current_list, quote
        current_list = None
        quote = None

    for raw in clean_reply(text).split("\n"):
        if _FENCE.match(raw):
            continue
        line = raw.rstrip()
        if not line.strip():
            close()
            continue
        if _RULE.match(line):
            close()
            blocks.append({"type": "horizontalRule"})
            continue
        if match := _HEADING.match(line):
            close()
            level = 2 if len(match[1]) <= 2 else 3
            content = _inline(match[2])
            blocks.append(
                {"type": "heading", "attrs": {"level": level}, **({"content": content} if content else {})}
            )
            continue
        list_type = None
        item_text = ""
        if match := _BULLET.match(line):
            list_type, item_text = "bulletList", match[1]
        elif match := _ORDERED.match(line):
            list_type, item_text = "orderedList", match[2]
        if list_type:
            quote = None
            if current_list is None or current_list["type"] != list_type:
                current_list = {"type": list_type, "content": []}
                if list_type == "orderedList" and (start := int(_ORDERED.match(line)[1])) != 1:  # type: ignore[index]
                    current_list["attrs"] = {"start": start}
                blocks.append(current_list)
            current_list["content"].append({"type": "listItem", "content": [_paragraph(item_text)]})
            continue
        if match := _QUOTE.match(line):
            current_list = None
            if quote is None:
                quote = {"type": "blockquote", "content": []}
                blocks.append(quote)
            if match[1].strip():
                quote["content"].append(_paragraph(match[1]))
            continue
        close()
        blocks.append(_paragraph(line.strip()))
    return [b for b in blocks if b["type"] != "blockquote" or b["content"]]


def _strip_block_markers(line: str) -> str:
    for pattern, group in ((_HEADING, 2), (_BULLET, 1), (_ORDERED, 2), (_QUOTE, 1)):
        if match := pattern.match(line):
            return match[group]
    return line


def _paragraph(text: str) -> Node:
    content = _inline(text.strip())
    return {"type": "paragraph", "content": content} if content else {"type": "paragraph"}


def _inline(text: str) -> list[Node]:
    nodes: list[Node] = []
    position = 0
    for match in _INLINE.finditer(text):
        if match.start() > position:
            nodes.append({"type": "text", "text": text[position : match.start()]})
        if match["b"] or match["b2"]:
            nodes.append({"type": "text", "text": match["b"] or match["b2"], "marks": [{"type": "bold"}]})
        elif match["lt"]:
            nodes.append(
                {
                    "type": "text",
                    "text": match["lt"],
                    "marks": [{"type": "link", "attrs": {"href": match["lu"]}}],
                }
            )
        elif match["code"]:
            nodes.append({"type": "text", "text": match["code"]})
        else:
            nodes.append({"type": "text", "text": match["i"], "marks": [{"type": "italic"}]})
        position = match.end()
    if position < len(text):
        nodes.append({"type": "text", "text": text[position:]})
    return [n for n in nodes if n.get("text")]


_LABEL = re.compile(r"^\s*[*#>\s]*(标题|正文|话题|标签)\s*[*]*\s*[:：]\s*[*]*\s*(.*)$")
_DECORATION = re.compile(r"^\s*#{1,6}\s+|\*\*|__")
_TAG_SPLIT = re.compile(r"[\s,，、;；]+")


def parse_adapted(reply: str) -> tuple[str | None, str, list[str]]:
    """Split a reply to ``adapt`` into (title, text, topics).

    The model is asked for ``标题：…`` / ``正文：`` / ``话题：…``; replies that skip the labels are
    taken as text only. Markdown headings and bold markers are removed: platforms show plain text.
    """
    title: str | None = None
    tags: list[str] = []
    body: list[str] = []
    section = "text"
    labelled = False
    for raw in clean_reply(reply).split("\n"):
        match = _LABEL.match(raw)
        if match:
            labelled = True
            label, rest = match.group(1), match.group(2).strip()
            if label == "标题":
                title = _DECORATION.sub("", rest).strip() or title
                section = "title"
            elif label == "正文":
                section = "text"
                if rest:
                    body.append(_DECORATION.sub("", rest))
            else:
                section = "tags"
                tags.extend(_tags(rest))
            continue
        if section == "tags":
            tags.extend(_tags(raw))
        elif section == "title" and not raw.strip():
            continue
        else:
            section = "text"
            body.append(_DECORATION.sub("", raw).rstrip())
    text = "\n".join(body).strip("\n")
    if not labelled:
        title = None
    return title, text, list(dict.fromkeys(tags))[:30]


def _tags(value: str) -> list[str]:
    found = []
    for item in _TAG_SPLIT.split(value):
        tag = item.strip().strip("#＃").strip()
        if tag and len(tag) <= 20:
            found.append(tag)
    return found
