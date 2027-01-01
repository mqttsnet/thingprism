"""Changes on a member's computer: what is sent, and what came of it. Shared by adding and changing."""

import base64
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.errors import AppError, Conflict
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, trace
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit import rules
from thingprism.integrations.toolkit.servers import Server
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from . import asking, merging, packages, showing, sign_ins
from .models import ToolkitItem
from .reasons import reason
from .schemas import ToolkitItemOut, ToolkitTool


def require_support(provider: str, kind: str) -> None:
    """Raises when the tool has nothing of this kind."""
    found = registry.get(provider)
    supports = found.toolkit.supports if found is not None and found.toolkit is not None else ()
    if {"skill": "skills", "mcp": "mcp", "rule": "rules"}[kind] not in supports:
        raise Conflict.because(reason("toolkit_not_supported"))


def apply(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    changes: Sequence[dict[str, Any]],
    *,
    label: str = "",
) -> list[dict[str, Any]]:
    """What the computer says of each. Raises the first thing that went wrong."""
    answers = _answers(session, ctx, device_id, changes, label=label)
    for why, _ in answers:
        if why is not None:
            raise Conflict.because(why)
    return [result for _, result in answers]


def apply_each(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    changes: Sequence[dict[str, Any]],
    *,
    label: str = "",
) -> list[Reason | None]:
    return [why for why, _ in _answers(session, ctx, device_id, changes, label=label)]


def _answers(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    changes: Sequence[dict[str, Any]],
    *,
    label: str,
) -> list[tuple[Reason | None, dict[str, Any]]]:
    refs = {"device_id": device_id}
    ws = ctx.workspace_id
    one = trace("toolkit.apply", f"修改「{label}」", workspace_id=ws, refs=refs, params={"name": label})
    several = trace("toolkit.apply_several", "修改技能、MCP 和指令", workspace_id=ws, refs=refs)
    with one if label else several:
        answer = asking.ask(session, ctx, device_id, "toolkit_apply", {"changes": list(changes)})
        out: list[tuple[Reason | None, dict[str, Any]]] = []
        for change, result in zip(changes, answer.get("results") or [], strict=True):
            why = Reason.model_validate(result["reason"]) if result.get("reason") else None
            if why is not None:
                what = {"name": change.get("name"), "provider": change.get("provider")}
                event(
                    why.code,
                    why.text,
                    level="warn",
                    workspace_id=ws,
                    detail=what,
                    params=why.params,
                    reason=why,
                )
            out.append((why, result))
        return out


def probe(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, server: Server) -> dict[str, Any]:
    """Whether it works and what it can do. A program is started on the member's own computer. One at an
    address can be looked at without having a computer."""
    if server.transport != "stdio" and not asking.is_own(session, ctx, device_id):
        session.commit()  # it may take its time
        return sign_ins.look_from_here(server)
    payload = {"check": {"server": server.as_dict(), "name": "x"}}
    found = asking.ask(session, ctx, device_id, "toolkit_scan", payload).get("found") or [{}]
    return found[0]


def files_change(name: str, files: dict[str, bytes]) -> dict[str, Any]:
    packed = {path: base64.b64encode(data).decode() for path, data in files.items()}
    return {"op": "install", "name": name, "files": packed}


def install(session: Session, ctx: WorkspaceContext, row: ToolkitItem, change: dict[str, Any]) -> ToolkitItem:
    """The row is written first, so that the answer finds it and does not take the skill for a new one."""
    session.add(row)
    session.flush()
    assert row.device_id is not None  # noqa: S101 - the callers install on a computer
    try:
        apply(session, ctx, row.device_id, [change])
    except AppError:
        if session.get(ToolkitItem, row.id) is not None and not row.digest:
            session.delete(row)
            session.commit()
        raise
    return row


def on_this_computer(
    session: Session, ctx: WorkspaceContext, item: ToolkitItem, device_id: uuid.UUID
) -> ToolkitItem:
    """The computer's own copy of something of the workspace."""
    if item.device_id is not None:
        return item
    query = select(ToolkitItem).where(
        ToolkitItem.device_id == device_id, ToolkitItem.kind == item.kind, ToolkitItem.name == item.name
    )
    if (known := session.scalar(query)) is not None:
        return known
    copy = ToolkitItem(
        workspace_id=item.workspace_id, device_id=device_id, kind=item.kind, name=item.name, source="team"
    )
    for name in ("title", "description", "origin", "version", "content", "spec", "digest", "tools", "tokens"):
        setattr(copy, name, getattr(item, name))
    if copy.origin is not None:
        copy.origin = {name: value for name, value in copy.origin.items() if name != "last"}
    if item.kind == "skill" and item.package:
        copy.digest = None
        return install(session, ctx, copy, files_change(item.name, packages.load(item.package)))
    session.add(copy)
    session.flush()
    if (server := merging.unseal(item)) is not None:
        copy.complete_sealed = merging.seal(copy.id, server)
    session.flush()
    return copy


def switch(session: Session, ctx: WorkspaceContext, row: ToolkitItem, wanted: dict[str, bool]) -> None:
    if not wanted or row.device_id is None:
        return
    changes = [change_for(row, provider, on) for provider, on in wanted.items()]
    apply(session, ctx, row.device_id, changes, label=row.title or row.name)


def change_for(row: ToolkitItem, provider: str, on: bool) -> dict[str, Any]:
    if row.kind == "rule":
        text = {"id": str(row.id), "name": row.name, "text": row.content or ""}
        return {"op": "rule", "provider": provider, "enabled": on, **text}
    change: dict[str, Any] = {
        "op": "switch", "kind": row.kind, "name": row.name, "provider": provider, "enabled": on,
    }  # fmt: skip
    # What was added here is known completely; anything else is copied on the computer.
    if on and row.kind == "mcp" and row.source in merging.MADE_HERE and (server := merging.unseal(row)):
        change["server"] = server
    return change


def set_tools(
    session: Session, ctx: WorkspaceContext, row: ToolkitItem, tools: Sequence[ToolkitTool]
) -> None:
    off = [tool.name for tool in tools if not tool.enabled]
    row.tools = [{**known, "enabled": known["name"] not in off} for known in row.tools]
    session.flush()
    if row.device_id is not None:
        apply(session, ctx, row.device_id, [{"op": "tools", "name": row.name, "off": off}], label=row.name)


def shown(session: Session, row: ToolkitItem) -> ToolkitItemOut:
    session.refresh(row)
    return showing.items(session, [row])[0]


def set_text(row: ToolkitItem, text: str) -> None:
    """The text of a rule, and what follows from it."""
    text = text.strip()
    if not text:
        raise AppError.because(reason("toolkit_no_text"))
    row.content, row.digest, row.description = text, rules.digest(text), " ".join(text.split())[:200]


def audit_change(
    session: Session, ctx: WorkspaceContext, action: str, row: ToolkitItem, **details: Any
) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="toolkit_item",
        target_id=row.id,
        target_label=row.title or row.name,
        details={"kind": row.kind, "shared": row.device_id is None, **details},
    )
