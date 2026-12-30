"""Who may see and use a pool. A launch pool belongs to one person. Gateway pools are the workspace's:
for admins, and for members they were shared with (``modules.sharing``), up to their tokens of the month."""

import uuid

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import Forbidden
from thingprism.modules.sharing import service as sharing
from thingprism.modules.usage import service as usage
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .deciding import PoolNotFound, get
from .models import Pool


def admin(ctx: WorkspaceContext) -> bool:
    return "pools.manage" in workspace.permissions_of(ctx)


def given(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
    """The pools that were shared with this member."""
    return sharing.targets(session, ctx.workspace_id, ctx.user.id, "pool")


def open_to(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, pool_id: uuid.UUID) -> bool:
    """Whether this member may use a pool of the workspace right now, for what goes on without them: an
    application they made keeps asking after the pool was taken back."""
    role = workspace.member_ids(session, workspace_id).get(user_id)
    if role is None or ROLE_RANK[role] < ROLE_RANK[Role.MEMBER]:
        return False
    return ROLE_RANK[role] >= ROLE_RANK[Role.ADMIN] or pool_id in sharing.targets(
        session, workspace_id, user_id, "pool"
    )


def visible(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID) -> Pool:
    """The pool, unless this member is not to know of it."""
    pool = get(session, ctx.workspace_id, pool_id)
    if pool.owner_id is not None:
        seen = pool.owner_id == ctx.user.id
    else:
        seen = admin(ctx) or pool.id in given(session, ctx)
    if not seen:
        raise PoolNotFound("号池不存在")
    return pool


def require_use(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID) -> Pool:
    """The pool, unless this member may not start anything with it now."""
    pool = visible(session, ctx, pool_id)
    if pool.owner_id is None:
        why = usage.limit_reached(session, ctx.workspace_id, ctx.user.id, utcnow())
        if why is not None:
            raise Forbidden.because(why)
    return pool
