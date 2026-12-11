"""Users and login sessions. Other modules use ``current_user`` and the functions here, never the models."""

import math
import secrets
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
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

from .models import AuthSession, EmailCode, SignupLink, SystemSettings, User, UserIdentity
from .schemas import (
    PLATFORM_ROLE_LABELS,
    PLATFORM_ROLE_RANK,
    IdentityOut,
    NewUser,
    PasswordChange,
    PlatformRole,
    ProfileUpdate,
    RegisterIn,
    RegistrationMode,
    RegistrationSettings,
    RegistrationStatus,
    SignupLinkIn,
    SignupLinkOut,
    SignupLinkStatus,
    UserOut,
    UserPage,
    UserStatus,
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


def create_user(
    session: Session,
    data: NewUser,
    *,
    platform_role: PlatformRole = PlatformRole.USER,
    status: UserStatus = UserStatus.ACTIVE,
    signup_link_id: uuid.UUID | None = None,
) -> UserOut:
    email = normalize_email(data.email)
    if session.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise Conflict("该邮箱已被使用", code="email_taken")
    user = User(
        email=email,
        display_name=data.display_name.strip(),
        password_hash=hash_password(data.password),
        platform_role=platform_role,
        status=status,
        signup_link_id=signup_link_id,
    )
    session.add(user)
    session.flush()
    return UserOut.model_validate(user)


class AccountUnavailable(Forbidden):
    """The password is right but the account cannot sign in (yet)."""


def authenticate(session: Session, email: str, password: str) -> UserOut | None:
    """The user, or None when the address or password is wrong. A right password for an account
    that waits for approval or is disabled raises ``AccountUnavailable`` saying so."""
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        verify_password(_DUMMY_HASH, password)
        return None
    if not verify_password(user.password_hash, password):
        return None
    if user.status == UserStatus.PENDING:
        raise AccountUnavailable("账号正在等待管理员审核，通过后就可以登录", code="account_pending")
    if user.status != UserStatus.ACTIVE:
        raise AccountUnavailable("账号已停用，请联系管理员", code="account_disabled")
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
    if auth.expires_at <= utcnow() or user.status != UserStatus.ACTIVE:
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


def at_least(user: UserOut, minimum: PlatformRole) -> bool:
    return PLATFORM_ROLE_RANK[user.platform_role] >= PLATFORM_ROLE_RANK[minimum]


def require_platform_admin(user: CurrentUser) -> UserOut:
    """FastAPI dependency: the logged-in user if they are a platform admin or super admin, else 403."""
    if not at_least(user, PlatformRole.ADMIN):
        raise Forbidden("需要平台管理员权限", code="platform_admin_required")
    return user


def require_superadmin(user: CurrentUser) -> UserOut:
    """FastAPI dependency: the logged-in user if they are a super admin, else 403."""
    if not at_least(user, PlatformRole.SUPERADMIN):
        raise Forbidden("需要超级管理员权限", code="superadmin_required")
    return user


PlatformAdmin = Annotated[UserOut, Depends(require_platform_admin)]
SuperAdmin = Annotated[UserOut, Depends(require_superadmin)]


# ---------------------------------------------------------------- Google and GitHub accounts


class OAuthRefused(Exception):
    """Why an external account cannot sign in or be linked. The web app shows a message per code:

    ``no_account``: no user has one of the account's verified addresses, and it is not linked.
    ``no_verified_email``: the account has no verified address to match and is not linked.
    ``account_disabled``: the matching user is deactivated.
    ``account_pending``: the matching user signed up and waits for approval.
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
    people sign up, are created by a platform admin, or accept an invitation.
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
    if user is not None and user.status == UserStatus.PENDING:
        raise OAuthRefused("account_pending")
    if user is None or user.status != UserStatus.ACTIVE:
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
        return RegistrationSettings(
            mode=RegistrationMode.CLOSED, email_verification=True, approval_required=False, domains=[]
        )
    return RegistrationSettings(
        mode=row.registration_mode,
        email_verification=row.email_verification,
        approval_required=row.approval_required,
        domains=list(row.registration_domains),
    )


def save_registration_settings(session: Session, actor: UserOut, data: RegistrationSettings) -> None:
    row = session.get(SystemSettings, 1)
    if row is None:
        row = SystemSettings(id=1, updated_at=utcnow())
        session.add(row)
    row.registration_mode = data.mode
    row.email_verification = data.email_verification
    row.approval_required = data.approval_required
    row.registration_domains = list(data.domains)
    row.updated_at = utcnow()
    row.updated_by = actor.id
    session.flush()


def registration_status(session: Session, invite: str | None) -> RegistrationStatus:
    """What a visitor may do on the sign-up page, with the link code they came with, if any."""
    settings = registration_settings(session)
    link = _usable_link(session, invite) if invite and settings.mode != RegistrationMode.CLOSED else None
    available = settings.mode == RegistrationMode.OPEN or link is not None
    return RegistrationStatus(
        mode=settings.mode,
        available=available,
        invite=(link is not None) if invite else None,
        email_verification=settings.email_verification,
        approval=available and link is None and settings.approval_required,
        domains=settings.domains,
    )


@dataclass(frozen=True, slots=True)
class SignUp:
    """Who may register now, and how: the address, the link they used, whether they wait."""

    email: str
    link_id: uuid.UUID | None
    pending: bool
    email_verification: bool


def registration_check(session: Session, email: str, invite: str | None) -> SignUp:
    """Whether a new user may register with ``email`` (and link code ``invite``) now."""
    settings = registration_settings(session)
    if settings.mode == RegistrationMode.CLOSED:
        raise Forbidden("暂未开放注册，请联系管理员", code="registration_closed")
    link = _usable_link(session, invite) if invite else None
    if invite and link is None:
        raise Forbidden("注册链接无效、已过期或已用完，请向管理员要一个新的", code="invite_invalid")
    if settings.mode == RegistrationMode.INVITE and link is None:
        raise Forbidden("需要注册链接或注册码才能注册，请向管理员索取", code="invite_required")
    email = normalize_email(email)
    if settings.domains and email.rpartition("@")[2] not in settings.domains:
        allowed = "、".join(f"@{d}" for d in settings.domains)
        raise Forbidden(
            f"只能使用 {allowed} 邮箱注册", code="domain_not_allowed", details={"domains": settings.domains}
        )
    if session.scalar(select(User.id).where(User.email == email)) is not None:
        raise Conflict("该邮箱已注册，请直接登录", code="email_taken")
    return SignUp(
        email=email,
        link_id=link.id if link else None,
        pending=link is None and settings.approval_required,
        email_verification=settings.email_verification,
    )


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


def register(session: Session, data: RegisterIn) -> tuple[UserOut, bool]:
    """Create a user from a sign-up form that the current settings allow (and whose email code
    checks out, when one is required). Returns the user and whether they wait for approval."""
    signup = registration_check(session, data.email, data.invite)
    if signup.email_verification:
        if not data.code:
            raise AppError("请填写邮箱验证码", code="code_required")
        _use_code(session, signup.email, data.code)
    if signup.link_id is not None:
        _use_link(session, signup.link_id)
    user = create_user(
        session,
        NewUser.model_validate(data.model_dump(include=set(NewUser.model_fields))),
        status=UserStatus.PENDING if signup.pending else UserStatus.ACTIVE,
        signup_link_id=signup.link_id,
    )
    return user, signup.pending


# ---------------------------------------------------------------- sign-up links

# No 0/O, 1/I/L: people read these aloud and type them into an app.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 10


def _normalize_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isascii() and ch.isalnum())


def _link_digest(code: str) -> str:
    return token_digest(f"signup-link:{_normalize_code(code)}")


def _link_status(link: SignupLink) -> SignupLinkStatus:
    if link.revoked_at:
        return "revoked"
    if link.expires_at is not None and link.expires_at <= utcnow():
        return "expired"
    if link.max_uses is not None and link.used_count >= link.max_uses:
        return "used_up"
    return "active"


def _usable_link(session: Session, code: str) -> SignupLink | None:
    if not _normalize_code(code):
        return None
    link = session.scalar(select(SignupLink).where(SignupLink.code_digest == _link_digest(code)))
    return link if link is not None and _link_status(link) == "active" else None


def _use_link(session: Session, link_id: uuid.UUID) -> None:
    """Count one sign-up. The guard in the update keeps two sign-ups from both taking the last use."""
    now = utcnow()
    used = session.execute(
        update(SignupLink)
        .where(
            SignupLink.id == link_id,
            SignupLink.revoked_at.is_(None),
            or_(SignupLink.max_uses.is_(None), SignupLink.used_count < SignupLink.max_uses),
            or_(SignupLink.expires_at.is_(None), SignupLink.expires_at > now),
        )
        .values(used_count=SignupLink.used_count + 1)
        .execution_options(synchronize_session=False)
    )
    if used.rowcount != 1:  # type: ignore[attr-defined]
        raise Forbidden("注册链接无效、已过期或已用完，请向管理员要一个新的", code="invite_invalid")


def _link_context(link_id: uuid.UUID) -> str:
    return f"signup-link:{link_id}"


def _link_out(link: SignupLink, box: SecretBox, names: dict[uuid.UUID, str]) -> SignupLinkOut:
    try:
        code: str | None = box.open(link.code_sealed, context=_link_context(link.id))
    except SecretUnreadable:
        code = None
    return SignupLinkOut(
        id=link.id,
        code=code,
        note=link.note,
        max_uses=link.max_uses,
        used_count=link.used_count,
        expires_at=link.expires_at,
        created_at=link.created_at,
        created_by_name=names.get(link.created_by) if link.created_by else None,
        status=_link_status(link),
    )


def create_signup_link(session: Session, box: SecretBox, actor: UserOut, data: SignupLinkIn) -> SignupLinkOut:
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
    code = f"{raw[:5]}-{raw[5:]}"
    link = SignupLink(
        code_digest=_link_digest(code),
        code_sealed="",
        note=data.note.strip(),
        max_uses=data.max_uses,
        expires_at=utcnow() + timedelta(days=data.days) if data.days else None,
        created_by=actor.id,
    )
    session.add(link)
    session.flush()
    link.code_sealed = box.seal(code, context=_link_context(link.id))
    session.flush()
    return _link_out(link, box, {actor.id: actor.display_name})


def list_signup_links(session: Session, box: SecretBox) -> list[SignupLinkOut]:
    links = session.scalars(select(SignupLink).order_by(SignupLink.created_at.desc()).limit(200)).all()
    names = display_names(session, [link.created_by for link in links])
    return [_link_out(link, box, names) for link in links]


def revoke_signup_link(session: Session, box: SecretBox, link_id: uuid.UUID) -> SignupLinkOut:
    link = session.get(SignupLink, link_id)
    if link is None:
        raise NotFound("注册链接不存在", code="signup_link_not_found")
    if link.revoked_at is None:
        link.revoked_at = utcnow()
        session.flush()
    return _link_out(link, box, display_names(session, [link.created_by]))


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
# Super admins manage everyone. Platform admins manage users with the ``user`` role only and never
# change platform roles. Nobody disables, demotes or resets themselves here.


def list_users(
    session: Session,
    *,
    q: str | None,
    status: UserStatus | None = None,
    role: PlatformRole | None = None,
    link_id: uuid.UUID | None = None,
    limit: int,
    offset: int,
) -> UserPage:
    query = select(User)
    if q and q.strip():
        query = query.where(User.id.in_(user_ids_matching(session, q)))
    if status is not None:
        query = query.where(User.status == status)
    if role is not None:
        query = query.where(User.platform_role == role)
    if link_id is not None:
        query = query.where(User.signup_link_id == link_id)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    # Sign-ups waiting for approval first, then the newest.
    pending_first = case((User.status == UserStatus.PENDING, 0), else_=1)
    users = session.scalars(
        query.order_by(pending_first, User.created_at.desc(), User.id).limit(limit).offset(offset)
    ).all()
    pending = session.scalar(select(func.count()).select_from(User).where(User.status == UserStatus.PENDING))
    return UserPage(items=_summaries(session, users), total=total, pending=pending or 0)


def user_ids_matching(session: Session, q: str) -> list[uuid.UUID]:
    """Users whose name or address contains ``q``."""
    pattern = f"%{q.strip().lower()}%"
    return list(
        session.scalars(
            select(User.id).where(
                or_(func.lower(User.email).like(pattern), func.lower(User.display_name).like(pattern))
            )
        )
    )


def user_summary(session: Session, user_id: uuid.UUID) -> UserSummary:
    return _summaries(session, [_user(session, user_id)])[0]


def _check_manage(actor: UserOut, user: User) -> None:
    if user.id == actor.id:
        raise Forbidden("不能在这里修改自己的状态、角色或密码", code="cannot_change_self")
    if not at_least(actor, PlatformRole.SUPERADMIN) and user.platform_role != PlatformRole.USER:
        label = PLATFORM_ROLE_LABELS[user.platform_role]
        raise Forbidden(f"只有超级管理员可以管理{label}", code="superadmin_required")


def check_new_user_role(actor: UserOut, role: PlatformRole) -> None:
    if role != PlatformRole.USER and not at_least(actor, PlatformRole.SUPERADMIN):
        raise Forbidden("只有超级管理员可以设置平台角色", code="superadmin_required")


def update_user(session: Session, actor: UserOut, user_id: uuid.UUID, data: UserUpdate) -> UserSummary:
    user = _user(session, user_id)
    if not (user.id == actor.id and data.status is None and data.platform_role is None):
        _check_manage(actor, user)  # renaming oneself is fine
    if data.platform_role is not None and data.platform_role != user.platform_role:
        check_new_user_role(actor, data.platform_role)
        user.platform_role = data.platform_role
    if data.status is not None and data.status != user.status:
        if UserStatus.PENDING in (user.status, data.status):
            raise AppError("待审核的用户请用「通过」或「拒绝」处理", code="user_pending")
        user.status = data.status
        if data.status == UserStatus.DISABLED:
            session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    if data.display_name is not None:
        user.display_name = data.display_name.strip()
    session.flush()
    return user_summary(session, user.id)


def approve_user(session: Session, actor: UserOut, user_id: uuid.UUID) -> UserOut:
    """Let a pending sign-up in. The caller gives them their own workspace."""
    user = _pending(session, actor, user_id)
    user.status = UserStatus.ACTIVE
    session.flush()
    return UserOut.model_validate(user)


def reject_user(session: Session, actor: UserOut, user_id: uuid.UUID) -> None:
    """Delete a pending sign-up. Nothing else exists for them yet; the address may sign up again."""
    session.delete(_pending(session, actor, user_id))
    session.flush()


def _pending(session: Session, actor: UserOut, user_id: uuid.UUID) -> User:
    user = _user(session, user_id)
    _check_manage(actor, user)
    if user.status != UserStatus.PENDING:
        raise Conflict("这个用户不在待审核状态", code="user_not_pending")
    return user


def approval_message(user: UserOut, login_url: str | None) -> Mail:
    where = f"\n\n登录地址：{login_url}" if login_url else ""
    return Mail(
        to=user.email,
        subject="ThingPrism 账号已通过审核",
        text=f"{user.display_name}，你好：\n\n你的 ThingPrism 账号已通过审核，现在可以登录了。{where}\n",
    )


def set_password(session: Session, actor: UserOut, user_id: uuid.UUID, password: str) -> None:
    """Set another user's password and sign them out everywhere."""
    user = _user(session, user_id)
    _check_manage(actor, user)
    user.password_hash = hash_password(password)
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    session.flush()


# ---------------------------------------------------------------- command line (recovery)


def reset_password(session: Session, email: str, password: str) -> UserOut:
    """Set a password and sign the user out everywhere. A disabled or pending account is activated,
    so whoever runs this on the server can always get back in."""
    user = _by_email(session, email)
    user.password_hash = hash_password(password)
    user.status = UserStatus.ACTIVE
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    session.flush()
    return UserOut.model_validate(user)


def set_platform_role(session: Session, email: str, role: PlatformRole) -> UserOut:
    user = _by_email(session, email)
    user.platform_role = role
    session.flush()
    return UserOut.model_validate(user)


def all_users(session: Session) -> list[UserSummary]:
    return _summaries(session, session.scalars(select(User).order_by(User.created_at, User.id)).all())


def _by_email(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise NotFound(f"没有这个用户：{email}", code="user_not_found")
    return user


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
            platform_role=u.platform_role,
            status=u.status,
            created_at=u.created_at,
            last_login_at=u.last_login_at,
            providers=linked.get(u.id, []),
            signup_link_id=u.signup_link_id,
        )
        for u in users
    ]
