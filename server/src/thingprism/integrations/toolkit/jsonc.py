"""Changing one entry of a JSON file and leaving every other character alone.

The tools' settings are written by people and by several programs: they have an order, an indentation
and sometimes comments. Parsing and writing the whole file would lose part of that, so only the text
of the entry itself is replaced. Comments and trailing commas (JSONC) are understood.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

_SPACE = re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/)*", re.DOTALL)
_DECODER = json.JSONDecoder()
MAX_DEPTH = 200


class NotJson(ValueError):
    """The file is not what it should be; it is left as it is."""


@dataclass(frozen=True, slots=True)
class _Member:
    key: str
    start: int
    """Where the key begins."""
    value: int
    end: int


def loads(text: str) -> Any:
    """The value of a JSON text with comments. An empty file is an empty object."""
    start = _skip(text, 0)
    if start == len(text):
        return {}
    value, end = _value(text, start, 0)
    if _skip(text, end) != len(text):
        raise NotJson("text after the end")
    return value


def set_entry(text: str, path: tuple[str, ...], value: Any) -> str:
    """The text with ``value`` at ``path``, whose parents are created when missing."""
    if not text.strip():
        text = "{}\n"
    start = _skip(text, 0)
    for depth, key in enumerate(path):
        members = list(_members(text, start))
        found = next((member for member in members if member.key == key), None)
        rest = path[depth + 1 :]
        if found is None:
            new: Any = value
            for name in reversed(rest):
                new = {name: new}
            return _insert(text, start, members, key, new)
        if not rest:
            indent = _indent_before(text, found.start)
            return text[: found.value] + _dump(value, indent, _step(text)) + text[found.end :]
        if text[found.value] != "{":
            raise NotJson(f"{key} is not an object")
        start = found.value
    raise ValueError("an empty path")


def remove_entry(text: str, path: tuple[str, ...]) -> str:
    """The text without the entry at ``path``; unchanged when there is none."""
    start = _skip(text, 0)
    if start == len(text):
        return text
    for depth, key in enumerate(path):
        members = list(_members(text, start))
        place = next((i for i, member in enumerate(members) if member.key == key), None)
        if place is None:
            return text
        member = members[place]
        if depth < len(path) - 1:
            if text[member.value] != "{":
                return text
            start = member.value
            continue
        if place + 1 < len(members):  # up to the next one, which takes its place
            return text[: member.start] + text[members[place + 1].start :]
        begin = members[place - 1].end if place else start + 1
        end = member.end
        if (comma := _skip(text, end)) < len(text) and text[comma] == ",":
            end = comma + 1
        return text[:begin] + text[end:] if place else text[:begin] + text[end:].lstrip(" \t\r\n")
    raise ValueError("an empty path")


# ------------------------------------------------------------------ writing


def _insert(text: str, start: int, members: list[_Member], key: str, value: Any) -> str:
    step = _step(text)
    if members:
        last = members[-1]
        indent = _indent_before(text, last.start)
        one_line = "\n" not in text[start : last.start]
        entry = f"{json.dumps(key, ensure_ascii=False)}: {_dump(value, indent, step)}"
        gap = " " if one_line else f"\n{indent}"
        return f"{text[: last.end]},{gap}{entry}{_without_comma(text, last.end)}"
    outer = _indent_before(text, start)
    indent = outer + step
    entry = f"{json.dumps(key, ensure_ascii=False)}: {_dump(value, indent, step)}"
    close = text.index("}", _skip(text, start + 1))
    inside = text[start + 1 : close].rstrip()  # a comment, at most
    return f"{text[: start + 1]}{inside}\n{indent}{entry}\n{outer}{text[close:]}"


def _without_comma(text: str, end: int) -> str:
    """What follows the last entry; its own trailing comma would now be the second one."""
    comma = _skip(text, end)
    if comma < len(text) and text[comma] == ",":
        return text[end:comma] + text[comma + 1 :]
    return text[end:]


def _dump(value: Any, indent: str, step: str) -> str:
    lines = json.dumps(value, ensure_ascii=False, indent=step or None).split("\n")
    return f"\n{indent}".join(lines)


def _indent_before(text: str, place: int) -> str:
    """The white space at the beginning of the line."""
    line = text[text.rfind("\n", 0, place) + 1 : place]
    return line[: len(line) - len(line.lstrip(" \t"))]


def _step(text: str) -> str:
    """One level of indentation, as the file has it."""
    found = re.search(r"\{\s*?\n([ \t]+)\S", text)
    return found[1] if found and len(found[1]) <= 8 else "  "


# ------------------------------------------------------------------ reading


def _skip(text: str, place: int) -> int:
    found = _SPACE.match(text, place)
    return found.end() if found else place


def _members(text: str, start: int) -> Iterator[_Member]:
    if start >= len(text) or text[start] != "{":
        raise NotJson("not an object")
    place = _skip(text, start + 1)
    while True:
        if place >= len(text):
            raise NotJson("the object does not end")
        if text[place] == "}":
            return
        begin = place
        key, place = _string(text, place)
        place = _skip(text, place)
        if text[place : place + 1] != ":":
            raise NotJson("a colon is missing")
        value = _skip(text, place + 1)
        _, end = _value(text, value, 0)
        yield _Member(key, begin, value, end)
        place = _skip(text, end)
        if text[place : place + 1] == ",":
            place = _skip(text, place + 1)
        elif text[place : place + 1] != "}":
            raise NotJson("a comma is missing")


def _string(text: str, place: int) -> tuple[str, int]:
    if text[place : place + 1] != '"':
        raise NotJson("a name is missing")
    try:
        return _DECODER.raw_decode(text, place)
    except ValueError:
        raise NotJson("a text does not end") from None


def _value(text: str, place: int, depth: int) -> tuple[Any, int]:
    """The value that begins at ``place`` and where it ends."""
    try:
        return _DECODER.raw_decode(text, place)  # fast, and right unless there are comments in it
    except RecursionError:
        raise NotJson("nested too deeply") from None
    except ValueError:
        pass
    if depth > MAX_DEPTH or place >= len(text):
        raise NotJson("not a value")
    if text[place] == "{":
        found: dict[str, Any] = {}
        end = place + 1
        for member in _members(text, place):
            found[member.key], end = _value(text, member.value, depth + 1)
            end = _skip(text, end)
            end = _skip(text, end + 1) if text[end] == "," else end
        end = _skip(text, end)
        return found, end + 1
    if text[place] == "[":
        items: list[Any] = []
        place = _skip(text, place + 1)
        while text[place : place + 1] != "]":
            item, place = _value(text, place, depth + 1)
            items.append(item)
            place = _skip(text, place)
            if text[place : place + 1] == ",":
                place = _skip(text, place + 1)
            elif text[place : place + 1] != "]":
                raise NotJson("a comma is missing")
        return items, place + 1
    raise NotJson("not a value")
