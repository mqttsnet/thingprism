import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service
from .schemas import AuditGroup, AuditPage, AuditSource, SecurityEventPage, SecurityGroup

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["audit"])
security = APIRouter(tags=["security"], responses=ERROR_RESPONSES)
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


@router.get("/audit", operation_id="listAuditEvents")
def list_events(
    ctx: Admin,
    session: DB,
    group: AuditGroup | None = None,
    account_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    source: AuditSource | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditPage:
    """The workspace's audit log, newest first. Admins only. ``source`` keeps what members did on the
    pages (``member``) or what was done through the AI assistant, a schedule or MCP."""
    return service.list_events(
        session,
        ctx,
        group=group,
        account_id=account_id,
        actor_id=actor_id,
        source=source,
        limit=limit,
        offset=offset,
    )


@security.get("/api/admin/security-events", operation_id="listSecurityEvents")
def list_security_events(
    _: identity.SuperAdmin,
    session: DB,
    group: SecurityGroup | None = None,
    user_id: uuid.UUID | None = None,
    ip: Annotated[str | None, Query(max_length=45)] = None,
    failures: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SecurityEventPage:
    """The installation's security log, newest first: sign-ins (and failed attempts), second
    factors, sessions and user administration. Super admins only. ``failures`` keeps only failed
    sign-ins and second-factor checks."""
    return service.list_security_events(
        session, group=group, user_id=user_id, ip=ip, failures=failures, limit=limit, offset=offset
    )


@security.get("/api/auth/activity", operation_id="listMyActivity")
def my_activity(
    user: identity.CurrentUser,
    session: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SecurityEventPage:
    """Security events about the current user's account, newest first."""
    return service.user_activity(session, user.id, limit=limit, offset=offset)
