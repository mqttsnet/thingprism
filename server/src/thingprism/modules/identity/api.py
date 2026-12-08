from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.db import get_session
from thingprism.core.errors import ERROR_RESPONSES, Unauthorized
from thingprism.core.security import SESSION_COOKIE

from . import service
from .schemas import LoginIn, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"], responses=ERROR_RESPONSES)
DB = Annotated[Session, Depends(get_session)]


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
