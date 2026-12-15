"""Installation administration: users, sign-up, and what each workspace may use.

Platform roles are separate from workspace roles (see ``identity.schemas.PlatformRole``). Platform
admins manage people and workspaces' features and limits; super admins also set sign-up policy,
the defaults for new workspaces and platform roles. Neither sees what is inside a workspace unless
they are one of its members.
"""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, BadGateway, Conflict, NotFound
from thingprism.integrations.mail import Mail, Mailer, MailError
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import (
    NewUser,
    OAuthProviderOut,
    PasswordIn,
    PlatformRole,
    RegistrationMode,
    RegistrationSettings,
    SignupLinkIn,
    SignupLinkOut,
    UserStatus,
    UserUpdate,
)
from thingprism.modules.phone import service as phone
from thingprism.modules.phone.schemas import PhoneAccessIn, PhoneAccessOut
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import (
    AdminWorkspace,
    AdminWorkspacePage,
    NewWorkspaceIn,
    WorkspacePlan,
)

from .schemas import AdminUser, AdminUserPage, MailTestOut, NewUserIn, SystemOut

log = logging.getLogger("thingprism")
router = APIRouter(prefix="/api/admin", tags=["admin"], responses=ERROR_RESPONSES)


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


# ---------------------------------------------------------------- users


@router.get("/users", operation_id="listUsers")
def list_users(
    _: identity.PlatformAdmin,
    session: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: UserStatus | None = None,
    role: PlatformRole | None = None,
    link: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminUserPage:
    """Users, waiting sign-ups first. ``link`` lists those who came through one sign-up link."""
    page = identity.list_users(
        session, q=q, status=status, role=role, link_id=link, limit=limit, offset=offset
    )
    spaces = workspace.memberships(session, [u.id for u in page.items])
    return AdminUserPage(
        items=[AdminUser(**u.model_dump(), workspaces=spaces.get(u.id, [])) for u in page.items],
        total=page.total,
        pending=page.pending,
    )


def _admin_user(session: Session, user_id: uuid.UUID) -> AdminUser:
    summary = identity.user_summary(session, user_id)
    return AdminUser(
        **summary.model_dump(), workspaces=workspace.memberships(session, [user_id]).get(user_id, [])
    )


@router.post("/users", status_code=201, operation_id="createUser")
def create_user(body: NewUserIn, actor: identity.PlatformAdmin, session: DB) -> AdminUser:
    """Create an account with a password and its own workspace, whatever the sign-up settings."""
    identity.check_new_user_role(actor, body.platform_role)
    user = identity.create_user(
        session,
        NewUser.model_validate(body.model_dump(include=set(NewUser.model_fields))),
        platform_role=body.platform_role,
        actor=actor,
    )
    workspace.create_workspace(session, user)
    return _admin_user(session, user.id)


@router.patch("/users/{user_id}", operation_id="updateUser")
def update_user(
    user_id: uuid.UUID, body: UserUpdate, actor: identity.PlatformAdmin, session: DB
) -> AdminUser:
    identity.update_user(session, actor, user_id, body)
    return _admin_user(session, user_id)


@router.post("/users/{user_id}/approve", operation_id="approveUser")
def approve_user(
    user_id: uuid.UUID, actor: identity.PlatformAdmin, request: Request, session: DB
) -> AdminUser:
    """Let a sign-up that waits for approval in: it gets its own workspace and can sign in. With the
    deployer's mail server configured, the user is told by email."""
    user = identity.approve_user(session, actor, user_id)
    if not workspace.has_workspace(session, user.id):
        workspace.create_workspace(session, user)
    mailer: Mailer | None = request.app.state.system_mailer
    if mailer is not None:
        settings: Settings = request.app.state.settings
        login = f"{settings.public_url}/login" if settings.public_url else None
        try:
            mailer.send(identity.approval_message(user, login))
        except MailError as exc:
            log.warning("Approval mail to a new user failed (%s): %s", exc.code, exc.detail)
    return _admin_user(session, user.id)


@router.delete("/users/{user_id}", status_code=204, operation_id="rejectUser")
def reject_user(user_id: uuid.UUID, actor: identity.PlatformAdmin, session: DB) -> None:
    """Turn down a sign-up that waits for approval; the account is deleted. Other users cannot be
    deleted, only disabled."""
    identity.reject_user(session, actor, user_id)


@router.put("/users/{user_id}/password", status_code=204, operation_id="setUserPassword")
def set_password(user_id: uuid.UUID, body: PasswordIn, actor: identity.PlatformAdmin, session: DB) -> None:
    """Set a new password for someone who lost theirs. They are signed out everywhere."""
    identity.set_password(session, actor, user_id, body.password)


@router.delete("/users/{user_id}/mfa", status_code=204, operation_id="resetUserMfa")
def reset_mfa(user_id: uuid.UUID, actor: identity.SuperAdmin, session: DB) -> None:
    """Turn off someone's two-step sign-in when they lost their authenticator and recovery codes.
    They are signed out everywhere and can turn it on again after signing in with their password."""
    identity.reset_mfa(session, actor, user_id)


@router.post("/users/{user_id}/workspaces", status_code=201, operation_id="createUserWorkspace")
def create_user_workspace(
    user_id: uuid.UUID, body: NewWorkspaceIn, actor: identity.PlatformAdmin, session: DB
) -> AdminWorkspace:
    """Another workspace owned by the user (a team or project space), with the defaults for new
    workspaces. The owner invites the others."""
    owner = identity.users_by_id(session, [user_id]).get(user_id)
    if owner is None:
        raise NotFound("用户不存在", code="user_not_found")
    workspace_id = workspace.create_workspace(session, owner, body.name)
    audit.record_security(
        session,
        "admin.workspace_created",
        user_id=owner.id,
        email=owner.email,
        actor_id=actor.id,
        actor_name=actor.display_name,
        details={"workspace_id": str(workspace_id), "name": body.name},
    )
    return _with_counts(session, [workspace.admin_workspace(session, workspace_id)])[0]


# ---------------------------------------------------------------- sign-up links


@router.get("/signup-links", operation_id="listSignupLinks")
def list_signup_links(_: identity.PlatformAdmin, request: Request, session: DB) -> list[SignupLinkOut]:
    return identity.list_signup_links(session, _box(request))


@router.post("/signup-links", status_code=201, operation_id="createSignupLink")
def create_signup_link(
    body: SignupLinkIn, actor: identity.PlatformAdmin, request: Request, session: DB
) -> SignupLinkOut:
    """A link (``/register?invite=<code>``) or code that lets people sign up while registration is by
    link only, and skips approval while it is open. It does nothing while registration is closed."""
    return identity.create_signup_link(session, _box(request), actor, body)


@router.delete("/signup-links/{link_id}", operation_id="revokeSignupLink")
def revoke_signup_link(
    link_id: uuid.UUID, actor: identity.PlatformAdmin, request: Request, session: DB
) -> SignupLinkOut:
    return identity.revoke_signup_link(session, _box(request), actor, link_id)


# ---------------------------------------------------------------- workspaces


def _with_counts(session: Session, items: list[AdminWorkspace]) -> list[AdminWorkspace]:
    counts = accounts.account_counts(session, [w.id for w in items])
    return [w.model_copy(update={"account_count": counts.get(w.id, 0)}) for w in items]


@router.get("/workspaces", operation_id="listAdminWorkspaces")
def list_workspaces(
    _: identity.PlatformAdmin,
    session: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    user: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminWorkspacePage:
    """Every workspace, newest first, with owners, member and account counts, features and limits;
    ``q`` matches the name or an owner, ``user`` keeps those the user belongs to. Never content."""
    page = workspace.admin_workspaces(session, q=q, user_id=user, limit=limit, offset=offset)
    return AdminWorkspacePage(items=_with_counts(session, page.items), total=page.total)


@router.put("/workspaces/{workspace_id}/plan", operation_id="putWorkspacePlan")
def put_workspace_plan(
    workspace_id: uuid.UUID, body: WorkspacePlan, actor: identity.PlatformAdmin, session: DB
) -> AdminWorkspace:
    """Features and limits of one workspace. Lower limits stop new members and accounts; nobody
    already there is removed."""
    updated = workspace.update_plan(session, workspace_id, body)
    audit.record_security(
        session,
        "admin.workspace_plan_changed",
        actor_id=actor.id,
        actor_name=actor.display_name,
        details={"workspace_id": str(workspace_id), "name": updated.name, **_plan_details(body)},
    )
    return _with_counts(session, [updated])[0]


def _plan_details(plan: WorkspacePlan) -> dict[str, object]:
    return {
        "features": [f.value for f in plan.features],
        "max_members": plan.max_members,
        "max_accounts": plan.max_accounts,
    }


@router.get("/workspace-defaults", operation_id="getWorkspaceDefaults")
def get_workspace_defaults(_: identity.PlatformAdmin, session: DB) -> WorkspacePlan:
    """What new workspaces (sign-ups, users created here) start with."""
    return workspace.workspace_defaults(session)


@router.put("/workspace-defaults", operation_id="putWorkspaceDefaults")
def put_workspace_defaults(body: WorkspacePlan, actor: identity.SuperAdmin, session: DB) -> WorkspacePlan:
    saved = workspace.save_workspace_defaults(session, actor, body)
    audit.record_security(
        session,
        "admin.workspace_defaults_changed",
        actor_id=actor.id,
        actor_name=actor.display_name,
        details=_plan_details(saved),
    )
    return saved


# ---------------------------------------------------------------- sign-up policy and mail


@router.get("/system", operation_id="getSystem")
def get_system(_: identity.PlatformAdmin, request: Request, session: DB) -> SystemOut:
    return _system(request, session)


@router.put("/system/registration", operation_id="putRegistration")
def put_registration(
    body: RegistrationSettings, actor: identity.SuperAdmin, request: Request, session: DB
) -> SystemOut:
    if (
        body.mode != RegistrationMode.CLOSED
        and body.email_verification
        and request.app.state.system_mailer is None
    ):
        raise Conflict(
            "没有配置发信服务（THINGPRISM_SMTP_HOST），无法发送注册验证码。请先配置，或关闭「邮箱验证」",
            code="mail_not_configured",
        )
    identity.save_registration_settings(session, actor, body)
    return _system(request, session)


@router.post("/system/mail-test", operation_id="sendSystemTestMail")
def send_test_mail(actor: identity.SuperAdmin, request: Request) -> MailTestOut:
    """Send a test message to the current super admin's own address."""
    mailer: Mailer | None = request.app.state.system_mailer
    if mailer is None:
        raise Conflict("没有配置发信服务（THINGPRISM_SMTP_HOST）", code="mail_not_configured")
    try:
        mailer.send(
            Mail(
                to=actor.email,
                subject="ThingPrism 测试邮件",
                text="这是一封测试邮件。收到它说明 ThingPrism 可以发送注册验证码了。\n",
            )
        )
    except MailError as exc:
        log.warning("Test mail failed (%s): %s", exc.code, exc.detail)
        raise BadGateway(
            f"测试邮件没有发出去：{exc.message}", code="mail_failed", details={"detail": exc.detail}
        ) from None
    return MailTestOut(to=actor.email)


# ---------------------------------------------------------------- phone access


@router.put("/phone-access", operation_id="putPhoneAccess")
def put_phone_access(
    body: PhoneAccessIn, actor: identity.SuperAdmin, request: Request, session: DB
) -> PhoneAccessOut:
    """允许手机连接 on a desktop or source install: open (or close) a second listener on every
    interface at ``port``, now, without a restart. 409 when the port cannot be opened (nothing is
    saved then) and on Docker deployments."""
    return phone.set_access(
        session, request.app.state.settings, request.app.state.phone_listener, actor, body
    )


def _system(request: Request, session: Session) -> SystemOut:
    settings: Settings = request.app.state.settings
    clients = request.app.state.oauth_clients
    return SystemOut(
        registration=identity.registration_settings(session),
        mail_configured=request.app.state.system_mailer is not None,
        mail_sender=(settings.mail_from or settings.smtp_username) if settings.smtp_host else None,
        providers=[OAuthProviderOut(id=provider, name=client.name) for provider, client in clients.items()],
        public_url=settings.public_url,
    )
