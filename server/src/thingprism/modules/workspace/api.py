import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut
from thingprism.modules.notifications import service as notifications

from . import service
from .schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationCreated,
    InvitationInfo,
    InvitationOut,
    MemberOut,
    MemberUpdate,
    Role,
    SetupIn,
    SetupStatus,
    WorkspaceOut,
)

router = APIRouter(prefix="/api", tags=["workspace"], responses=ERROR_RESPONSES)


@router.get("/setup", operation_id="getSetupStatus")
def setup_status(session: DB) -> SetupStatus:
    return SetupStatus(required=not identity.has_users(session))


@router.post("/setup", operation_id="runSetup")
def setup(body: SetupIn, request: Request, response: Response, session: DB) -> UserOut:
    settings: Settings = request.app.state.settings
    user = service.run_setup(session, body, request.app.state.setup_token)
    token = identity.start_session(session, user, settings.session_days)
    identity.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    request.app.state.setup_token = None
    (settings.data_dir / "setup-token").unlink(missing_ok=True)
    return user


@router.get("/workspaces", operation_id="listWorkspaces")
def list_workspaces(user: identity.CurrentUser, session: DB) -> list[WorkspaceOut]:
    return service.list_workspaces(session, user)


@router.get("/workspaces/{workspace_id}", operation_id="getWorkspace")
def get_workspace(
    ctx: Annotated[service.WorkspaceContext, Depends(service.require_role(Role.VIEWER))], session: DB
) -> WorkspaceOut:
    return service.get_workspace(session, ctx)


Viewer = Annotated[service.WorkspaceContext, Depends(service.require_role(Role.VIEWER))]
Admin = Annotated[service.WorkspaceContext, Depends(service.require_role(Role.ADMIN))]


@router.get("/workspaces/{workspace_id}/members", operation_id="listMembers")
def list_members(ctx: Viewer, session: DB) -> list[MemberOut]:
    return service.list_members(session, ctx)


@router.patch("/workspaces/{workspace_id}/members/{user_id}", operation_id="updateMember")
def update_member(user_id: uuid.UUID, body: MemberUpdate, ctx: Admin, session: DB) -> MemberOut:
    return service.update_member_role(session, ctx, user_id, body.role)


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=204, operation_id="removeMember")
def remove_member(user_id: uuid.UUID, ctx: Admin, session: DB) -> None:
    service.remove_member(session, ctx, user_id)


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
        session_token = identity.start_session(session, member, settings.session_days)
        identity.set_session_cookies(
            response, session_token, days=settings.session_days, secure=settings.cookie_secure
        )
    return next(w for w in service.list_workspaces(session, member) if w.id == workspace_id)
