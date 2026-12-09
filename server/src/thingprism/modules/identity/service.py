"""Users and login sessions. Other modules use ``current_user`` and the functions here, never the models."""

import uuid
from collections.abc import Collection
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thingprism.core.db import DB, utcnow
from thingprism.core.errors import Conflict, Forbidden, Unauthorized
from thingprism.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    hash_password,
    new_token,
    token_digest,
    verify_password,
)

from .models import AuthSession, User
from .schemas import NewUser, PasswordChange, ProfileUpdate, UserOut

# Verifying against a fixed hash keeps login timing the same for unknown emails.
_DUMMY_HASH = hash_password("thingprism-timing-equaliser")


def normalize_email(email: str) -> str:
    return email.strip().lower()


def has_users(session: Session) -> bool:
    return session.scalar(select(User.id).limit(1)) is not None


def display_names(session: Session, user_ids: Collection[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Display names for authorship labels (revisions, drafts, audit)."""
    wanted = {i for i in user_ids if i is not None}
    if not wanted:
        return {}
    rows = session.execute(select(User.id, User.display_name).where(User.id.in_(wanted)))
    return {user_id: name for user_id, name in rows}


def users_by_id(session: Session, user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, UserOut]:
    wanted = set(user_ids)
    if not wanted:
        return {}
    return {u.id: UserOut.model_validate(u) for u in session.scalars(select(User).where(User.id.in_(wanted)))}


def user_id_by_email(session: Session, email: str) -> uuid.UUID | None:
    return session.scalar(select(User.id).where(User.email == normalize_email(email)))


def email_exists(session: Session, email: str) -> bool:
    return bool(
        session.scalar(select(func.count()).select_from(User).where(User.email == normalize_email(email)))
    )


def update_profile(session: Session, user: UserOut, data: ProfileUpdate) -> UserOut:
    record = session.get(User, user.id)
    if record is None:  # pragma: no cover - the session's user exists
        raise Unauthorized("请先登录")
    record.display_name = data.display_name.strip()
    session.flush()
    return UserOut.model_validate(record)


def change_password(session: Session, user: UserOut, data: PasswordChange, keep_token: str | None) -> None:
    """Set a new password and end the user's other sessions."""
    record = session.get(User, user.id)
    if record is None or not verify_password(record.password_hash, data.current_password):
        raise Forbidden("当前密码不正确", code="wrong_password")
    record.password_hash = hash_password(data.new_password)
    keep = token_digest(keep_token) if keep_token else ""
    for auth in session.scalars(select(AuthSession).where(AuthSession.user_id == user.id)):
        if auth.token_digest != keep:
            session.delete(auth)
    session.flush()


def set_password(session: Session, email: str, password: str) -> bool:
    """For the command line: reset a password and end every session of that user."""
    record = session.scalar(select(User).where(User.email == normalize_email(email)))
    if record is None:
        return False
    record.password_hash = hash_password(password)
    for auth in session.scalars(select(AuthSession).where(AuthSession.user_id == record.id)):
        session.delete(auth)
    session.flush()
    return True


def create_user(session: Session, data: NewUser) -> UserOut:
    email = normalize_email(data.email)
    if session.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise Conflict("该邮箱已被使用", code="email_taken")
    user = User(
        email=email, display_name=data.display_name.strip(), password_hash=hash_password(data.password)
    )
    session.add(user)
    session.flush()
    return UserOut.model_validate(user)


def authenticate(session: Session, email: str, password: str) -> UserOut | None:
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        verify_password(_DUMMY_HASH, password)
        return None
    if not user.is_active or not verify_password(user.password_hash, password):
        return None
    return UserOut.model_validate(user)


def start_session(session: Session, user: UserOut, days: int) -> str:
    token = new_token()
    session.add(
        AuthSession(
            user_id=user.id, token_digest=token_digest(token), expires_at=utcnow() + timedelta(days=days)
        )
    )
    session.flush()
    return token


def end_session(session: Session, token: str) -> None:
    record = session.scalar(select(AuthSession).where(AuthSession.token_digest == token_digest(token)))
    if record is not None:
        session.delete(record)


def user_for_token(session: Session, token: str) -> UserOut | None:
    row = session.execute(
        select(User, AuthSession)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_digest == token_digest(token))
    ).first()
    if row is None:
        return None
    user, auth = row
    if auth.expires_at <= utcnow() or not user.is_active:
        return None
    return UserOut.model_validate(user)


def set_session_cookies(response: Response, token: str, *, days: int, secure: bool) -> None:
    max_age = days * 86400
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True, samesite="lax", secure=secure, path="/"
    )
    # Readable by the SPA, echoed back in the X-CSRF-Token header (double-submit).
    response.set_cookie(
        CSRF_COOKIE, new_token(), max_age=max_age, httponly=False, samesite="lax", secure=secure, path="/"
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def optional_user(request: Request, session: DB) -> UserOut | None:
    """FastAPI dependency: the logged-in user, or None."""
    token = request.cookies.get(SESSION_COOKIE)
    return user_for_token(session, token) if token else None


def current_user(request: Request, session: DB) -> UserOut:
    """FastAPI dependency: the logged-in user, or 401."""
    token = request.cookies.get(SESSION_COOKIE)
    user = user_for_token(session, token) if token else None
    if user is None:
        raise Unauthorized("请先登录")
    return user


CurrentUser = Annotated[UserOut, Depends(current_user)]

OptionalUser = Annotated[UserOut | None, Depends(optional_user)]
