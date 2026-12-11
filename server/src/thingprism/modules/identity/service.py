"""Users and login sessions. Other modules use ``current_user`` and the functions here, never the models."""

import math
import secrets
import uuid
from collections.abc import Collection
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core.db import DB, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound, TooManyRequests, Unauthorized
from thingprism.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    hash_password,
    new_token,
    token_digest,
    tokens_match,
    verify_password,
)
from thingprism.integrations.mail import Mail
from thingprism.integrations.oauth import OAuthProvider, Profile

from .models import AuthSession, EmailCode, SystemSettings, User, UserIdentity
from .schemas import (
    IdentityOut,
    NewUser,
    PasswordChange,
    ProfileUpdate,
    RegisterIn,
    RegistrationSettings,
    UserOut,
    UserPage,
    UserSummary,
    UserUpdate,
)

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


def superadmin_ids(session: Session) -> list[uuid.UUID]:
    """Active super admins, for installation-wide notices (a new version, for example)."""
    return list(
        session.scalars(select(User.id).where(User.is_superadmin.is_(True), User.is_active.is_(True))).all()
    )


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


def create_user(session: Session, data: NewUser, *, is_superadmin: bool = False) -> UserOut:
    email = normalize_email(data.email)
    if session.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise Conflict("该邮箱已被使用", code="email_taken")
    user = User(
        email=email,
        display_name=data.display_name.strip(),
        password_hash=hash_password(data.password),
        is_superadmin=is_superadmin,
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
    now = utcnow()
    session.add(
        AuthSession(user_id=user.id, token_digest=token_digest(token), expires_at=now + timedelta(days=days))
    )
    session.execute(update(User).where(User.id == user.id).values(last_login_at=now))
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


def require_superadmin(user: CurrentUser) -> UserOut:
    """FastAPI dependency: the logged-in user if they are a super admin, else 403."""
    if not user.is_superadmin:
        raise Forbidden("需要超级管理员权限", code="superadmin_required")
    return user


SuperAdmin = Annotated[UserOut, Depends(require_superadmin)]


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


# ---------------------------------------------------------------- registration with an email code

CODE_TTL = timedelta(minutes=10)
CODE_RESEND = timedelta(seconds=60)
CODES_PER_HOUR = 5
CODE_ATTEMPTS = 5
_REGISTER = "register"


def registration_settings(session: Session) -> RegistrationSettings:
    row = session.get(SystemSettings, 1)
    if row is None:
        return RegistrationSettings(open=False, domains=[])
    return RegistrationSettings(open=row.registration_open, domains=list(row.registration_domains))


def save_registration_settings(session: Session, actor: UserOut, data: RegistrationSettings) -> None:
    row = session.get(SystemSettings, 1)
    if row is None:
        row = SystemSettings(id=1, updated_at=utcnow())
        session.add(row)
    row.registration_open = data.open
    row.registration_domains = list(data.domains)
    row.updated_at = utcnow()
    row.updated_by = actor.id
    session.flush()


def registration_check(session: Session, email: str) -> str:
    """The normalized address, if a new user may register with it now."""
    settings = registration_settings(session)
    if not settings.open:
        raise Forbidden("暂未开放注册，请联系管理员", code="registration_closed")
    email = normalize_email(email)
    if settings.domains and email.rpartition("@")[2] not in settings.domains:
        allowed = "、".join(f"@{d}" for d in settings.domains)
        raise Forbidden(
            f"只能使用 {allowed} 邮箱注册", code="domain_not_allowed", details={"domains": settings.domains}
        )
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise Conflict("该邮箱已注册，请直接登录", code="email_taken")
    return email


def new_code(session: Session, email: str) -> str:
    """A fresh code for ``email``, unless one was sent too recently. Store it once it has been sent."""
    now = utcnow()
    recent = session.scalars(
        select(EmailCode.created_at)
        .where(
            EmailCode.email == email,
            EmailCode.purpose == _REGISTER,
            EmailCode.created_at > now - timedelta(hours=1),
        )
        .order_by(EmailCode.created_at.desc())
    ).all()
    if recent and recent[0] > now - CODE_RESEND:
        wait = math.ceil((recent[0] + CODE_RESEND - now).total_seconds())
        raise TooManyRequests(
            f"请 {wait} 秒后再获取验证码", code="code_cooldown", details={"retry_after": wait}
        )
    if len(recent) >= CODES_PER_HOUR:
        raise TooManyRequests("获取验证码太频繁，请一小时后再试", code="code_limit")
    return f"{secrets.randbelow(1_000_000):06d}"


def code_message(email: str, code: str) -> Mail:
    minutes = int(CODE_TTL.total_seconds() // 60)
    return Mail(
        to=email,
        subject=f"ThingPrism 注册验证码 {code}",
        text=(
            f"你正在注册 ThingPrism，验证码是：\n\n    {code}\n\n"
            f"{minutes} 分钟内有效。如果不是你本人操作，请忽略这封邮件。\n"
        ),
    )


def store_code(session: Session, email: str, code: str) -> None:
    """Keep the digest of a code that was sent. Earlier codes for the address stop working."""
    now = utcnow()
    session.execute(
        update(EmailCode)
        .where(EmailCode.email == email, EmailCode.purpose == _REGISTER, EmailCode.expires_at > now)
        .values(expires_at=now)
    )
    session.execute(delete(EmailCode).where(EmailCode.created_at < now - timedelta(days=1)))
    session.add(
        EmailCode(
            email=email, purpose=_REGISTER, code_digest=_code_digest(email, code), expires_at=now + CODE_TTL
        )
    )
    session.flush()


def register(session: Session, data: RegisterIn) -> UserOut:
    """Create a user from a registration form whose email code checks out."""
    email = registration_check(session, data.email)
    _use_code(session, email, data.code)
    return create_user(session, NewUser.model_validate(data.model_dump(include=set(NewUser.model_fields))))


def _use_code(session: Session, email: str, code: str) -> None:
    now = utcnow()
    row = session.scalar(
        select(EmailCode)
        .where(EmailCode.email == email, EmailCode.purpose == _REGISTER, EmailCode.expires_at > now)
        .order_by(EmailCode.created_at.desc())
        .limit(1)
    )
    if row is None or row.attempts >= CODE_ATTEMPTS:
        raise AppError("验证码已失效，请重新获取", code="code_expired")
    if not tokens_match(row.code_digest, _code_digest(email, code)):
        row.attempts += 1
        # The request fails, which rolls the session back: commit first so wrong guesses count.
        session.commit()
        left = CODE_ATTEMPTS - row.attempts
        hint = f"，还可以再试 {left} 次" if left else "，请重新获取"
        raise AppError(f"验证码不正确{hint}", code="code_invalid")
    session.delete(row)


def _code_digest(email: str, code: str) -> str:
    return token_digest(f"{_REGISTER}:{email}:{code}")


# ---------------------------------------------------------------- user administration


def list_users(session: Session, *, q: str | None, limit: int, offset: int) -> UserPage:
    query = select(User)
    if q and q.strip():
        pattern = f"%{q.strip().lower()}%"
        query = query.where(
            or_(func.lower(User.email).like(pattern), func.lower(User.display_name).like(pattern))
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    users = session.scalars(query.order_by(User.created_at, User.id).limit(limit).offset(offset)).all()
    return UserPage(items=_summaries(session, users), total=total)


def user_summary(session: Session, user_id: uuid.UUID) -> UserSummary:
    return _summaries(session, [_user(session, user_id)])[0]


def update_user(session: Session, actor: UserOut, user_id: uuid.UUID, data: UserUpdate) -> UserSummary:
    user = _user(session, user_id)
    if user.id == actor.id and (data.is_active is False or data.is_superadmin is False):
        raise Forbidden("不能停用自己，也不能取消自己的超级管理员", code="cannot_change_self")
    if data.display_name is not None:
        user.display_name = data.display_name.strip()
    if data.is_superadmin is not None:
        user.is_superadmin = data.is_superadmin
    if data.is_active is not None:
        user.is_active = data.is_active
        if not data.is_active:
            session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    session.flush()
    return user_summary(session, user.id)


def set_password(session: Session, actor: UserOut, user_id: uuid.UUID, password: str) -> None:
    """Set another user's password and sign them out everywhere."""
    user = _user(session, user_id)
    if user.id == actor.id:
        raise Forbidden("不能在这里重置自己的密码", code="cannot_change_self")
    user.password_hash = hash_password(password)
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    session.flush()


def _user(session: Session, user_id: uuid.UUID) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise NotFound("用户不存在", code="user_not_found")
    return user


def _summaries(session: Session, users: Collection[User]) -> list[UserSummary]:
    linked: dict[uuid.UUID, list[OAuthProvider]] = {}
    if users:
        rows = session.execute(
            select(UserIdentity.user_id, UserIdentity.provider)
            .where(UserIdentity.user_id.in_([u.id for u in users]))
            .order_by(UserIdentity.provider)
        )
        for user_id, provider in rows:
            linked.setdefault(user_id, []).append(OAuthProvider(provider))
    return [
        UserSummary(
            id=u.id,
            email=u.email,
            display_name=u.display_name,
            is_active=u.is_active,
            is_superadmin=u.is_superadmin,
            created_at=u.created_at,
            last_login_at=u.last_login_at,
            providers=linked.get(u.id, []),
        )
        for u in users
    ]
