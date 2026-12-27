"""Who is connected over MCP, and what that lets them do.

There are two ways in. A member's access token acts as that member, with their role as it is now, and
only looks unless the token was made to change things. An application's key belongs to a program, not to
a person: it only ever looks, whatever the role of whoever connected it.
"""

import ipaddress
import uuid
from dataclasses import dataclass, replace

from sqlalchemy.orm import Session

from thingprism.modules.gateway import service as gateway
from thingprism.modules.gateway.service import Refused
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext

from .reasons import reason
from .schemas import Access


@dataclass(frozen=True, slots=True)
class Caller:
    ctx: WorkspaceContext
    access: Access
    ref_id: uuid.UUID
    """The token or the application, for the audit log."""
    name: str
    is_app: bool = False
    here: bool = False
    """The program runs on this very computer."""


def is_here(client_ip: str | None) -> bool:
    """Only a loopback address counts. In a container even the computer itself comes in through the
    container's network, and so does everybody else; nothing that changes things is offered there."""
    try:
        return ipaddress.ip_address(client_ip or "").is_loopback
    except ValueError:
        return False


def of_app(session: Session, app: gateway.Caller, client_ip: str | None) -> Caller:
    """Raises ``Refused``."""
    if not app.mcp:
        raise Refused(reason("gateway_no_mcp"), 403)
    user = identity.users_by_id(session, [app.user_id]).get(app.user_id) if app.user_id else None
    if user is None or workspace.role_of(session, app.workspace_id, user.id) is None:
        raise Refused(reason("mcp_app_owner_gone"), 403)
    ctx = workspace.context(session, app.workspace_id, user, Role.VIEWER)
    return Caller(ctx, Access.READ, app.app_id, app.name, is_app=True, here=is_here(client_ip))


def placed(caller: Caller, client_ip: str | None) -> Caller:
    return replace(caller, here=is_here(client_ip))
