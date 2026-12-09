import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, BadGateway, Conflict, ErrorResponse
from thingprism.integrations.mail import Mailer, MailError
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import (
    CodeRequest,
    CodeSent,
    RegisterIn,
    RegistrationSettings,
    UserOut,
)

from . import service
from .schemas import Role, SetupIn, SetupStatus, WorkspaceOut

log = logging.getLogger("thingprism")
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


@router.get("/register", operation_id="getRegistrationStatus")
def registration_status(session: DB) -> RegistrationSettings:
    """Whether people may sign up here, and with which address domains."""
    return identity.registration_settings(session)


@router.post(
    "/register/code",
    status_code=202,
    operation_id="sendRegistrationCode",
    responses={429: {"model": ErrorResponse, "description": "A code was sent too recently"}},
)
def send_registration_code(body: CodeRequest, request: Request, session: DB) -> CodeSent:
    """Email a six-digit code to an address that may register."""
    email = identity.registration_check(session, body.email)
    mailer: Mailer | None = request.app.state.mailer
    if mailer is None:
        raise Conflict("管理员还没有配置发信服务，暂时无法注册", code="mail_not_configured")
    code = identity.new_code(session, email)
    try:
        mailer.send(identity.code_message(email, code))
    except MailError as exc:
        log.warning("Sending a registration code failed (%s): %s", exc.code, exc.detail)
        raise BadGateway("验证码邮件没有发出去，请稍后重试", code="mail_failed") from None
    identity.store_code(session, email, code)
    return CodeSent(
        resend_after=int(identity.CODE_RESEND.total_seconds()),
        expires_in=int(identity.CODE_TTL.total_seconds()),
    )


@router.post("/register", operation_id="register")
def register(body: RegisterIn, request: Request, response: Response, session: DB) -> UserOut:
    """Create the account and its own workspace, then sign in."""
    settings: Settings = request.app.state.settings
    user = identity.register(session, body)
    service.create_workspace(session, user)
    token = identity.start_session(session, user, settings.session_days)
    identity.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    return user


@router.get("/workspaces", operation_id="listWorkspaces")
def list_workspaces(user: identity.CurrentUser, session: DB) -> list[WorkspaceOut]:
    return service.list_workspaces(session, user)


@router.get("/workspaces/{workspace_id}", operation_id="getWorkspace")
def get_workspace(
    ctx: Annotated[service.WorkspaceContext, Depends(service.require_role(Role.VIEWER))], session: DB
) -> WorkspaceOut:
    return service.get_workspace(session, ctx)
