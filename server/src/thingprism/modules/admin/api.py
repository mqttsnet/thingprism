"""Installation administration for super admins: users, registration and mail.

Super admins are separate from workspace roles: the first user (first-run setup) is one, and they
can make others. They manage accounts, not the content inside workspaces.
"""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, BadGateway, Conflict
from thingprism.integrations.mail import Mail, Mailer, MailError
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import (
    NewUser,
    OAuthProviderOut,
    PasswordIn,
    RegistrationSettings,
    UserPage,
    UserSummary,
    UserUpdate,
)
from thingprism.modules.workspace import service as workspace

from .schemas import MailTestOut, NewUserIn, SystemOut

log = logging.getLogger("thingprism")
router = APIRouter(prefix="/api/admin", tags=["admin"], responses=ERROR_RESPONSES)


@router.get("/users", operation_id="listUsers")
def list_users(
    _: identity.SuperAdmin,
    session: DB,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserPage:
    return identity.list_users(session, q=q, limit=limit, offset=offset)


@router.post("/users", status_code=201, operation_id="createUser")
def create_user(body: NewUserIn, actor: identity.SuperAdmin, session: DB) -> UserSummary:
    """Create an account with a password and its own workspace, whether or not registration is open."""
    user = identity.create_user(
        session,
        NewUser.model_validate(body.model_dump(include=set(NewUser.model_fields))),
        is_superadmin=body.is_superadmin,
        actor=actor,
    )
    workspace.create_workspace(session, user)
    return identity.user_summary(session, user.id)


@router.patch("/users/{user_id}", operation_id="updateUser")
def update_user(user_id: uuid.UUID, body: UserUpdate, actor: identity.SuperAdmin, session: DB) -> UserSummary:
    return identity.update_user(session, actor, user_id, body)


@router.put("/users/{user_id}/password", status_code=204, operation_id="setUserPassword")
def set_password(user_id: uuid.UUID, body: PasswordIn, actor: identity.SuperAdmin, session: DB) -> None:
    """Set a new password for someone who lost theirs. They are signed out everywhere."""
    identity.set_password(session, actor, user_id, body.password)


@router.delete("/users/{user_id}/mfa", status_code=204, operation_id="resetUserMfa")
def reset_mfa(user_id: uuid.UUID, actor: identity.SuperAdmin, session: DB) -> None:
    """Turn off someone's two-step sign-in when they lost their authenticator and recovery codes.
    They are signed out everywhere and can turn it on again after signing in with their password."""
    identity.reset_mfa(session, actor, user_id)


@router.get("/system", operation_id="getSystem")
def get_system(_: identity.SuperAdmin, request: Request, session: DB) -> SystemOut:
    return _system(request, session)


@router.put("/system/registration", operation_id="putRegistration")
def put_registration(
    body: RegistrationSettings, actor: identity.SuperAdmin, request: Request, session: DB
) -> SystemOut:
    if body.open and request.app.state.system_mailer is None:
        raise Conflict(
            "没有配置发信服务（THINGPRISM_SMTP_HOST），无法发送注册验证码", code="mail_not_configured"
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
