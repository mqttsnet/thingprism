"""Rules: standing instructions a tool reads before every conversation.

Each tool has one file for them, which the user writes as well. Ours stand in it as blocks between
two marks, and nothing outside the marks is touched::

    <!-- thingprism:rule 0192f0c1 前端规范 -->
    用 Vue 3 和 TypeScript
    <!-- /thingprism:rule 0192f0c1 -->
"""

import hashlib
import re
from dataclasses import dataclass

from .base import ToolFiles
from .editing import EditFailed, change
from .places import Places

_BLOCK = re.compile(
    r"<!-- thingprism:rule (?P<id>[0-9a-f-]{8,36})(?: (?P<name>[^\n]*?))? -->\n"
    r"(?P<text>.*?)\n?<!-- /thingprism:rule (?P=id) -->\n?",
    re.DOTALL,
)
ID = re.compile(r"[0-9a-f-]{8,36}")


@dataclass(frozen=True, slots=True, kw_only=True)
class FoundRule:
    id: str
    name: str
    provider: str
    text: str

    @property
    def digest(self) -> str:
        return digest(self.text)


def digest(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def scan(places: Places, provider: str, files: ToolFiles) -> list[FoundRule]:
    if files.rules is None:
        return []
    try:
        text = (places.home / files.rules).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        raise EditFailed("toolkit_file_unreadable") from None
    return [
        FoundRule(id=found["id"], name=found["name"] or "", provider=provider, text=found["text"])
        for found in _BLOCK.finditer(text)
    ]


def write(places: Places, files: ToolFiles, id: str, name: str, text: str) -> None:
    """Add a rule, or bring it up to date where it stands."""
    if files.rules is None:
        raise EditFailed("toolkit_not_supported")
    if not ID.fullmatch(id):
        raise EditFailed("toolkit_bad_name")
    if not (places.home / files.home).is_dir():
        raise EditFailed("toolkit_tool_missing")
    title = " ".join(name.replace("--", "—").split())[:80]
    # A mark inside the text would end the block early.
    body = text.strip().replace("<!-- /thingprism:rule", "<!-- thingprism rule")
    block = f"<!-- thingprism:rule {id} {title} -->\n{body}\n<!-- /thingprism:rule {id} -->\n"

    def edit(old: str) -> str:
        for found in _BLOCK.finditer(old):
            if found["id"] == id:
                return old[: found.start()] + block + old[found.end() :]
        gap = "" if not old else "\n" if old.endswith("\n") else "\n\n"
        return old + gap + block

    change(places.home / files.rules, edit, places.backups)


def remove(places: Places, files: ToolFiles, id: str) -> None:
    if files.rules is None:
        return

    def edit(old: str) -> str:
        for found in _BLOCK.finditer(old):
            if found["id"] == id:
                before = old[: found.start()]
                # The empty line that came with it goes, too.
                before = before[:-1] if before.endswith("\n\n") else before
                return before + old[found.end() :]
        return old

    change(places.home / files.rules, edit, places.backups)
