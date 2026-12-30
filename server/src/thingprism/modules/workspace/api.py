import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, BadGateway, Conflict, ErrorResponse, TooManyRequests
from thingprism.core.ratelimit import RateLimit
from thingprism.integrations.mail import Mailer, MailError
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import (
    CodeRequest,
    CodeSent,
    RegisterIn,
    RegisterOut,
    RegistrationStatus,
    UserOut,
)
from thingprism.modules.notifications import service as notifications

from . import permissions, service
from .schemas import (
    CustomRoleIn,
    CustomRoleOut,
    CustomRoleUpdate,
    InvitationAccept,
    InvitationCreate,
    InvitationCreated,
    InvitationInfo,
    InvitationOut,
    MemberOut,
    MemberRemoved,
    MemberUpdate,
    PermissionOut,
    Role,
    SetupIn,
    SetupStatus,
    WorkspaceOut,
)

log = logging.getLogger("thingprism")
router = APIRouter(prefix="/api", tags=["workspace"], responses=ERROR_RESPONSES)


@router.get("/setup", operation_id="getSetupStatus")
def setup_status(session: DB) -> SetupStatus:
    return SetupStatus(required=not identity.has_users(session))


@router.post("/setup", operation_id="runSetup")
def setup(body: SetupIn, request: Request, response: Response, session: DB) -> UserOut:
    settings: Settings = request.app.state.settings
    user = service.run_setup(
        session,
        body,
        request.app.state.setup_token,
        mail_configured=request.app.state.system_mailer is not None,
    )
    identity.record_signup(session, user, "setup")
    token = identity.start_session(session, user, settings.session_days, method="setup")
    identity.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    request.app.state.setup_token = None
    (settings.data_dir / "setup-token").unlink(missing_ok=True)
    return user


@router.get("/register", operation_id="getRegistrationStatus")
def registration_status(
    session: DB, invite: Annotated[str | None, Query(max_length=40)] = None
) -> RegistrationStatus:
    """Whether a visitor (with the code of the sign-up link they opened, if any) may sign up, and how."""
    return identity.registration_status(session, invite)


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _limit(request: Request, kind: str) -> tuple[RateLimit, str]:
    limits: dict[str, RateLimit] = request.app.state.signup_limits
    key = f"{kind}:{_client(request)}"
    wait = limits[kind].wait(key)
    if wait:
        raise TooManyRequests(
            "这个网络注册太频繁了，请稍后再试", code="signup_limit", details={"retry_after": wait}
        )
    return limits[kind], key


@router.post(
    "/register/code",
    status_code=202,
    operation_id="sendRegistrationCode",
    responses={429: {"model": ErrorResponse, "description": "A code was sent too recently"}},
)
def send_registration_code(body: CodeRequest, request: Request, session: DB) -> CodeSent:
    """Email a six-digit code to an address that may register."""
    limit, key = _limit(request, "code")
    limit.hit(key)  # refused or not: a refusal tells who has a user here
    email = identity.registration_check(session, body.email, body.invite).email
    mailer: Mailer | None = request.app.state.system_mailer
    if mailer is None:
        raise Conflict("管理员还没有配置发信服务，暂时无法注册", code="sign_up_without_mail")
    code = identity.new_code(session, email)
    try:
        mailer.send(identity.code_message(email, code))
    except MailError as exc:
        log.warning("Sending a registration code failed (%s): %s", exc.code, exc.detail)
        raise BadGateway("验证码邮件没有发出去，请稍后重试", code="code_not_sent") from None
    identity.store_code(session, email, code)
    return CodeSent(
        resend_after=int(identity.CODE_RESEND.total_seconds()),
        expires_in=int(identity.CODE_TTL.total_seconds()),
    )


@router.post(
    "/register",
    operation_id="register",
    responses={429: {"model": ErrorResponse, "description": "Too many sign-ups from this network"}},
)
def register(body: RegisterIn, request: Request, response: Response, session: DB) -> RegisterOut:
    """Create the account. It gets its own workspace and is signed in, unless it has to wait for a
    platform admin's approval (``pending``): then the workspace comes with the approval."""
    limit, key = _limit(request, "register")
    settings: Settings = request.app.state.settings
    try:
        user, pending = identity.register(session, body)
    except Conflict:
        limit.hit(key)  # it tells who has a user here
        raise
    limit.hit(key)
    if not pending:
        service.create_workspace(session, user)
        token = identity.start_session(session, user, settings.session_days, method="register")
        identity.set_session_cookies(
            response, token, days=settings.session_days, secure=settings.cookie_secure
        )
    return RegisterOut(user=user, pending=pending)


@router.get("/roles", operation_id="listPermissions")
def list_permissions(_: identity.CurrentUser) -> list[PermissionOut]:
    """What each workspace role may do (the permission catalogue and the four presets)."""
    return [
        PermissionOut(
            key=p.key,
            label=p.label,
            risk=p.risk.value,
            feature=permissions.feature_of(p.key),
            roles=[r for r in Role if p.key in permissions.ROLE_PERMISSIONS[r]],
        )
        for p in permissions.PERMISSIONS
    ]


@router.get("/workspaces", operation_id="listWorkspaces")
def list_workspaces(user: identity.CurrentUser, session: DB) -> list[WorkspaceOut]:
    return service.list_workspaces(session, user)


@router.get("/workspaces/{workspace_id}", operation_id="getWorkspace")
def get_workspace(
    ctx: Annotated[service.WorkspaceContext, Depends(service.require_role(Role.VIEWER))], session: DB
) -> WorkspaceOut:
    return service.get_workspace(session, ctx)


Viewer = Annotated[service.WorkspaceContext, Depends(service.require_role(Role.VIEWER))]
Admin = Annotated[service.WorkspaceContext, Depends(service.require_permission("workspace.members"))]
Owner = Annotated[service.WorkspaceContext, Depends(service.require_permission("workspace.owner"))]


@router.get("/workspaces/{workspace_id}/roles", operation_id="listCustomRoles")
def list_custom_roles(ctx: Viewer, session: DB) -> list[CustomRoleOut]:
    """Custom permission roles defined in this workspace."""
    return service.list_custom_roles(session, ctx)


@router.post("/workspaces/{workspace_id}/roles", status_code=201, operation_id="createCustomRole")
def create_custom_role(body: CustomRoleIn, ctx: Owner, session: DB) -> CustomRoleOut:
    return service.create_custom_role(session, ctx, body)


@router.patch("/workspaces/{workspace_id}/roles/{role_id}", operation_id="updateCustomRole")
def update_custom_role(role_id: uuid.UUID, body: CustomRoleUpdate, ctx: Owner, session: DB) -> CustomRoleOut:
    return service.update_custom_role(session, ctx, role_id, body)


@router.delete("/workspaces/{workspace_id}/roles/{role_id}", status_code=204, operation_id="deleteCustomRole")
def delete_custom_role(role_id: uuid.UUID, ctx: Owner, session: DB) -> None:
    service.delete_custom_role(session, ctx, role_id)


@router.get("/workspaces/{workspace_id}/members", operation_id="listMembers")
def list_members(ctx: Viewer, session: DB) -> list[MemberOut]:
    return service.list_members(session, ctx)


@router.patch("/workspaces/{workspace_id}/members/{user_id}", operation_id="updateMember")
def update_member(user_id: uuid.UUID, body: MemberUpdate, ctx: Admin, session: DB) -> MemberOut:
    return service.update_member_role(session, ctx, user_id, body.role, custom_role_id=body.custom_role_id)


@router.delete("/workspaces/{workspace_id}/members/{user_id}", operation_id="removeMember")
def remove_member(user_id: uuid.UUID, ctx: Admin, session: DB) -> MemberRemoved:
    """Takes back keys, shares and sign-ins at once; cannot be undone. Their own accounts, computers and
    files are not touched. The answer lists what an admin still has to do at the vendors."""
    return MemberRemoved(left_to_do=service.remove_member(session, ctx, user_id))


@router.post("/workspaces/{workspace_id}/leave", status_code=204, operation_id="leaveWorkspace")
def leave_workspace(ctx: Viewer, session: DB) -> None:
    service.leave(session, ctx)


@router.get("/workspaces/{workspace_id}/invitations", operation_id="listInvitations")
def list_invitations(ctx: Admin, session: DB) -> list[InvitationOut]:
    invitations = service.list_invitations(session, ctx)
    sent = notifications.deliveries(session, [i.id for i in invitations])
    return [i.model_copy(update={"email_delivery": sent.get(i.id)}) for i in invitations]


@router.post("/workspaces/{workspace_id}/invitations", status_code=201, operation_id="createInvitation")
def create_invitation(body: InvitationCreate, ctx: Admin, session: DB) -> InvitationCreated:
    """An invitation link (``/invite/<token>``). The token is returned only here. With ``send_email``
    the link is also mailed to ``email``; the mail goes out in the background."""
    created = service.create_invitation(session, ctx, body)
    if body.send_email and created.email:
        notifications.queue_invitation(
            session,
            ctx,
            invitation_id=created.id,
            email=created.email,
            token=created.token,
            role=created.role,
            expires_at=created.expires_at,
        )
        created.email_delivery = notifications.deliveries(session, [created.id]).get(created.id)
    return created


@router.delete("/workspaces/{workspace_id}/invitations/{invitation_id}", operation_id="revokeInvitation")
def revoke_invitation(invitation_id: uuid.UUID, ctx: Admin, session: DB) -> InvitationOut:
    return service.revoke_invitation(session, ctx, invitation_id)


@router.get("/invitations/{token}", operation_id="getInvitation")
def get_invitation(token: str, session: DB) -> InvitationInfo:
    """What the invitation offers; public, so the page can show it before logging in."""
    return service.invitation_info(session, token)


@router.post("/invitations/{token}/accept", operation_id="acceptInvitation")
def accept_invitation(
    token: str,
    body: InvitationAccept,
    request: Request,
    response: Response,
    user: identity.OptionalUser,
    session: DB,
) -> WorkspaceOut:
    """Join the workspace: as the logged-in user, or by creating an account (then logged in)."""
    member, workspace_id, created = service.accept_invitation(session, token, user, body)
    if created:
        settings: Settings = request.app.state.settings
        identity.record_signup(session, member, "invitation", workspace_id=str(workspace_id))
        session_token = identity.start_session(session, member, settings.session_days, method="invitation")
        identity.set_session_cookies(
            response, session_token, days=settings.session_days, secure=settings.cookie_secure
        )
    return next(w for w in service.list_workspaces(session, member) if w.id == workspace_id)
