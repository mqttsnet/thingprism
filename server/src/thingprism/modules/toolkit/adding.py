"""Adding something: what is in the text a member pasted, whether it works, and then taking it in."""

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit import github, skills
from thingprism.integrations.toolkit.editing import EditFailed
from thingprism.integrations.toolkit.mcp_paste import Pasted, read_paste
from thingprism.integrations.toolkit.servers import NAME, Server
from thingprism.integrations.toolkit.skills import NAME as SKILL_NAME
from thingprism.integrations.toolkit.skills import is_script
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from . import asking, merging, packages
from .applying import (
    audit_change,
    files_change,
    install,
    on_this_computer,
    probe,
    require_support,
    set_text,
    set_tools,
    shown,
    switch,
)
from .models import ToolkitItem
from .reasons import reason
from .schemas import ToolkitCheckIn, ToolkitChoice, ToolkitItemIn, ToolkitItemOut, ToolkitPreview, ToolkitTool

# ------------------------------------------------------------------ looking before adding


def check(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitCheckIn, transport: Any
) -> ToolkitPreview:
    """What is in the text, and whether it works. A server is started once on the computer."""
    match data.kind:
        case "rule":
            return _preview("rule", "", data.text.strip()[:500])
        case "skill":
            return _check_skill(session, ctx, device_id, data.text, transport)
        case _:
            return _check_server(session, ctx, device_id, data.text)


def _preview(kind: Any, name: str, description: str = "", **more: Any) -> ToolkitPreview:
    values = {"tools": [], "tokens": None, "scripts": 0, "problem": None, "choices": [], **more}
    return ToolkitPreview(kind=kind, name=name, description=description, **values)


def _check_server(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, text: str) -> ToolkitPreview:
    try:
        pasted = _read_servers(text)
    except EditFailed as exc:
        return _preview("mcp", "", problem=reason(exc.code))
    if len(pasted) > 1:
        choices = [
            ToolkitChoice(name=p.name, description=_address(p.server), text=_as_text(p)) for p in pasted
        ]
        why = reason("toolkit_many_found", count=len(pasted))
        return _preview("mcp", "", problem=why, choices=choices)
    (one,) = pasted
    with hiding(*one.server.secrets.values()):
        found = probe(session, ctx, device_id, one.server)
    why = Reason.model_validate(found["reason"]) if found.get("reason") else None
    tools = [
        ToolkitTool(name=t["name"], description=t.get("description") or "") for t in found.get("tools") or []
    ]
    return _preview(
        "mcp", one.name, found.get("title") or "", tools=tools, tokens=found.get("tokens"), problem=why
    )


def _read_servers(text: str) -> list[Pasted]:
    readers = [p.toolkit.mcp.entry.read for p in registry.all() if p.toolkit is not None and p.toolkit.mcp]
    return read_paste(text, readers)


def _as_text(pasted: Pasted) -> str:
    server = pasted.server
    entry: dict[str, Any] = {"command": server.command, "args": list(server.args), "env": dict(server.env)}
    if server.url:
        entry = {"type": server.transport, "url": server.url, "headers": dict(server.headers)}
    return json.dumps({"mcpServers": {pasted.name: entry}}, ensure_ascii=False)


def _address(server: Server) -> str:
    shown = server.without_secrets()
    return shown["url"] or " ".join([shown["command"], *shown["args"]])


def _check_skill(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, text: str, transport: Any
) -> ToolkitPreview:
    place = github.read_address(text)
    if place is None or text.strip().startswith(("/", "~", ".")):
        result = asking.ask(session, ctx, device_id, "toolkit_scan", {"check": {"folder": text.strip()}})
        found = result.get("skill")
        if not isinstance(found, dict):
            return _preview("skill", "", problem=Reason.model_validate(result["reason"]))
        return _preview("skill", found["name"], found["description"], scripts=len(found["script_files"]))
    session.commit()  # GitHub may take its time
    try:
        repository = github.take(place, transport=transport)
        skills = repository.skills()
        if not skills:
            return _preview("skill", "", problem=reason("toolkit_no_skill"))
        if len(skills) > 1:
            base = f"https://github.com/{place.repo}/tree/{place.ref or repository.commit}"
            choices = [
                ToolkitChoice(name=s.name, description=s.description, text=f"{base}/{s.path}")
                for s in skills[:200]
            ]
            why = reason("toolkit_many_found", count=len(skills))
            return _preview("skill", "", problem=why, choices=choices)
        scripts = sum(is_script(name) for name in repository.files(skills[0].path))
    except EditFailed as exc:
        return _preview("skill", "", problem=reason(exc.code))
    return _preview("skill", skills[0].name, skills[0].description, scripts=scripts)


# ------------------------------------------------------------------ adding


def add(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitItemIn, transport: Any
) -> ToolkitItemOut:
    if data.share:
        workspace.require(ctx, "toolkit.share")
    if not data.share or data.enabled_for:
        asking.require_own(session, ctx, device_id)
    for provider in data.enabled_for:
        require_support(provider, data.kind)
    make = {"mcp": _new_server, "skill": _new_skill, "rule": _new_rule}[data.kind]
    row = make(session, ctx, device_id, data, transport)
    audit_change(session, ctx, "toolkit.installed", row)
    if row.device_id is None and data.enabled_for:
        row = on_this_computer(session, ctx, row, device_id)
    if row.device_id is not None:
        switch(session, ctx, row, dict.fromkeys(data.enabled_for, True))
        row = session.get_one(ToolkitItem, row.id)
        if data.tools is not None and any(not tool.enabled for tool in data.tools):
            set_tools(session, ctx, row, data.tools)
    return shown(session, row)


def _new(
    ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitItemIn, name: str, source: str
) -> ToolkitItem:
    return ToolkitItem(
        workspace_id=ctx.workspace_id,
        device_id=None if data.share else device_id,
        kind=data.kind,
        name=name,
        source="team" if data.share else source,
    )


def _check_free(session: Session, ctx: WorkspaceContext, row: ToolkitItem) -> None:
    query = select(ToolkitItem.id).where(
        ToolkitItem.workspace_id == ctx.workspace_id,
        ToolkitItem.kind == row.kind,
        ToolkitItem.name == row.name,
        ToolkitItem.device_id.is_(None) if row.device_id is None else ToolkitItem.device_id == row.device_id,
    )
    if session.scalar(query) is not None:
        raise Conflict.because(reason("toolkit_exists", name=row.name))


def _new_server(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitItemIn, transport: Any
) -> ToolkitItem:
    try:
        pasted = _read_servers(data.text)
    except EditFailed as exc:
        raise AppError.because(reason(exc.code)) from None
    if len(pasted) != 1:
        raise Conflict.because(reason("toolkit_many_found", count=len(pasted)))
    name = (data.name or pasted[0].name).strip()
    if not NAME.fullmatch(name):
        raise AppError.because(reason("toolkit_bad_name"))
    server = pasted[0].server
    row = _new(ctx, device_id, data, name, "own")
    _check_free(session, ctx, row)
    row.spec, row.digest = server.without_secrets(), server.digest
    row.tools = [tool.model_dump() for tool in data.tools or []]
    row.checked_at = utcnow() if data.tools else None
    session.add(row)
    session.flush()
    row.complete_sealed = merging.seal(row.id, server.as_dict())
    session.flush()
    return row


def _new_skill(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitItemIn, transport: Any
) -> ToolkitItem:
    place = github.read_address(data.text)
    folder = data.text.strip()
    if place is None or folder.startswith(("/", "~", ".")):
        if data.share:
            raise AppError("给团队用的技能要从 GitHub 添加", code="toolkit_share_from_github")
        payload = {"check": {"folder": folder}}
        about = asking.ask(session, ctx, device_id, "toolkit_scan", payload)
        if not isinstance(about.get("skill"), dict):
            raise AppError.because(Reason.model_validate(about["reason"]))
        name = _skill_name(data.name or about["skill"]["name"])
        row = _new(ctx, device_id, data, name, "own")
        _check_free(session, ctx, row)
        return install(session, ctx, row, {"op": "install", "name": name, "folder": folder})
    session.commit()
    try:
        repository = github.take(place, transport=transport)
        found = repository.skills()
        if len(found) != 1:
            why = reason("toolkit_many_found", count=len(found)) if found else reason("toolkit_no_skill")
            raise Conflict.because(why)
        files = repository.files(found[0].path)
    except EditFailed as exc:
        raise AppError.because(reason(exc.code)) from None
    name = _skill_name(data.name or found[0].name)
    row = _new(ctx, device_id, data, name, "github")
    _check_free(session, ctx, row)
    row.origin = {
        "repo": place.repo,
        "path": found[0].path,
        "ref": place.ref,
        "commit": repository.commit,
        "installed": skills.fingerprints(files),
    }
    row.version = found[0].version or repository.commit[:7]
    row.description = found[0].description
    if data.share:
        row.package, row.files = packages.save(files), sorted(files)
        session.add(row)
        session.flush()
        return row
    return install(session, ctx, row, files_change(name, files))


def _skill_name(wanted: str) -> str:
    name = "-".join(wanted.split())
    if not SKILL_NAME.fullmatch(name) or name.startswith("."):
        raise AppError.because(reason("toolkit_bad_name"))
    return name


def _new_rule(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitItemIn, transport: Any
) -> ToolkitItem:
    row = _new(ctx, device_id, data, " ".join((data.name or "").split()) or data.text.strip()[:20], "own")
    set_text(row, data.text)
    session.add(row)
    session.flush()
    return row
