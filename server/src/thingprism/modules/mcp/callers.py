"""Who is connected over MCP: an application, with its key. It sees what the person who connected it sees on
the pages, with their role as it is now. It only looks: nothing that changes something is offered here, since
the key belongs to a program and not to a person."""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from thingprism.modules.gateway import service as gateway
from thingprism.modules.gateway.service import Refused
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from .reasons import reason


@dataclass(frozen=True, slots=True)
class Caller:
    ctx: WorkspaceContext
    """Whoever connected the application."""
    app_id: uuid.UUID
    """For the audit log."""
    name: str


def of_app(session: Session, app: gateway.Caller) -> Caller:
    """Raises ``Refused``."""
    if not app.mcp:
        raise Refused(reason("gateway_no_mcp"), 403)
    ctx = workspace.member_context(session, app.workspace_id, app.user_id)
    if ctx is None:
        raise Refused(reason("mcp_app_owner_gone"), 403)
    return Caller(ctx, app.app_id, app.name)
