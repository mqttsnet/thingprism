"""Workspaces, memberships and the first-run setup.

Workspace-scoped routes use ``require_role(Role.X)`` and receive a ``WorkspaceContext``;
every query in other modules filters by ``ctx.workspace_id`` (rule R6).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import DB
from thingprism.core.errors import Forbidden, NotFound
from thingprism.core.security import tokens_match
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import NewUser, UserOut

from .models import Membership, Workspace
from .schemas import ROLE_RANK, Role, SetupIn, WorkspaceOut


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    workspace_id: uuid.UUID
    user: UserOut
    role: Role


def run_setup(session: Session, data: SetupIn, expected_token: str | None) -> UserOut:
    """Create the first owner and the default workspace. Only allowed while no user exists."""
    if identity.has_users(session):
        raise Forbidden("工作台已完成初始化", code="setup_done")
    if not expected_token or not tokens_match(expected_token, data.setup_token):
        raise Forbidden("初始化令牌不正确", code="invalid_setup_token")
    user = identity.create_user(
        session,
        NewUser.model_validate(data.model_dump(include=set(NewUser.model_fields))),
        is_superadmin=True,
    )
    create_workspace(session, user, data.workspace_name)
    return user


def create_workspace(session: Session, owner: UserOut, name: str | None = None) -> uuid.UUID:
    """A workspace owned by ``owner``. Without a name it is the user's own: "<name> 的工作区"."""
    workspace = Workspace(name=(name or f"{owner.display_name} 的工作区").strip()[:80])
    session.add(workspace)
    session.flush()
    session.add(Membership(workspace_id=workspace.id, user_id=owner.id, role=Role.OWNER))
    session.flush()
    return workspace.id


def list_workspaces(session: Session, user: UserOut) -> list[WorkspaceOut]:
    rows = session.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.created_at)
    ).all()
    return [WorkspaceOut(id=ws.id, name=ws.name, role=role) for ws, role in rows]


def get_workspace(session: Session, ctx: WorkspaceContext) -> WorkspaceOut:
    workspace = session.get(Workspace, ctx.workspace_id)
    if workspace is None:  # pragma: no cover - membership row implies the workspace exists
        raise NotFound("工作区不存在")
    return WorkspaceOut(id=workspace.id, name=workspace.name, role=ctx.role)


def require_role(minimum: Role) -> Callable[..., WorkspaceContext]:
    """Dependency factory for routes under ``/api/workspaces/{workspace_id}``."""

    def dependency(
        workspace_id: uuid.UUID,
        user: identity.CurrentUser,
        session: DB,
    ) -> WorkspaceContext:
        role = session.scalar(
            select(Membership.role).where(
                Membership.workspace_id == workspace_id, Membership.user_id == user.id
            )
        )
        # Non-members get 404 so workspace IDs cannot be probed.
        if role is None:
            raise NotFound("工作区不存在")
        if ROLE_RANK[role] < ROLE_RANK[minimum]:
            raise Forbidden("当前角色无权执行此操作")
        return WorkspaceContext(workspace_id=workspace_id, user=user, role=role)

    return dependency
