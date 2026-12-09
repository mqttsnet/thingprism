"""Workspaces, memberships and the first-run setup.

Workspace-scoped routes use ``require_role(Role.X)`` and receive a ``WorkspaceContext``;
every query in other modules filters by ``ctx.workspace_id`` (rule R6).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thingprism.core.db import DB, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.core.security import new_token, token_digest, tokens_match
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import NewUser, UserOut

from .models import Invitation, Membership, Workspace
from .schemas import (
    ROLE_LABELS,
    ROLE_RANK,
    InvitationAccept,
    InvitationCreate,
    InvitationCreated,
    InvitationInfo,
    InvitationOut,
    MemberOut,
    Role,
    SetupIn,
    WorkspaceOut,
)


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


def workspace_ids(session: Session) -> list[uuid.UUID]:
    """Every workspace on this server, oldest first (for background work that covers all of them)."""
    return list(session.scalars(select(Workspace.id).order_by(Workspace.created_at)).all())


def acting_context(
    session: Session, workspace_id: uuid.UUID | None = None, email: str | None = None
) -> WorkspaceContext:
    """For command-line tools: act in a workspace (the only one, unless named) as one of its
    members — an owner, unless ``email`` names someone else."""
    if workspace_id is None:
        ids = workspace_ids(session)
        if not ids:
            raise NotFound("还没有工作区：先打开网页完成初始化", code="workspace_not_found")
        if len(ids) > 1:
            raise AppError(
                "这台服务上有多个工作区，请用 --workspace 指定一个：" + "、".join(str(i) for i in ids),
                code="workspace_ambiguous",
            )
        workspace_id = ids[0]
    elif session.get(Workspace, workspace_id) is None:
        raise NotFound("工作区不存在", code="workspace_not_found")
    query = select(Membership).where(Membership.workspace_id == workspace_id)
    if email:
        user_id = identity.user_id_by_email(session, email)
        membership = session.scalar(query.where(Membership.user_id == user_id)) if user_id else None
        if membership is None:
            raise NotFound(f"{email} 不是这个工作区的成员", code="member_not_found")
    else:
        membership = session.scalar(
            query.where(Membership.role == Role.OWNER).order_by(Membership.created_at).limit(1)
        )
        if membership is None:  # pragma: no cover - every workspace keeps an owner
            raise NotFound("工作区没有所有者", code="member_not_found")
    user = identity.users_by_id(session, [membership.user_id])[membership.user_id]
    return WorkspaceContext(workspace_id=workspace_id, user=user, role=membership.role)


def workspace_name(session: Session, workspace_id: uuid.UUID) -> str:
    return session.scalar(select(Workspace.name).where(Workspace.id == workspace_id)) or ""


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


def role_of(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> Role | None:
    return session.scalar(
        select(Membership.role).where(Membership.workspace_id == workspace_id, Membership.user_id == user_id)
    )


def member_ids(
    session: Session, workspace_id: uuid.UUID, minimum: Role = Role.VIEWER
) -> dict[uuid.UUID, Role]:
    """Members with at least ``minimum``, by user ID."""
    rows = session.execute(
        select(Membership.user_id, Membership.role).where(Membership.workspace_id == workspace_id)
    ).all()
    return {user_id: role for user_id, role in rows if ROLE_RANK[role] >= ROLE_RANK[minimum]}


# ---------------------------------------------------------------- members


def list_members(session: Session, ctx: WorkspaceContext) -> list[MemberOut]:
    rows = session.execute(
        select(Membership).where(Membership.workspace_id == ctx.workspace_id).order_by(Membership.created_at)
    ).scalars()
    memberships = list(rows)
    users = identity.users_by_id(session, [m.user_id for m in memberships])
    out = [
        MemberOut(
            user_id=m.user_id,
            email=users[m.user_id].email,
            display_name=users[m.user_id].display_name,
            role=m.role,
            joined_at=m.created_at,
        )
        for m in memberships
        if m.user_id in users
    ]
    return sorted(out, key=lambda m: (-ROLE_RANK[m.role], m.joined_at))


def _can_manage(ctx: WorkspaceContext, role: Role) -> bool:
    """Owners manage everyone; admins manage operators, editors and viewers."""
    return ctx.role == Role.OWNER or ROLE_RANK[role] < ROLE_RANK[Role.ADMIN]


def _owner_count(session: Session, workspace_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.workspace_id == workspace_id, Membership.role == Role.OWNER)
        )
        or 0
    )


def _membership(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID) -> Membership:
    member = session.get(Membership, (ctx.workspace_id, user_id))
    if member is None:
        raise NotFound("成员不存在", code="member_not_found")
    return member


def update_member_role(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID, role: Role) -> MemberOut:
    member = _membership(session, ctx, user_id)
    if not _can_manage(ctx, member.role) or not _can_manage(ctx, role):
        raise Forbidden("只有所有者可以设置或修改管理员和所有者", code="role_not_allowed")
    if member.role == Role.OWNER and role != Role.OWNER and _owner_count(session, ctx.workspace_id) <= 1:
        raise Conflict("工作区至少要有一位所有者，请先把另一位成员设为所有者", code="last_owner")
    before = member.role
    member.role = role
    session.flush()
    out = next(m for m in list_members(session, ctx) if m.user_id == user_id)
    if before != role:
        audit.record(
            session,
            ctx,
            "member.role_changed",
            target_type="member",
            target_id=user_id,
            target_label=out.display_name,
            details={"from": before.value, "to": role.value},
        )
    return out


def remove_member(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID) -> None:
    """Remove someone from the workspace. Their account grants go with the membership."""
    member = _membership(session, ctx, user_id)
    if not _can_manage(ctx, member.role):
        raise Forbidden("只有所有者可以移出管理员和所有者", code="role_not_allowed")
    if member.role == Role.OWNER and _owner_count(session, ctx.workspace_id) <= 1:
        raise Conflict("工作区至少要有一位所有者", code="last_owner")
    names = identity.display_names(session, [user_id])
    session.delete(member)
    session.flush()
    audit.record(
        session,
        ctx,
        "member.removed",
        target_type="member",
        target_id=user_id,
        target_label=names.get(user_id, ""),
        details={"role": member.role.value},
    )


# ---------------------------------------------------------------- invitations

INVITE_PATH = "/invite/"


def _invitation_status(invitation: Invitation) -> str:
    if invitation.revoked_at:
        return "revoked"
    if invitation.accepted_at:
        return "accepted"
    if invitation.expires_at <= utcnow():
        return "expired"
    return "pending"


def _invitation_out(invitation: Invitation, names: dict[uuid.UUID, str]) -> InvitationOut:
    return InvitationOut(
        id=invitation.id,
        role=invitation.role,
        email=invitation.email,
        note=invitation.note,
        created_by_name=names.get(invitation.created_by) if invitation.created_by else None,
        created_at=invitation.created_at,
        expires_at=invitation.expires_at,
        status=_invitation_status(invitation),
    )


def create_invitation(session: Session, ctx: WorkspaceContext, data: InvitationCreate) -> InvitationCreated:
    if not _can_manage(ctx, data.role):
        raise Forbidden("只有所有者可以邀请管理员和所有者", code="role_not_allowed")
    token = new_token()
    invitation = Invitation(
        workspace_id=ctx.workspace_id,
        role=data.role,
        token_digest=token_digest(token),
        email=identity.normalize_email(data.email) if data.email else None,
        note=data.note.strip(),
        created_by=ctx.user.id,
        expires_at=utcnow() + timedelta(days=data.days),
    )
    session.add(invitation)
    session.flush()
    audit.record(
        session,
        ctx,
        "member.invited",
        target_type="invitation",
        target_id=invitation.id,
        target_label=invitation.email or invitation.note or ROLE_LABELS[data.role],
        details={"role": data.role.value, "days": data.days},
    )
    out = _invitation_out(invitation, {ctx.user.id: ctx.user.display_name})
    return InvitationCreated(**out.model_dump(), token=token)


def list_invitations(session: Session, ctx: WorkspaceContext) -> list[InvitationOut]:
    rows = session.scalars(
        select(Invitation)
        .where(Invitation.workspace_id == ctx.workspace_id)
        .order_by(Invitation.created_at.desc())
        .limit(100)
    ).all()
    names = identity.display_names(session, [i.created_by for i in rows])
    return [_invitation_out(i, names) for i in rows]


def revoke_invitation(session: Session, ctx: WorkspaceContext, invitation_id: uuid.UUID) -> InvitationOut:
    invitation = session.get(Invitation, invitation_id)
    if invitation is None or invitation.workspace_id != ctx.workspace_id:
        raise NotFound("邀请不存在", code="invitation_not_found")
    if _invitation_status(invitation) == "pending":
        invitation.revoked_at = utcnow()
        session.flush()
        audit.record(
            session,
            ctx,
            "member.invitation_revoked",
            target_type="invitation",
            target_id=invitation.id,
            target_label=invitation.email or invitation.note or ROLE_LABELS[invitation.role],
        )
    return _invitation_out(invitation, identity.display_names(session, [invitation.created_by]))


def _by_token(session: Session, token: str) -> Invitation:
    invitation = session.scalar(select(Invitation).where(Invitation.token_digest == token_digest(token)))
    if invitation is None:
        raise NotFound("邀请链接无效，请向管理员要一个新的链接", code="invitation_not_found")
    return invitation


def invitation_info(session: Session, token: str) -> InvitationInfo:
    invitation = _by_token(session, token)
    workspace = session.get(Workspace, invitation.workspace_id)
    names = identity.display_names(session, [invitation.created_by])
    return InvitationInfo(
        workspace_name=workspace.name if workspace else "",
        role=invitation.role,
        inviter_name=names.get(invitation.created_by) if invitation.created_by else None,
        email=invitation.email,
        expires_at=invitation.expires_at,
        status=_invitation_status(invitation),
    )


class InvitationUnavailable(AppError):
    status = 410
    code = "invitation_unavailable"


def accept_invitation(
    session: Session, token: str, current: UserOut | None, data: InvitationAccept
) -> tuple[UserOut, uuid.UUID, bool]:
    """Join with ``current``, or create the account in ``data`` first.

    Returns the member, the workspace and whether a new account was created (to start a session).
    """
    invitation = _by_token(session, token)
    status = _invitation_status(invitation)
    if status != "pending":
        messages = {
            "accepted": "这个邀请已经被使用过了",
            "expired": "这个邀请已过期，请向管理员要一个新的链接",
            "revoked": "这个邀请已被撤销",
        }
        raise InvitationUnavailable(messages[status], details={"status": status})
    created = False
    user = current
    if user is None:
        if not (data.email and data.display_name and data.password):
            raise AppError("请填写邮箱、名字和密码", code="account_required")
        email = identity.normalize_email(data.email)
        if invitation.email and email != invitation.email:
            raise Forbidden("这个邀请只能用受邀的邮箱注册", code="invitation_email_mismatch")
        if identity.email_exists(session, email):
            raise Conflict("这个邮箱已经注册，请先登录再打开邀请链接", code="email_taken")
        user = identity.create_user(
            session, NewUser(email=email, display_name=data.display_name, password=data.password)
        )
        created = True
    elif invitation.email and identity.normalize_email(user.email) != invitation.email:
        raise Forbidden(
            f"这个邀请发给了 {invitation.email}，请用该邮箱登录后再打开", code="invitation_email_mismatch"
        )
    if role_of(session, invitation.workspace_id, user.id) is not None:
        raise Conflict("你已经是这个工作区的成员", code="already_member")
    session.add(Membership(workspace_id=invitation.workspace_id, user_id=user.id, role=invitation.role))
    invitation.accepted_at = utcnow()
    invitation.accepted_by = user.id
    session.flush()
    joined = WorkspaceContext(workspace_id=invitation.workspace_id, user=user, role=invitation.role)
    audit.record(
        session,
        joined,
        "member.joined",
        target_type="member",
        target_id=user.id,
        target_label=user.display_name,
        details={"role": invitation.role.value},
    )
    return user, invitation.workspace_id, created
