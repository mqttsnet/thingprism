"""Bringing the list in line with what a computer's files say.

The files decide: what is no longer there disappears from the list, what appeared is added, whoever
changed it. Only what was made here and is switched off everywhere stays although no file has it.
"""

import json
import uuid
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow

from .models import ToolkitDevice, ToolkitItem, ToolkitState

MADE_HERE = ("own", "github", "team")

_box: SecretBox | None = None


def configure(box: SecretBox) -> None:
    """Called once at start: complete servers of this computer are sealed before they are stored."""
    global _box
    _box = box


def seal(item_id: uuid.UUID, server: Mapping[str, Any]) -> str | None:
    if _box is None:
        return None
    return _box.seal(json.dumps(server, ensure_ascii=False), context=f"toolkit:{item_id}")


def unseal(item: ToolkitItem) -> dict[str, Any] | None:
    """The complete server, or ``None`` when it is not known here."""
    if _box is None or item.complete_sealed is None:
        return None
    try:
        return json.loads(_box.open(item.complete_sealed, context=f"toolkit:{item.id}"))
    except SecretUnreadable:
        return None


@dataclass(slots=True)
class _Has:
    """What the tools have of one thing."""

    entries: list[dict[str, Any]] = field(default_factory=list)

    @property
    def model(self) -> dict[str, Any]:
        """The entry that stands for all: in the most common form, and switched on if any is."""
        return min(self.entries, key=lambda e: (e.get("variant", 0), not e["enabled"]))


@dataclass(slots=True)
class Merged:
    added: list[uuid.UUID] = field(default_factory=list)
    changed: int = 0


def merge(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID, state: Mapping[str, Any]
) -> Merged:
    rows = {
        (row.kind, row.name if row.kind != "rule" else str(row.id)): row
        for row in session.scalars(select(ToolkitItem).where(ToolkitItem.device_id == device_id))
    }
    out = Merged()
    seen: set[uuid.UUID] = set()
    for kind, name, has in _things(state):
        row = rows.get((kind, name))
        if row is None:
            if kind == "rule":
                continue  # a block of another installation
            row = ToolkitItem(workspace_id=workspace_id, device_id=device_id, kind=kind, name=name, source="")
            session.add(row)
            session.flush()
            out.added.append(row.id)
        (_take_server if kind == "mcp" else _take_skill if kind == "skill" else _take_rule)(row, has)
        out.changed += _take_states(session, row, has)
        seen.add(row.id)
    for row in rows.values():
        if row.id in seen:
            continue
        if row.kind == "rule" or (row.kind == "mcp" and row.source in MADE_HERE and row.complete_sealed):
            out.changed += _take_states(session, row, _Has())
        else:
            session.delete(row)
            out.changed += 1
    place = session.get(ToolkitDevice, device_id)
    if place is None:
        place = ToolkitDevice(device_id=device_id, workspace_id=workspace_id)
        session.add(place)
    place.tools, place.sources = list(state.get("tools") or []), list(state.get("sources") or [])
    place.problems, place.synced_at = list(state.get("problems") or []), utcnow()
    session.flush()
    if out.added or out.changed:  # which tools have it is no part of the rows that are followed
        live.changed(session, workspace_id, "toolkit", permission="toolkit.read", device_id=device_id)
    return out


def _things(state: Mapping[str, Any]) -> list[tuple[str, str, _Has]]:
    found: dict[tuple[str, str], _Has] = defaultdict(_Has)
    for entry in state.get("mcp") or []:
        found["mcp", entry["name"]].entries.append(entry)
    for entry in state.get("skills") or []:
        found["skill", entry["name"]].entries.append(entry)
    for entry in state.get("rules") or []:
        found["rule", entry["id"]].entries.append({**entry, "enabled": True})
    return [(kind, name[:120], has) for (kind, name), has in found.items()]


def _take_server(row: ToolkitItem, has: _Has) -> None:
    model = has.model
    owner: str | None = model.get("managed_by")
    row.managed_by, row.source = owner, owner or row.source or model["provider"]
    if row.digest != model["digest"]:
        row.digest, row.spec = model["digest"], model["server"]
        if row.tools and row.checked_at is not None:
            row.checked_at = None  # another server now: what it can do is not known
    if (complete := model.get("complete")) and complete != unseal(row):
        # Sealing makes a new text each time: done without need, every look would seem a change.
        row.complete_sealed = seal(row.id, complete)
    off = next((set(e["tools_off"]) for e in has.entries if e.get("tools_off") is not None), None)
    if off is not None:
        row.tools = [{**tool, "enabled": tool["name"] not in off} for tool in row.tools]


def _take_skill(row: ToolkitItem, has: _Has) -> None:
    model = has.model
    if not (row.source in MADE_HERE and model["source"] in ("own", *MADE_HERE)):
        row.source = model["source"]
    row.managed_by = model.get("managed_by")
    row.title, row.description = model["title"][:120], model["description"][:500]
    row.version = (model["version"] or None) if row.origin is None else (model["version"] or row.version)
    row.files, row.script_files, row.digest = model["files"], model["script_files"], model["digest"]


def _take_rule(row: ToolkitItem, has: _Has) -> None:
    for entry in has.entries:  # somebody has edited the text in the tool's own file
        entry["variant"] = int(entry["digest"] != row.digest)


def _take_states(session: Session, row: ToolkitItem, has: _Has) -> int:
    wanted = {
        entry["provider"]: (bool(entry["enabled"]), bool(entry.get("fixed")), entry.get("variant", 0) > 0)
        for entry in has.entries
        if entry.get("provider")
    }
    known = {
        s.provider: (s.enabled, s.fixed, s.differs)
        for s in session.scalars(select(ToolkitState).where(ToolkitState.item_id == row.id))
    }
    if known == wanted:
        return 0
    session.execute(delete(ToolkitState).where(ToolkitState.item_id == row.id))
    for provider, (enabled, fixed, differs) in wanted.items():
        session.add(
            ToolkitState(item_id=row.id, provider=provider, enabled=enabled, fixed=fixed, differs=differs)
        )
    return 1
