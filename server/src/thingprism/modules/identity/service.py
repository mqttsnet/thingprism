"""Users and login sessions. Other modules use ``current_user`` and the functions here, never the models."""

import uuid
from collections.abc import Collection
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thingprism.core.db import DB, utcnow
from thingprism.core.errors import Conflict, NotFound, Unauthorized
from thingprism.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    hash_password,
    new_token,
    token_digest,
    verify_password,
)
from thingprism.integrations.oauth import OAuthProvider, Profile

from .models import AuthSession, User, UserIdentity
from .schemas import IdentityOut, NewUser, UserOut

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


def current_user(request: Request, session: DB) -> UserOut:
    """FastAPI dependency: the logged-in user, or 401."""
    token = request.cookies.get(SESSION_COOKIE)
    user = user_for_token(session, token) if token else None
    if user is None:
        raise Unauthorized("请先登录")
    return user


CurrentUser = Annotated[UserOut, Depends(current_user)]


# ---------------------------------------------------------------- Google and GitHub accounts


class OAuthRefused(Exception):
    """Why an external account cannot sign in or be linked. The web app shows a message per code:

    ``no_account``: no user has one of the account's verified addresses, and it is not linked.
    ``no_verified_email``: the account has no verified address to match and is not linked.
    ``account_disabled``: the matching user is deactivated.
    ``identity_taken``: the account is linked to another user.
    ``other_account_linked``: the user already linked another account of this provider.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def user_for_profile(session: Session, provider: OAuthProvider, profile: Profile) -> UserOut:
    """The user an external account signs in as.

    A linked account signs in as its user. Otherwise the account is matched by its verified
    addresses (primary first) to an existing user and linked to it. Users are never created here:
    people join a workspace through setup or, later, an invitation.
    """
    # Every refusal comes before the first write: the callback commits even when it refuses.
    identity = _identity(session, provider, profile.subject)
    if identity is not None:
        user = session.get(User, identity.user_id)
    else:
        if not profile.emails:
            raise OAuthRefused("no_verified_email")
        found = {u.email: u for u in session.scalars(select(User).where(User.email.in_(profile.emails)))}
        user = next((found[e] for e in profile.emails if e in found), None)
        if user is None:
            raise OAuthRefused("no_account")
    if user is None or not user.is_active:
        raise OAuthRefused("account_disabled")
    if identity is None:
        if _user_identity(session, user.id, provider) is not None:
            raise OAuthRefused("other_account_linked")
        identity = UserIdentity(user_id=user.id, provider=provider.value, subject=profile.subject, label="")
        session.add(identity)
    identity.label = profile.label
    identity.last_used_at = utcnow()
    session.flush()
    return UserOut.model_validate(user)


def link_identity(session: Session, user: UserOut, provider: OAuthProvider, profile: Profile) -> None:
    """Bind an external account to ``user``. Binding the same account again only refreshes it."""
    identity = _identity(session, provider, profile.subject)
    if identity is not None and identity.user_id != user.id:
        raise OAuthRefused("identity_taken")
    if identity is None:
        if _user_identity(session, user.id, provider) is not None:
            raise OAuthRefused("other_account_linked")
        identity = UserIdentity(user_id=user.id, provider=provider.value, subject=profile.subject, label="")
        session.add(identity)
    identity.label = profile.label
    session.flush()


def list_identities(session: Session, user: UserOut) -> list[IdentityOut]:
    rows = session.scalars(
        select(UserIdentity).where(UserIdentity.user_id == user.id).order_by(UserIdentity.created_at)
    )
    return [IdentityOut.model_validate(row) for row in rows]


def unlink_identity(session: Session, user: UserOut, provider: OAuthProvider) -> None:
    """Remove a linked account. The password keeps working, so the user cannot be locked out."""
    identity = _user_identity(session, user.id, provider)
    if identity is None:
        raise NotFound("没有绑定这个登录方式", code="identity_not_found")
    session.delete(identity)


def _identity(session: Session, provider: OAuthProvider, subject: str) -> UserIdentity | None:
    return session.scalar(
        select(UserIdentity).where(UserIdentity.provider == provider.value, UserIdentity.subject == subject)
    )


def _user_identity(session: Session, user_id: uuid.UUID, provider: OAuthProvider) -> UserIdentity | None:
    return session.scalar(
        select(UserIdentity).where(UserIdentity.user_id == user_id, UserIdentity.provider == provider.value)
    )
