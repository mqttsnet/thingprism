from fastapi import APIRouter, Request, Response

from thingprism.core.config import Settings
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES, Unauthorized
from thingprism.core.security import SESSION_COOKIE

from . import service
from .schemas import LoginIn, PasswordChange, ProfileUpdate, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"], responses=ERROR_RESPONSES)


@router.post("/login", operation_id="login")
def login(body: LoginIn, request: Request, response: Response, session: DB) -> UserOut:
    user = service.authenticate(session, body.email, body.password)
    if user is None:
        raise Unauthorized("邮箱或密码不正确", code="invalid_credentials")
    settings: Settings = request.app.state.settings
    token = service.start_session(session, user, settings.session_days)
    service.set_session_cookies(response, token, days=settings.session_days, secure=settings.cookie_secure)
    return user


@router.post("/logout", status_code=204, operation_id="logout")
def logout(request: Request, response: Response, session: DB) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        service.end_session(session, token)
    service.clear_session_cookies(response)


@router.get("/me", operation_id="getMe")
def me(user: service.CurrentUser) -> UserOut:
    return user


@router.patch("/me", operation_id="updateMe")
def update_me(body: ProfileUpdate, user: service.CurrentUser, session: DB) -> UserOut:
    return service.update_profile(session, user, body)


@router.post("/password", status_code=204, operation_id="changePassword")
def change_password(body: PasswordChange, request: Request, user: service.CurrentUser, session: DB) -> None:
    """Change the password; other sessions of this user are logged out."""
    service.change_password(session, user, body, request.cookies.get(SESSION_COOKIE))
