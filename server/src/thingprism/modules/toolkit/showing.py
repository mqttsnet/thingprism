"""From rows to what the API answers."""

import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from thingprism.core.schemas import Reason
from thingprism.integrations.providers.registry import registry

from . import sign_ins
from .models import ToolkitDevice, ToolkitItem, ToolkitSettings, ToolkitState
from .schemas import (
    ToolkitItemDetail,
    ToolkitItemOut,
    ToolkitKind,
    ToolkitOrigin,
    ToolkitSourceOut,
    ToolkitStatus,
    ToolkitTool,
    ToolkitUpdate,
)

ORIGINS = {
    "own": "自己添加",
    "github": "GitHub",
    "team": "团队",
    "cc_switch": "CC Switch",
    "shared": "共用的技能文件夹",
    "builtin": "内置",
}
_KIND_ORDER = {"skill": 0, "mcp": 1, "rule": 2}


def origin(code: str) -> ToolkitOrigin:
    provider = registry.get(code)
    text = provider.descriptor.name if provider is not None else ORIGINS.get(code, code)
    return ToolkitOrigin(code=code, text=text)


def listed(
    session: Session,
    workspace_id: uuid.UUID,
    device_id: uuid.UUID,
    kind: ToolkitKind | None = None,
    *,
    team: bool = True,
) -> list[ToolkitItem]:
    """What is on this computer, and what the workspace has besides. ``team``: whether this member was
    given the workspace's own."""
    query = select(ToolkitItem).where(
        ToolkitItem.workspace_id == workspace_id,
        or_(ToolkitItem.device_id == device_id, ToolkitItem.device_id.is_(None)),
    )
    if kind is not None:
        query = query.where(ToolkitItem.kind == kind)
    rows = list(session.scalars(query))
    here = {(row.kind, row.name.lower()) for row in rows if row.device_id is not None}
    hidden = set(sources_off(session, workspace_id))
    shown = [
        row
        for row in rows
        if (row.device_id is not None or (team and (row.kind, row.name.lower()) not in here))
        and row.source not in hidden
    ]
    return sorted(shown, key=lambda row: (_KIND_ORDER.get(row.kind, 9), row.name.lower()))


def sources_off(session: Session, workspace_id: uuid.UUID) -> list[str]:
    row = session.get(ToolkitSettings, workspace_id)
    return list(row.sources_off) if row is not None else []


def states_of(session: Session, rows: Sequence[ToolkitItem]) -> dict[uuid.UUID, list[ToolkitState]]:
    out: dict[uuid.UUID, list[ToolkitState]] = defaultdict(list)
    ids = [row.id for row in rows]
    for state in session.scalars(select(ToolkitState).where(ToolkitState.item_id.in_(ids))):
        out[state.item_id].append(state)
    return out


def items(session: Session, rows: Sequence[ToolkitItem]) -> list[ToolkitItemOut]:
    states = states_of(session, rows)
    ours = sign_ins.signed_in(session, [row.id for row in rows if row.kind == "mcp"])
    return [item(row, states.get(row.id, []), signed_in=row.id in ours) for row in rows]


def item(row: ToolkitItem, states: Sequence[ToolkitState], *, signed_in: bool = False) -> ToolkitItemOut:
    order = {provider.id: place for place, provider in enumerate(registry.all())}
    on = sorted((s for s in states if s.enabled), key=lambda s: order.get(s.provider, 99))
    differs = next((s.provider for s in on if s.differs), None)
    status: ToolkitStatus = "ok"
    if row.status_reason is not None:
        status = "needs_login" if row.status_reason.code == "mcp_needs_login" else "failed"
    elif differs is not None:
        status = "differs"
    return ToolkitItemOut(
        id=row.id,
        kind=_kind(row),
        name=row.title if row.kind != "mcp" and row.title else row.name,
        description=row.description,
        source=origin(row.source),
        managed_by=origin(row.managed_by) if row.managed_by else None,
        version=row.version,
        update_to=row.update_to,
        enabled_for=[s.provider for s in on],
        fixed_for=[s.provider for s in on if s.fixed],
        status=status,
        status_reason=row.status_reason,
        differs_in=differs,
        tools=[ToolkitTool.model_validate(tool) for tool in row.tools],
        tokens=row.tokens,
        scripts=len(row.script_files),
        public=row.public,
        builtin=False,
        signed_in=signed_in,
        on_device=row.device_id is not None,
    )


def _kind(row: ToolkitItem) -> ToolkitKind:
    return "mcp" if row.kind == "mcp" else "rule" if row.kind == "rule" else "skill"


def detail(
    session: Session, row: ToolkitItem, text: str | None, *, private: bool = False
) -> ToolkitItemDetail:
    """``text``: a skill's SKILL.md, read from the computer just now. ``private``: it is on somebody else's
    computer, so commands, addresses and texts are left out. They name folders and say what one works on."""
    spec = row.spec or {}
    remote = spec.get("transport") in ("http", "sse")
    address = spec.get("url") if remote else " ".join([spec.get("command", ""), *(spec.get("args") or [])])
    secrets = [str(name).partition(".")[2] for name in spec.get("secrets") or []]
    return ToolkitItemDetail(
        **items(session, [row])[0].model_dump(),
        transport=("remote" if remote else "local") if spec else None,
        address=None if private else address or None,
        secret_label="、".join(secrets) or None,
        content=None if private else row.content if row.kind == "rule" else text,
        files=row.files,
        script_files=row.script_files,
        last_update=last_update(row, private=private),
    )


def last_update(row: ToolkitItem, *, private: bool = False) -> ToolkitUpdate | None:
    last = (row.origin or {}).get("last")
    if last is None:
        return None
    return ToolkitUpdate.model_validate({**last, "backup": None} if private else last)


def sources(session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID) -> list[ToolkitSourceOut]:
    place = session.get(ToolkitDevice, device_id)
    if place is None:
        return []
    off = set(sources_off(session, workspace_id))
    problems = {p["provider"]: Reason.model_validate(p["reason"]) for p in place.problems}
    return [
        ToolkitSourceOut(
            id=source["id"],
            name=origin(source["id"]).text,
            path=source["path"],
            count=source["count"],
            present=source["present"],
            enabled=source["id"] not in off,
            problem=problems.get(source["id"]),
        )
        for source in place.sources
    ]
