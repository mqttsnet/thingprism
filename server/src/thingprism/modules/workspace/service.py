"""Workspaces, memberships and the first-run setup.

Workspace-scoped routes use ``require_role(Role.X)`` and receive a ``WorkspaceContext``;
every query in other modules filters by ``ctx.workspace_id`` (rule R6).
"""

import uuid
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session

from thingprism.core import signed_in
from thingprism.core.db import DB, hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.core.live_rows import follow
from thingprism.core.reasons import reason
from thingprism.core.security import new_token, token_digest, tokens_match
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import (
    Language,
    NewUser,
    PlatformRole,
    RegistrationMode,
    RegistrationSettings,
    UserOut,
)
from thingprism.modules.sharing.schemas import ShareRef

from . import permissions
from .models import CustomRole, Invitation, Membership, Workspace, WorkspaceDefaults
from .schemas import (
    ROLE_LABELS,
    ROLE_RANK,
    AdminWorkspace,
    AdminWorkspacePage,
    CustomRoleIn,
    CustomRoleOut,
    CustomRoleUpdate,
    Feature,
    InvitationAccept,
    InvitationCreate,
    InvitationCreated,
    InvitationInfo,
    InvitationOut,
    LeftToDo,
    MemberOut,
    Role,
    SetupIn,
    WorkspaceOut,
    WorkspacePlan,
    ordered_features,
)


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    workspace_id: uuid.UUID
    user: UserOut
    role: Role
    features: frozenset[Feature]
    """What the workspace may use. Code acting for a member checks it before reaching into a
    feature's data the route did not already gate (MCP tools, for one)."""
    custom_role_id: uuid.UUID | None = None
    custom_role_name: str | None = None
    custom_permissions: frozenset[str] | None = None


def features_of(workspace: Workspace) -> frozenset[Feature]:
    return frozenset(ordered_features(workspace.features))


def context(
    session: Session,
    workspace_id: uuid.UUID,
    user: UserOut,
    role: Role,
    custom_role: CustomRole | None = None,
) -> WorkspaceContext:
    """Act in a workspace as ``user`` with ``role`` (background work that already checked both)."""
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFound("工作区不存在", code="workspace_not_found")
    return WorkspaceContext(
        workspace_id=workspace_id,
        user=user,
        role=role,
        features=features_of(workspace),
        custom_role_id=custom_role.id if custom_role is not None else None,
        custom_role_name=custom_role.name if custom_role is not None else None,
        custom_permissions=frozenset(str(p) for p in custom_role.permissions)
        if custom_role is not None
        else None,
    )


def permissions_of(ctx: WorkspaceContext) -> frozenset[str]:
    """The permissions ``ctx`` holds: their custom role or role preset, less features the workspace lacks."""
    if ctx.custom_permissions is not None:
        return permissions.filter_for_features(ctx.custom_permissions, ctx.features)
    return permissions.permissions_for(ctx.role, ctx.features)


def held_by_all(
    session: Session, workspace_id: uuid.UUID, user_ids: Collection[uuid.UUID] | None = None
) -> dict[uuid.UUID, frozenset[str]]:
    """What these members (``None``: all of them) may do as it is now, by their custom role or the preset of
    their role: for what goes on without them, such as an application that asks with a key of theirs, or a
    note about something they look after. The role alone does not say it: a member with a custom role may do
    more than a member, or less. Which features the workspace has is asked elsewhere. Who is no member is not
    in it."""
    rows = session.execute(
        select(Membership.user_id, Membership.role, CustomRole.permissions)
        .outerjoin(CustomRole, CustomRole.id == Membership.custom_role_id)
        .where(
            Membership.workspace_id == workspace_id,
            Membership.user_id.in_(set(user_ids)) if user_ids is not None else true(),
        )
    )
    return {
        user_id: permissions.ROLE_PERMISSIONS[role] if custom is None else frozenset(str(p) for p in custom)
        for user_id, role, custom in rows
    }


def held_by(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> frozenset[str]:
    """``held_by_all`` for one person; nothing when they are no member."""
    return held_by_all(session, workspace_id, [user_id]).get(user_id, frozenset())


def run_setup(
    session: Session, data: SetupIn, expected_token: str | None, *, mail_configured: bool
) -> UserOut:
    """Create the first super admin and the default workspace (every feature, no limits), and set who
    else may sign up. Only allowed while no user exists."""
    if identity.has_users(session):
        raise Forbidden("ThingPrism 已经设置过了", code="setup_done")
    if not expected_token or not tokens_match(expected_token, data.setup_token):
        raise Forbidden("初始化令牌不正确", code="invalid_setup_token")
    if not identity.first_come(session):
        raise Forbidden("ThingPrism 已经设置过了", code="setup_done")
    user = identity.create_user(
        session,
        NewUser.model_validate(data.model_dump(include=set(NewUser.model_fields))),
        platform_role=PlatformRole.SUPERADMIN,
    )
    create_workspace(session, user, data.workspace_name, plan=WorkspacePlan(features=list(Feature)))
    if data.registration != RegistrationMode.CLOSED:
        identity.save_registration_settings(
            session,
            user,
            RegistrationSettings(
                mode=data.registration,
                email_verification=mail_configured,
                # Strangers wait for a look; people holding a link were let in by an admin.
                approval_required=data.registration == RegistrationMode.OPEN,
                domains=[],
            ),
        )
    return user


def owner_of_this_computer(session: Session, display_name: str, language: Language) -> UserOut | None:
    """Whom the desktop app lets in by itself: the one user of this installation, made with a workspace at the
    first start. ``None``: there are several people, or the app shall ask (``User.app_asks``)."""
    if identity.has_users(session) or not identity.first_come(session):
        return identity.let_in_by_the_app(session)
    user = identity.create_owner_without_password(session, display_name, language)
    create_workspace(session, user, None, plan=WorkspacePlan(features=list(Feature)))
    identity.record_signup(session, user, "setup")
    return user


def create_workspace(
    session: Session, owner: UserOut, name: str | None = None, *, plan: WorkspacePlan | None = None
) -> uuid.UUID:
    """A workspace owned by ``owner``. Without a name it is the user's own: "<name> 的工作区".
    Without a plan it gets the defaults for new workspaces."""
    plan = plan or workspace_defaults(session)
    workspace = Workspace(
        name=(name or f"{owner.display_name} 的工作区").strip()[:80],
        features=[f.value for f in plan.features],
        max_members=plan.max_members,
        max_accounts=plan.max_accounts,
    )
    session.add(workspace)
    session.flush()
    session.add(Membership(workspace_id=workspace.id, user_id=owner.id, role=Role.OWNER))
    session.flush()
    return workspace.id


def _workspace_out(workspace: Workspace, role: Role, custom_role: CustomRole | None = None) -> WorkspaceOut:
    features = features_of(workspace)
    perms = (
        permissions.filter_for_features([str(p) for p in custom_role.permissions], features)
        if custom_role is not None
        else permissions.permissions_for(role, features)
    )
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        role=role,
        custom_role_id=custom_role.id if custom_role is not None else None,
        custom_role_name=custom_role.name if custom_role is not None else None,
        features=ordered_features(list(features)),
        permissions=sorted(perms),
    )


def list_workspaces(session: Session, user: UserOut) -> list[WorkspaceOut]:
    rows = session.execute(
        select(Workspace, Membership.role, CustomRole)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .outerjoin(CustomRole, CustomRole.id == Membership.custom_role_id)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.created_at)
    ).all()
    return [_workspace_out(ws, role, custom_role) for ws, role, custom_role in rows]


def has_workspace(session: Session, user_id: uuid.UUID) -> bool:
    return (
        session.scalar(select(Membership.workspace_id).where(Membership.user_id == user_id).limit(1))
        is not None
    )


def workspace_ids(session: Session) -> list[uuid.UUID]:
    """Every workspace on this server, oldest first (for background work that covers all of them)."""
    return list(session.scalars(select(Workspace.id).order_by(Workspace.created_at)).all())


def member_context(
    session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID | None
) -> WorkspaceContext | None:
    """Act for a member with the role they have now (finishing what they started earlier); ``None``
    when they are no longer a member."""
    if user_id is None:
        return None
    row = session.execute(
        select(Membership.role, CustomRole)
        .outerjoin(CustomRole, CustomRole.id == Membership.custom_role_id)
        .where(Membership.workspace_id == workspace_id, Membership.user_id == user_id)
    ).first()
    if row is None:
        return None
    user = identity.users_by_id(session, [user_id]).get(user_id)
    return context(session, workspace_id, user, row[0], row[1]) if user is not None else None


def workspace_name(session: Session, workspace_id: uuid.UUID) -> str:
    return session.scalar(select(Workspace.name).where(Workspace.id == workspace_id)) or ""


def get_workspace(session: Session, ctx: WorkspaceContext) -> WorkspaceOut:
    workspace = session.get(Workspace, ctx.workspace_id)
    if workspace is None:  # pragma: no cover - membership row implies the workspace exists
        raise NotFound("工作区不存在", code="workspace_not_found")
    custom_role = session.get(CustomRole, ctx.custom_role_id) if ctx.custom_role_id else None
    return _workspace_out(workspace, ctx.role, custom_role)


def _membership_of(
    session: Session, workspace_id: uuid.UUID, user: UserOut
) -> tuple[Workspace, Role, CustomRole | None]:
    row = session.execute(
        select(Workspace, Membership.role, CustomRole)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .outerjoin(CustomRole, CustomRole.id == Membership.custom_role_id)
        .where(Membership.workspace_id == workspace_id, Membership.user_id == user.id)
    ).first()
    # Non-members get 404 so workspace IDs cannot be probed.
    if row is None:
        raise NotFound("工作区不存在", code="workspace_not_found")
    return row[0], row[1], row[2]


def require_role(minimum: Role) -> Callable[..., WorkspaceContext]:
    """Dependency factory for routes under ``/api/workspaces/{workspace_id}``."""

    def dependency(
        workspace_id: uuid.UUID,
        user: identity.CurrentUser,
        session: DB,
        request: Request,
    ) -> WorkspaceContext:
        checked = signed_in.now()
        workspace, role, custom_role = _membership_of(session, workspace_id, user)
        if ROLE_RANK[role] < ROLE_RANK[minimum]:
            raise PermissionDenied("你在这个工作区的角色不能做这件事")
        signed_in.remember(request, (workspace_id, user.id), checked)
        return WorkspaceContext(
            workspace_id=workspace_id,
            user=user,
            role=role,
            features=features_of(workspace),
            custom_role_id=custom_role.id if custom_role is not None else None,
            custom_role_name=custom_role.name if custom_role is not None else None,
            custom_permissions=frozenset(str(p) for p in custom_role.permissions)
            if custom_role is not None
            else None,
        )

    return dependency


# The permission catalogue, for other modules: they reach this module only through its service and
# schemas (test_architecture), so the catalogue's types and lookups are offered here.
Permission = permissions.Permission
Risk = permissions.Risk
PERMISSIONS = permissions.PERMISSIONS


def permission(key: str) -> Permission:
    """The catalogue entry for ``key`` (label, risk, domain, feature, least role); ``KeyError`` if
    the catalogue has no such key."""
    return permissions.BY_KEY[key]


class FeatureDisabled(Forbidden):
    code = "feature_disabled"


class PermissionDenied(Forbidden):
    code = "permission_denied"


def require(ctx: WorkspaceContext, key: str) -> None:
    """Refuse unless the member holds permission ``key`` here: their role's preset, limited to the
    features the workspace has (``feature_disabled`` when the feature is the reason)."""
    if key in permissions_of(ctx):
        return
    feature = permissions.feature_of(key)
    if feature is not None:
        require_feature(ctx, feature)
    raise PermissionDenied("你在这个工作区的角色不能做这件事", details={"permission": key})


def require_permission(key: str) -> Callable[..., WorkspaceContext]:
    """Dependency factory like ``require_role``, for a permission of the catalogue."""
    if key not in permissions.BY_KEY:
        raise KeyError(f"Unknown permission {key!r}: add it to workspace/permissions.py")
    member = require_role(Role.VIEWER)

    def dependency(ctx: Annotated[WorkspaceContext, Depends(member)]) -> WorkspaceContext:
        require(ctx, key)
        return ctx

    return dependency


def require_feature(ctx: WorkspaceContext, feature: Feature) -> None:
    if feature not in ctx.features:
        raise FeatureDisabled(
            "这个工作区没有开通这个功能，请联系平台管理员",
            details={"feature": feature.value},
        )


def requires_feature(feature: Feature) -> Callable[..., None]:
    """Router dependency: every route of a feature's router answers 403 ``feature_disabled`` in a
    workspace that has not been given the feature (404 for non-members, as ``require_role``).

    ``APIRouter(prefix="/api/workspaces/{workspace_id}", dependencies=[Depends(requires_feature(…))])``
    """

    def dependency(request: Request, user: identity.CurrentUser, session: DB) -> None:
        raw = request.path_params.get("workspace_id")
        try:
            workspace_id = uuid.UUID(str(raw))
        except ValueError:
            raise NotFound("工作区不存在", code="workspace_not_found") from None
        workspace, role, custom_role = _membership_of(session, workspace_id, user)
        require_feature(
            WorkspaceContext(
                workspace_id=workspace_id,
                user=user,
                role=role,
                features=features_of(workspace),
                custom_role_id=custom_role.id if custom_role is not None else None,
                custom_role_name=custom_role.name if custom_role is not None else None,
                custom_permissions=frozenset(str(p) for p in custom_role.permissions)
                if custom_role is not None
                else None,
            ),
            feature,
        )

    return dependency


def has_feature(session: Session, workspace_id: uuid.UUID, feature: Feature) -> bool:
    workspace = session.get(Workspace, workspace_id)
    return workspace is not None and feature in features_of(workspace)


def account_limit(session: Session, workspace_id: uuid.UUID) -> int | None:
    """How many accounts the workspace may have; None for no limit."""
    return session.scalar(select(Workspace.max_accounts).where(Workspace.id == workspace_id))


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
        select(Membership, CustomRole.name)
        .outerjoin(CustomRole, CustomRole.id == Membership.custom_role_id)
        .where(Membership.workspace_id == ctx.workspace_id)
        .order_by(Membership.created_at)
    ).all()
    users = identity.users_by_id(session, [m.user_id for m, _ in rows])
    out = [
        MemberOut(
            user_id=m.user_id,
            email=users[m.user_id].email,
            display_name=users[m.user_id].display_name,
            role=m.role,
            custom_role_id=m.custom_role_id,
            custom_role_name=role_name,
            joined_at=m.created_at,
        )
        for m, role_name in rows
        if m.user_id in users
    ]
    return sorted(out, key=lambda m: (-ROLE_RANK[m.role], m.joined_at))


def _can_manage(own: Role, held: Collection[str], role: Role) -> bool:
    """Owners manage everyone; whoever may invite and remove people manages members and viewers."""
    return own == Role.OWNER or ("workspace.members" in held and ROLE_RANK[role] < ROLE_RANK[Role.ADMIN])


def _can_manage_ctx(ctx: WorkspaceContext, target: Role) -> bool:
    return _can_manage(ctx.role, permissions_of(ctx), target)


def hold(session: Session, workspace_id: uuid.UUID) -> None:
    """Before counting or changing what a workspace has only so much of. See ``core.db.hold_row``."""
    hold_row(session, Workspace, workspace_id)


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
    """To change it. One change of the members at a time: two owners who take the role from each other would
    both still count two."""
    hold(session, ctx.workspace_id)
    if role_of(session, ctx.workspace_id, ctx.user.id) != ctx.role:
        raise Conflict.because(reason("changed_meanwhile"))  # somebody has just changed theirs
    member = session.get(Membership, (ctx.workspace_id, user_id), populate_existing=True)
    if member is None:
        raise NotFound("成员不存在", code="member_not_found")
    return member


def update_member_role(
    session: Session,
    ctx: WorkspaceContext,
    user_id: uuid.UUID,
    role: Role,
    *,
    custom_role_id: uuid.UUID | None = None,
) -> MemberOut:
    member = _membership(session, ctx, user_id)
    if not _can_manage_ctx(ctx, member.role) or not _can_manage_ctx(ctx, role):
        raise Forbidden("管理员和所有者只能由所有者邀请、修改和移出", code="role_not_allowed")
    if (custom_role_id is not None or member.custom_role_id is not None) and ctx.role != Role.OWNER:
        raise Forbidden("只有所有者可以分配或调整自定义角色", code="custom_role_owner_only")
    if role == Role.OWNER and custom_role_id is not None:
        raise Conflict("所有者始终拥有全部权限，不能同时绑定自定义角色", code="owner_no_custom_role")
    custom_role: CustomRole | None = None
    if custom_role_id is not None:
        custom_role = _custom_role(session, ctx.workspace_id, custom_role_id)
        if role == Role.ADMIN:  # what is underneath comes back when the custom role is deleted
            role = Role.MEMBER
    if member.role == Role.OWNER and role != Role.OWNER and _owner_count(session, ctx.workspace_id) <= 1:
        raise Conflict("工作区至少要有一位所有者，请先把另一位成员设为所有者", code="last_owner")
    before, before_custom = member.role, member.custom_role_id
    worked = _working(session, ctx.workspace_id, [user_id])
    member.role = role
    member.custom_role_id = custom_role.id if custom_role is not None else None
    session.flush()
    _end_work(session, ctx.workspace_id, worked)
    out = next(m for m in list_members(session, ctx) if m.user_id == user_id)
    if before != role or before_custom != member.custom_role_id:
        signed_in.ended(session, [(ctx.workspace_id, user_id)])  # its streams were allowed to the old role
        audit.record(
            session,
            ctx,
            "member.role_changed",
            target_type="member",
            target_id=user_id,
            target_label=out.display_name,
            details={
                "from": before.value,
                "to": custom_role.name if custom_role is not None else role.value,
            },
        )
    return out


def _working(session: Session, workspace_id: uuid.UUID, user_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Those of them who may open windows here; the others only look."""
    held = held_by_all(session, workspace_id, user_ids)
    return {user_id for user_id, theirs in held.items() if "instances.use" in theirs}


def _end_work(session: Session, workspace_id: uuid.UUID, worked: Collection[uuid.UUID]) -> None:
    """``worked``: who could before the change. For those who only look from now on, by whatever way, what
    they have running ends."""
    for user_id in sorted(set(worked) - _working(session, workspace_id, worked)):
        for handler in _only_watching:
            handler(session, workspace_id, user_id)


# ---------------------------------------------------------------- custom roles


def _custom_role(session: Session, workspace_id: uuid.UUID, role_id: uuid.UUID) -> CustomRole:
    row = session.get(CustomRole, role_id)
    if row is None or row.workspace_id != workspace_id:
        raise NotFound("这个自定义角色不存在", code="custom_role_not_found")
    return row


def _holders(session: Session, row: CustomRole) -> list[uuid.UUID]:
    return list(
        session.scalars(
            select(Membership.user_id).where(
                Membership.workspace_id == row.workspace_id, Membership.custom_role_id == row.id
            )
        )
    )


def _validate_custom_permissions(keys: Sequence[str]) -> list[str]:
    bad = [k for k in keys if k not in permissions.ASSIGNABLE_CUSTOM_PERMISSIONS]
    if bad:
        raise Conflict(
            "自定义角色里有不存在的权限，或者只有所有者才有的权限",
            code="custom_role_invalid_permission",
            details={"permissions": bad},
        )
    chosen = set(keys)
    ordered = [p.key for p in permissions.PERMISSIONS if p.key in chosen]
    if not ordered:
        raise Conflict("自定义角色至少要选择一项权限", code="custom_role_empty_permissions")
    return ordered


def _custom_role_out(row: CustomRole, count: int) -> CustomRoleOut:
    return CustomRoleOut(
        id=row.id,
        name=row.name,
        description=row.description,
        permissions=[str(p) for p in row.permissions],
        member_count=count,
        created_at=row.created_at,
    )


def list_custom_roles(session: Session, ctx: WorkspaceContext) -> list[CustomRoleOut]:
    rows = list(
        session.scalars(
            select(CustomRole)
            .where(CustomRole.workspace_id == ctx.workspace_id)
            .order_by(CustomRole.created_at, CustomRole.id)
        )
    )
    counts = dict(
        session.execute(
            select(Membership.custom_role_id, func.count())
            .where(Membership.workspace_id == ctx.workspace_id, Membership.custom_role_id.is_not(None))
            .group_by(Membership.custom_role_id)
        ).all()
    )
    return [_custom_role_out(row, int(counts.get(row.id, 0))) for row in rows]


def create_custom_role(session: Session, ctx: WorkspaceContext, data: CustomRoleIn) -> CustomRoleOut:
    cleaned = data.name.strip()
    if not cleaned:
        raise Conflict("角色名称不能为空", code="custom_role_name_empty")
    exists = session.scalar(
        select(CustomRole.id).where(CustomRole.workspace_id == ctx.workspace_id, CustomRole.name == cleaned)
    )
    if exists is not None:
        raise Conflict("已经有同名的自定义角色了", code="custom_role_exists")
    perms = _validate_custom_permissions(data.permissions)
    row = CustomRole(
        workspace_id=ctx.workspace_id,
        name=cleaned,
        description=data.description.strip(),
        permissions=perms,
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        ctx,
        "team.role_created",
        target_type="custom_role",
        target_id=row.id,
        target_label=row.name,
        details={"permissions": len(perms)},
    )
    return _custom_role_out(row, 0)


def update_custom_role(
    session: Session, ctx: WorkspaceContext, role_id: uuid.UUID, data: CustomRoleUpdate
) -> CustomRoleOut:
    row = _custom_role(session, ctx.workspace_id, role_id)
    if "name" in data.model_fields_set and data.name is not None:
        cleaned = data.name.strip()
        if cleaned != row.name:
            exists = session.scalar(
                select(CustomRole.id).where(
                    CustomRole.workspace_id == ctx.workspace_id,
                    CustomRole.name == cleaned,
                    CustomRole.id != row.id,
                )
            )
            if exists is not None:
                raise Conflict("已经有同名的自定义角色了", code="custom_role_exists")
            row.name = cleaned
    if "description" in data.model_fields_set and data.description is not None:
        row.description = data.description.strip()
    holders = _holders(session, row)
    worked = _working(session, ctx.workspace_id, holders)
    perms_changed = False
    if "permissions" in data.model_fields_set and data.permissions is not None:
        next_perms = _validate_custom_permissions(data.permissions)
        perms_changed = next_perms != list(row.permissions)
        row.permissions = next_perms
    session.flush()
    if perms_changed and holders:
        _end_work(session, ctx.workspace_id, worked)
        signed_in.ended(session, [(ctx.workspace_id, uid) for uid in holders])
    audit.record(
        session,
        ctx,
        "team.role_updated",
        target_type="custom_role",
        target_id=row.id,
        target_label=row.name,
        details={"permissions": len(row.permissions)},
    )
    return _custom_role_out(row, len(holders))


def delete_custom_role(session: Session, ctx: WorkspaceContext, role_id: uuid.UUID) -> None:
    row = _custom_role(session, ctx.workspace_id, role_id)
    holders = _holders(session, row)
    worked = _working(session, ctx.workspace_id, holders)
    name = row.name
    session.delete(row)
    session.flush()
    if holders:
        _end_work(session, ctx.workspace_id, worked)
        signed_in.ended(session, [(ctx.workspace_id, uid) for uid in holders])
    audit.record(
        session,
        ctx,
        "team.role_deleted",
        target_type="custom_role",
        target_id=role_id,
        target_label=name,
        details={"members": len(holders)},
    )


JoinedHandler = Callable[[Session, uuid.UUID, uuid.UUID, Sequence[ShareRef], uuid.UUID | None], None]
RemovedHandler = Callable[[Session, uuid.UUID, uuid.UUID], "list[LeftToDo] | None"]
GoingHandler = Callable[[Session, uuid.UUID, uuid.UUID], object]
_going: list[GoingHandler] = []
_joined: list[JoinedHandler] = []
_removed: list[RemovedHandler] = []
_only_watching: list[RemovedHandler] = []


def on_member_joined(handler: JoinedHandler) -> JoinedHandler:
    """``handler(session, workspace_id, user_id, shares, inviter_id)`` when somebody accepts an invitation:
    ``shares`` is what the invitation promised them."""
    _joined.append(handler)
    return handler


def on_member_going(handler: GoingHandler) -> GoingHandler:
    """``handler(session, workspace_id, user_id)`` before anything of somebody who is removed is changed: it
    takes the rows that others may be working with at this moment. The modules that others build on are asked
    first, which is the order of ``core.db``: the computers, then the accounts. Those that take things back
    are asked the other way round, and would meet somebody who has begun at the other end."""
    _going.append(handler)
    return handler


def on_member_removed(handler: RemovedHandler) -> RemovedHandler:
    """``handler(session, workspace_id, user_id)`` when somebody is removed or leaves, in that transaction:
    every module takes back what it gave them. It returns what only an admin can still do, somewhere else.
    When one fails, the member stays: half a removal would be believed to be a whole one. The modules that
    build on others are asked first."""
    _removed.insert(0, handler)
    return handler


def on_only_watching(handler: RemovedHandler) -> RemovedHandler:
    """The same shape, when somebody stays and may only look from now on (without ``instances.use``, as a
    viewer or by a custom role): what they had running or connected ends, what is theirs stays theirs."""
    _only_watching.append(handler)
    return handler


def remove_member(session: Session, ctx: WorkspaceContext, user_id: uuid.UUID) -> list[LeftToDo]:
    """Remove someone from the workspace. Returns what is left for an admin to do."""
    member = _membership(session, ctx, user_id)
    if not _can_manage_ctx(ctx, member.role):
        raise Forbidden("管理员和所有者只能由所有者邀请、修改和移出", code="role_not_allowed")
    return _take_out(session, ctx, member, "member.removed")


def leave(session: Session, ctx: WorkspaceContext) -> None:
    """A member goes by themselves. Everything they were given is taken back in the same way."""
    _take_out(session, ctx, _membership(session, ctx, ctx.user.id), "member.left")


def _take_out(session: Session, ctx: WorkspaceContext, member: Membership, action: str) -> list[LeftToDo]:
    user_id = member.user_id
    if member.role == Role.OWNER and _owner_count(session, ctx.workspace_id) <= 1:
        raise Conflict("工作区至少要有一位所有者，请先把另一位成员设为所有者", code="last_owner")
    names = identity.display_names(session, [user_id])
    for going in _going:
        going(session, ctx.workspace_id, user_id)
    left = [todo for handler in _removed for todo in handler(session, ctx.workspace_id, user_id) or []]
    session.delete(member)
    signed_in.ended(session, [(ctx.workspace_id, user_id)])
    session.flush()
    audit.record(
        session,
        ctx,
        action,
        target_type="member",
        target_id=user_id,
        target_label=names.get(user_id, ""),
        details={"role": member.role.value},
    )
    return left


# ---------------------------------------------------------------- invitations


def _invitation_status(session: Session, invitation: Invitation) -> str:
    """A link is worth what whoever made it may do now: it ends when they leave, are disabled, or may not
    invite for this role any more. Otherwise somebody who was removed comes back by a link of their own."""
    if invitation.revoked_at:
        return "revoked"
    if invitation.accepted_at:
        return "accepted"
    if invitation.expires_at <= utcnow():
        return "expired"
    maker = invitation.created_by
    own = role_of(session, invitation.workspace_id, maker) if maker else None
    if maker is None or own is None:
        return "revoked"
    held = held_by(session, invitation.workspace_id, maker)
    if not _can_manage(own, held, invitation.role) or (invitation.shares and _SHARES not in held):
        return "revoked"
    return "pending" if identity.is_active(session, maker) else "revoked"


_SHARES = "team.manage"
"""What an invitation promises is given in the name of whoever made it, so they have to be able to give it."""


def _invitation_out(session: Session, invitation: Invitation, names: dict[uuid.UUID, str]) -> InvitationOut:
    return InvitationOut(
        id=invitation.id,
        role=invitation.role,
        email=invitation.email,
        note=invitation.note,
        created_by_name=names.get(invitation.created_by) if invitation.created_by else None,
        created_at=invitation.created_at,
        expires_at=invitation.expires_at,
        status=_invitation_status(session, invitation),
    )


def create_invitation(session: Session, ctx: WorkspaceContext, data: InvitationCreate) -> InvitationCreated:
    if not _can_manage_ctx(ctx, data.role):
        raise Forbidden("管理员和所有者只能由所有者邀请、修改和移出", code="role_not_allowed")
    if data.shares:
        require(ctx, _SHARES)
    token = new_token()
    invitation = Invitation(
        workspace_id=ctx.workspace_id,
        role=data.role,
        token_digest=token_digest(token),
        email=identity.normalize_email(data.email) if data.email else None,
        note=data.note.strip(),
        shares=[s.model_dump(mode="json") for s in data.shares],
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
    out = _invitation_out(session, invitation, {ctx.user.id: ctx.user.display_name})
    return InvitationCreated(**out.model_dump(), token=token)


def list_invitations(session: Session, ctx: WorkspaceContext) -> list[InvitationOut]:
    rows = session.scalars(
        select(Invitation)
        .where(Invitation.workspace_id == ctx.workspace_id)
        .order_by(Invitation.created_at.desc())
        .limit(100)
    ).all()
    names = identity.display_names(session, [i.created_by for i in rows])
    return [_invitation_out(session, i, names) for i in rows]


def revoke_invitation(session: Session, ctx: WorkspaceContext, invitation_id: uuid.UUID) -> InvitationOut:
    invitation = session.get(Invitation, invitation_id)
    if invitation is None or invitation.workspace_id != ctx.workspace_id:
        raise NotFound("邀请不存在", code="invitation_not_found")
    hold(session, ctx.workspace_id)  # somebody may be coming in with it: then it is accepted, not withdrawn
    session.refresh(invitation)
    if _invitation_status(session, invitation) == "pending":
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
    return _invitation_out(session, invitation, identity.display_names(session, [invitation.created_by]))


def _by_token(session: Session, token: str) -> Invitation:
    invitation = session.scalar(select(Invitation).where(Invitation.token_digest == token_digest(token)))
    if invitation is None:
        raise NotFound("邀请链接无效，请向管理员要一个新的链接", code="invitation_link_invalid")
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
        status=_invitation_status(session, invitation),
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
    hold(session, invitation.workspace_id)  # for its number of members, and so that a link is used once
    session.refresh(invitation)
    status = _invitation_status(session, invitation)
    if status != "pending":
        messages = {
            "accepted": "这个邀请已经被使用过了",
            "expired": "这个邀请已过期，请向管理员要一个新的链接",
            "revoked": "这个邀请已被撤销",
        }
        raise InvitationUnavailable(messages[status], details={"status": status})
    _check_member_limit(session, invitation.workspace_id)
    created = False
    user = current
    if user is None:
        if not (data.email and data.display_name and data.password):
            raise AppError("请填写邮箱、名字和密码", code="account_required")
        email = identity.normalize_email(data.email)
        if invitation.email and email != invitation.email:
            raise Forbidden("这个邀请只能用受邀的邮箱注册", code="invitation_other_email")
        if identity.email_exists(session, email):
            raise Conflict("该邮箱已注册，请直接登录", code="email_taken")
        user = identity.create_user(
            session, NewUser(email=email, display_name=data.display_name, password=data.password)
        )
        created = True
    elif invitation.email and identity.normalize_email(user.email) != invitation.email:
        raise Forbidden(
            f"这个邀请发给了 {invitation.email}，请用该邮箱登录后再打开",
            code="invitation_email_mismatch",
            params={"email": invitation.email},
        )
    if role_of(session, invitation.workspace_id, user.id) is not None:
        raise Conflict("你已经是这个工作区的成员", code="already_member")
    session.add(Membership(workspace_id=invitation.workspace_id, user_id=user.id, role=invitation.role))
    invitation.accepted_at = utcnow()
    invitation.accepted_by = user.id
    session.flush()
    promised = [ShareRef.model_validate(s) for s in invitation.shares]
    for handler in _joined:
        handler(session, invitation.workspace_id, user.id, promised, invitation.created_by)
    joined = context(session, invitation.workspace_id, user, invitation.role)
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


def _check_member_limit(session: Session, workspace_id: uuid.UUID) -> None:
    limit = session.scalar(select(Workspace.max_members).where(Workspace.id == workspace_id))
    if limit is None:
        return
    count = session.scalar(
        select(func.count()).select_from(Membership).where(Membership.workspace_id == workspace_id)
    )
    if (count or 0) >= limit:
        raise Conflict(
            f"这个工作区最多 {limit} 位成员，已经满了。请联系工作区管理员",
            code="member_limit",
            params={"limit": limit},
        )


# ---------------------------------------------------------------- platform administration
# Platform admins set what each workspace may use. They see names, members and counts, never content.


def workspace_defaults(session: Session) -> WorkspacePlan:
    """What new workspaces start with: all features and no limits until a super admin says otherwise."""
    row = session.get(WorkspaceDefaults, 1)
    if row is None:
        return WorkspacePlan(features=list(Feature))
    return WorkspacePlan(
        features=ordered_features(row.features), max_members=row.max_members, max_accounts=row.max_accounts
    )


def save_workspace_defaults(session: Session, actor: UserOut, plan: WorkspacePlan) -> WorkspacePlan:
    row = session.get(WorkspaceDefaults, 1)
    if row is None:
        row = WorkspaceDefaults(id=1, updated_at=utcnow())
        session.add(row)
    row.features = [f.value for f in plan.features]
    row.max_members = plan.max_members
    row.max_accounts = plan.max_accounts
    row.updated_at = utcnow()
    row.updated_by = actor.id
    session.flush()
    return workspace_defaults(session)


def admin_workspaces(
    session: Session, *, q: str | None, user_id: uuid.UUID | None, limit: int, offset: int
) -> AdminWorkspacePage:
    """Workspaces for platform admins, newest first: name, owners, member count, features, limits.
    ``q`` matches the name or an owner's name or address."""
    query = select(Workspace)
    if user_id is not None:
        query = query.where(
            Workspace.id.in_(select(Membership.workspace_id).where(Membership.user_id == user_id))
        )
    if q and q.strip():
        pattern = f"%{q.strip().lower()}%"
        owners = identity.user_ids_matching(session, q)
        query = query.where(
            or_(
                func.lower(Workspace.name).like(pattern),
                Workspace.id.in_(
                    select(Membership.workspace_id).where(
                        Membership.role == Role.OWNER, Membership.user_id.in_(owners)
                    )
                ),
            )
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(Workspace.created_at.desc(), Workspace.id).limit(limit).offset(offset)
    ).all()
    return AdminWorkspacePage(items=_admin_workspaces(session, rows), total=total)


def admin_workspace(session: Session, workspace_id: uuid.UUID) -> AdminWorkspace:
    return _admin_workspaces(session, [_workspace(session, workspace_id)])[0]


def update_plan(session: Session, workspace_id: uuid.UUID, plan: WorkspacePlan) -> AdminWorkspace:
    """Set a workspace's features and limits. Lower limits stop new members and accounts; nobody
    already there is removed."""
    workspace = _workspace(session, workspace_id)
    workspace.features = [f.value for f in plan.features]
    workspace.max_members = plan.max_members
    workspace.max_accounts = plan.max_accounts
    session.flush()
    return admin_workspace(session, workspace_id)


def memberships(session: Session, user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, list[WorkspaceOut]]:
    """Each user's workspaces with their role, for platform admins."""
    out: dict[uuid.UUID, list[WorkspaceOut]] = {}
    if not user_ids:
        return out
    rows = session.execute(
        select(Membership.user_id, Workspace, Membership.role)
        .join(Workspace, Workspace.id == Membership.workspace_id)
        .where(Membership.user_id.in_(set(user_ids)))
        .order_by(Workspace.created_at)
    ).all()
    for user_id, workspace, role in rows:
        out.setdefault(user_id, []).append(_workspace_out(workspace, role))
    return out


def _workspace(session: Session, workspace_id: uuid.UUID) -> Workspace:
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFound("工作区不存在", code="workspace_not_found")
    return workspace


def _admin_workspaces(session: Session, rows: Collection[Workspace]) -> list[AdminWorkspace]:
    ids = [w.id for w in rows]
    members: dict[uuid.UUID, list[tuple[uuid.UUID, Role]]] = {}
    if ids:
        for workspace_id, user_id, role in session.execute(
            select(Membership.workspace_id, Membership.user_id, Membership.role)
            .where(Membership.workspace_id.in_(ids))
            .order_by(Membership.created_at)
        ):
            members.setdefault(workspace_id, []).append((user_id, role))
    owner_ids = {u for rows_ in members.values() for u, role in rows_ if role == Role.OWNER}
    users = identity.users_by_id(session, owner_ids)
    return [
        AdminWorkspace(
            id=w.id,
            name=w.name,
            created_at=w.created_at,
            features=ordered_features(w.features),
            max_members=w.max_members,
            max_accounts=w.max_accounts,
            member_count=len(members.get(w.id, [])),
            owners=[users[u] for u, role in members.get(w.id, []) if role == Role.OWNER and u in users],
            account_count=0,
        )
        for w in rows
    ]


for _table in (Membership, Invitation):
    follow(
        _table,
        "workspace",
        permission="workspace.read",
        id=lambda row: row.user_id if isinstance(row, Membership) else row.id,
    )
