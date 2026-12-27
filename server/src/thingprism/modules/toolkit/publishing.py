"""MCP servers that are also offered to other applications, through the gateway's ``/mcp``.

This server connects to them itself. One at an address can be reached from anywhere; one that is a
program would run right here, so that needs this server's own computer and a member who may run things
on it. Without that check an admin of one workspace could start programs on a server many people share.
"""

import uuid
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.errors import Conflict
from thingprism.integrations.toolkit.servers import Server
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.service import WorkspaceContext

from . import merging, sign_ins
from .models import ToolkitItem
from .reasons import reason


@dataclass(frozen=True, slots=True)
class PublicServer:
    item_id: uuid.UUID
    name: str
    server: Server
    """Complete, with its secret values."""
    off: frozenset[str]
    """Its tools that are switched off."""


def check(session: Session, ctx: WorkspaceContext, row: ToolkitItem) -> None:
    """Raises when it cannot be offered. The caller has checked ``toolkit.share``."""
    server = _complete(row)
    if server is None:
        raise Conflict.because(reason("toolkit_public_unknown"))
    if server.transport == "stdio":
        here = devices.local(session, ctx.workspace_id)
        if here is None or not _is_here(row, here.id):
            raise Conflict.because(reason("toolkit_public_docker"))
        devices.require_use(session, here.id, ctx.user.id, "run")


def public_servers(session: Session, workspace_id: uuid.UUID) -> list[PublicServer]:
    rows = session.scalars(
        select(ToolkitItem)
        .where(
            ToolkitItem.workspace_id == workspace_id,
            ToolkitItem.kind == "mcp",
            ToolkitItem.public.is_(True),
        )
        .order_by(ToolkitItem.name, ToolkitItem.id)
    ).all()
    here = devices.local(session, workspace_id) if rows else None
    found: list[PublicServer] = []
    for row in rows:
        server = _complete(row)
        if server is None:
            continue
        # Asked again: the computer may be gone since it was published.
        if server.transport == "stdio" and (here is None or not _is_here(row, here.id)):
            continue
        off = frozenset(tool["name"] for tool in row.tools if not tool.get("enabled", True))
        found.append(PublicServer(row.id, row.name, server, off))
    # Only now: renewing a sign-in commits and may take a moment.
    return [replace(one, server=sign_ins.with_sign_in(session, one.item_id, one.server)) for one in found]


def _complete(row: ToolkitItem) -> Server | None:
    known = merging.unseal(row) if row.kind == "mcp" else None
    return Server.from_dict(known) if known is not None else None


def _is_here(row: ToolkitItem, here: uuid.UUID) -> bool:
    return row.device_id is None or row.device_id == here
