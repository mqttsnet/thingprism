"""Users and login sessions. Other modules use ``current_user`` and the functions here, never the models."""

import math
import secrets
import uuid
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Annotated, NoReturn

from fastapi import Depends, Request, Response
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core import totp
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import DB, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound, TooManyRequests, Unauthorized
from thingprism.core.security import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    current_client,
    hash_password,
    new_token,
    token_digest,
    tokens_match,
    verify_password,
)
from thingprism.integrations.mail import Mail
from thingprism.integrations.oauth import OAuthProvider, Profile
from thingprism.modules.audit import service as audit

from .models import AuthSession, EmailCode, RecoveryCode, SystemSettings, User, UserIdentity, UserTotp
from .schemas import (
    IdentityOut,
    MfaStatus,
    NewUser,
    PasswordChange,
    ProfileUpdate,
    RecoveryCodesOut,
    RegisterIn,
    RegistrationSettings,
    SessionOut,
    TotpSetupOut,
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
    record = _confirm_password(session, user.id, data.current_password)
    record.password_hash = hash_password(data.new_password)
    signed_out = _end_sessions(session, user.id, keep_token=keep_token)
    _own_event(session, "auth.password_changed", record, details={"signed_out": signed_out})
    session.flush()


def create_user(
    session: Session, data: NewUser, *, is_superadmin: bool = False, actor: UserOut | None = None
) -> UserOut:
    """Create a user. ``actor`` is the super admin creating it, recorded in the security log."""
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
    if actor is not None:
        _admin_event(session, "admin.user_created", actor, user, details={"is_superadmin": is_superadmin})
    return UserOut.model_validate(user)


def record_signup(session: Session, user: UserOut, method: str, **details: object) -> None:
    """Note in the security log how a user came to exist: ``setup`` (the first admin, recorded as
    ``system.setup``), ``email_code`` or ``invitation``."""
    action = "system.setup" if method == "setup" else "auth.registered"
    audit.record_security(
        session,
        action,
        user_id=user.id,
        email=user.email,
        actor_id=user.id,
        actor_name=user.display_name,
        details={"method": method, **details},
    )


# ---------------------------------------------------------------- signing in

LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_FAILURES_PER_EMAIL = 10
LOGIN_FAILURES_PER_IP = 50
MFA_FAILURES = 5
SEEN_EVERY = timedelta(minutes=5)


def password_login(session: Session, email: str, password: str) -> UserOut:
    """The user with this address and password.

    Raises 401 for a wrong address or password, and 429 once an address or an IP address has
    failed too often in the last 15 minutes. Unknown addresses fail and count the same way, so
    the answers do not tell which addresses have accounts. Failures are recorded in the security
    log, which is also what the limits count.
    """
    email = normalize_email(email)[:254]
    _check_login_limits(session, email)
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        verify_password(_DUMMY_HASH, password)
        reason = "unknown_email"
    elif not verify_password(user.password_hash, password):
        reason = "wrong_password"
    elif not user.is_active:
        reason = "disabled"
    else:
        return UserOut.model_validate(user)
    audit.record_security(
        session,
        "auth.login_failed",
        user_id=user.id if user else None,
        email=email,
        details={"method": "password", "reason": reason},
    )
    # The request fails, which rolls the session back: commit first so the failure counts.
    session.commit()
    raise Unauthorized("邮箱或密码不正确", code="invalid_credentials")


def _check_login_limits(session: Session, email: str) -> None:
    since = utcnow() - LOGIN_WINDOW
    by_email = audit.failure_times(
        session, "auth.login_failed", since=since, email=email, limit=LOGIN_FAILURES_PER_EMAIL
    )
    if len(by_email) >= LOGIN_FAILURES_PER_EMAIL:
        _too_many(by_email[-1], "登录失败次数太多", code="login_locked")
    ip = current_client().ip
    if ip:
        by_ip = audit.failure_times(
            session, "auth.login_failed", since=since, ip=ip, limit=LOGIN_FAILURES_PER_IP
        )
        if len(by_ip) >= LOGIN_FAILURES_PER_IP:
            _too_many(by_ip[-1], "这个网络的登录失败次数太多", code="login_locked")


def _too_many(oldest_counted: datetime, what: str, *, code: str) -> NoReturn:
    wait = max(1, math.ceil((oldest_counted + LOGIN_WINDOW - utcnow()).total_seconds()))
    minutes = math.ceil(wait / 60)
    raise TooManyRequests(f"{what}，请 {minutes} 分钟后再试", code=code, details={"retry_after": wait})


def start_session(
    session: Session, user: UserOut, days: int, *, method: str = "password", factor: str | None = None
) -> str:
    """Sign ``user`` in: a new session, recorded with where it came from.

    ``method`` is how the user proved who they are (``password``, ``google``, ``github``,
    ``setup``, ``register``, ``invitation``); ``factor`` the second factor, if one was checked
    (``totp`` or ``recovery``).
    """
    token = new_token()
    now = utcnow()
    client = current_client()
    session.add(
        AuthSession(
            user_id=user.id,
            token_digest=token_digest(token),
            expires_at=now + timedelta(days=days),
            ip=client.ip,
            user_agent=client.user_agent,
            method=method,
            mfa=factor is not None,
            last_seen_at=now,
        )
    )
    session.execute(update(User).where(User.id == user.id).values(last_login_at=now))
    audit.record_security(
        session,
        "auth.login",
        user_id=user.id,
        email=user.email,
        actor_id=user.id,
        actor_name=user.display_name,
        details={"method": method, "mfa": factor or "none"},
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
    now = utcnow()
    if auth.expires_at <= now or not user.is_active:
        return None
    if auth.last_seen_at is None or auth.last_seen_at < now - SEEN_EVERY:
        auth.last_seen_at = now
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
        _own_event(
            session,
            "auth.identity_linked",
            user,
            details={"provider": provider.value, "label": profile.label, "matched_email": True},
        )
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
        _own_event(
            session,
            "auth.identity_linked",
            user,
            details={"provider": provider.value, "label": profile.label},
        )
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
    _own_event(
        session, "auth.identity_unlinked", user, details={"provider": provider.value, "label": identity.label}
    )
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
    audit.record_security(
        session,
        "admin.registration_changed",
        actor_id=actor.id,
        actor_name=actor.display_name,
        details={"open": data.open, "domains": list(data.domains)},
    )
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
    user = create_user(session, NewUser.model_validate(data.model_dump(include=set(NewUser.model_fields))))
    record_signup(session, user, "email_code")
    return user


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
    changes: dict[str, object] = {}
    if data.display_name is not None and data.display_name.strip() != user.display_name:
        changes["display_name"] = data.display_name.strip()
        user.display_name = data.display_name.strip()
    if data.is_superadmin is not None and data.is_superadmin != user.is_superadmin:
        changes["is_superadmin"] = data.is_superadmin
        user.is_superadmin = data.is_superadmin
    if data.is_active is not None and data.is_active != user.is_active:
        changes["is_active"] = data.is_active
        user.is_active = data.is_active
        if not data.is_active:
            session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    if changes:
        _admin_event(session, "admin.user_updated", actor, user, details=changes)
    session.flush()
    return user_summary(session, user.id)


def set_password(session: Session, actor: UserOut, user_id: uuid.UUID, password: str) -> None:
    """Set another user's password and sign them out everywhere."""
    user = _user(session, user_id)
    if user.id == actor.id:
        raise Forbidden("不能在这里重置自己的密码", code="cannot_change_self")
    user.password_hash = hash_password(password)
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    _admin_event(session, "admin.password_reset", actor, user)
    session.flush()


def reset_mfa(session: Session, actor: UserOut, user_id: uuid.UUID) -> None:
    """Turn off someone's two-step sign-in (they lost their phone and recovery codes) and sign
    them out everywhere. They can sign in with their password and turn it on again."""
    user = _user(session, user_id)
    if user.id == actor.id:
        raise Forbidden("不能在这里重置自己的两步验证，请到「账号安全」页操作", code="cannot_change_self")
    _remove_mfa(session, user)
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    _admin_event(session, "admin.mfa_reset", actor, user)
    session.flush()


def reset_mfa_by_email(session: Session, email: str) -> bool:
    """For ``thingprism users reset-mfa``: someone with access to the server unlocks an account.
    Returns whether the user exists."""
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        return False
    _remove_mfa(session, user)
    session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    audit.record_security(
        session,
        "admin.mfa_reset",
        user_id=user.id,
        email=user.email,
        actor_name="命令行",
        details={"cli": True},
    )
    session.flush()
    return True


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
            mfa_enabled=u.mfa_enabled,
        )
        for u in users
    ]


# ---------------------------------------------------------------- two-step sign-in


def mfa_status(session: Session, user: UserOut) -> MfaStatus:
    record = _user(session, user.id)
    return MfaStatus(
        enabled=record.mfa_enabled,
        enabled_at=record.mfa_enabled_at,
        recovery_codes_left=_recovery_left(session, user.id) if record.mfa_enabled else 0,
    )


def start_totp(session: Session, box: SecretBox, user: UserOut, password: str) -> TotpSetupOut:
    """A new authenticator secret, waiting for a code to confirm it. Replaces an unconfirmed one."""
    record = _confirm_password(session, user.id, password)
    if record.mfa_enabled:
        raise Conflict("两步验证已经开启，如需更换验证器请先关闭", code="mfa_already_enabled")
    secret = totp.new_secret()
    row = session.get(UserTotp, user.id)
    if row is None:
        row = UserTotp(user_id=user.id, secret_sealed="")
        session.add(row)
    row.secret_sealed = box.seal(secret, context=_totp_context(user.id))
    row.confirmed_at = None
    row.last_step = 0
    session.flush()
    return TotpSetupOut(secret=secret, uri=totp.provisioning_uri(secret, account=record.email))


def confirm_totp(
    session: Session, box: SecretBox, user: UserOut, code: str, keep_token: str | None
) -> RecoveryCodesOut:
    """Turn on two-step sign-in with the authenticator just set up; other devices are signed out."""
    record = _user(session, user.id)
    row = session.get(UserTotp, user.id)
    if record.mfa_enabled:
        raise Conflict("两步验证已经开启", code="mfa_already_enabled")
    if row is None:
        raise Conflict("请先扫码添加验证器", code="totp_not_started")
    try:
        secret = box.open(row.secret_sealed, context=_totp_context(user.id))
    except SecretUnreadable:
        raise Conflict("验证器设置已失效，请重新扫码", code="totp_not_started") from None
    step = totp.match(secret, code, after_step=0)
    if step is None:
        raise AppError("验证码不正确，请确认手机时间准确后再试", code="mfa_invalid")
    now = utcnow()
    row.confirmed_at = now
    row.last_step = step
    record.mfa_enabled_at = now
    codes = _new_recovery_codes(session, user.id)
    signed_out = _end_sessions(session, user.id, keep_token=keep_token)
    _mark_current_session(session, keep_token)
    _own_event(session, "auth.mfa_enabled", record, details={"method": "totp", "signed_out": signed_out})
    session.flush()
    return RecoveryCodesOut(codes=codes)


def disable_mfa(session: Session, box: SecretBox, user: UserOut, password: str, code: str) -> None:
    record = _confirm_password(session, user.id, password)
    if not record.mfa_enabled:
        raise Conflict("两步验证没有开启", code="mfa_not_enabled")
    if _second_factor(session, box, record, code) is None:
        raise Forbidden("验证码不正确", code="mfa_invalid")
    _remove_mfa(session, record)
    _own_event(session, "auth.mfa_disabled", record)
    session.flush()


def reset_recovery_codes(session: Session, user: UserOut, password: str) -> RecoveryCodesOut:
    """Ten new recovery codes; the old ones stop working."""
    record = _confirm_password(session, user.id, password)
    if not record.mfa_enabled:
        raise Conflict("两步验证没有开启", code="mfa_not_enabled")
    codes = _new_recovery_codes(session, user.id)
    _own_event(session, "auth.recovery_codes_reset", record)
    session.flush()
    return RecoveryCodesOut(codes=codes)


def finish_mfa_login(session: Session, box: SecretBox, user_id: uuid.UUID, code: str) -> tuple[UserOut, str]:
    """Check the second step of a sign-in. Returns the user and the factor used (``totp`` or
    ``recovery``). Five wrong codes in 15 minutes lock the second step for this user."""
    failures = audit.failure_times(
        session, "auth.mfa_failed", since=utcnow() - LOGIN_WINDOW, user_id=user_id, limit=MFA_FAILURES
    )
    if len(failures) >= MFA_FAILURES:
        _too_many(failures[-1], "验证码错误次数太多", code="mfa_locked")
    record = session.get(User, user_id)
    if record is None or not record.is_active or not record.mfa_enabled:
        raise Unauthorized("登录已过期，请重新登录", code="mfa_expired")
    factor = _second_factor(session, box, record, code)
    if factor is None:
        _own_event(session, "auth.mfa_failed", record)
        session.commit()  # the request fails and rolls back: keep the failure, it counts
        left = MFA_FAILURES - len(failures) - 1
        hint = f"，还可以再试 {left} 次" if left else "，请稍后重新登录"
        raise Unauthorized(f"验证码不正确{hint}", code="mfa_invalid", details={"attempts_left": left})
    if factor == "recovery":
        _own_event(
            session, "auth.recovery_code_used", record, details={"left": _recovery_left(session, record.id)}
        )
    return UserOut.model_validate(record), factor


def _second_factor(session: Session, box: SecretBox, user: User, code: str) -> str | None:
    """``totp`` or ``recovery`` if ``code`` is a valid, unused second factor for ``user`` (and
    uses it up), else None. A code is used at most once, even by two requests at the same time."""
    if totp.is_totp_code(code):
        row = session.get(UserTotp, user.id)
        if row is None or row.confirmed_at is None:
            return None
        try:
            secret = box.open(row.secret_sealed, context=_totp_context(user.id))
        except SecretUnreadable:
            raise Conflict(
                "验证器暂时无法使用（服务密钥已更换），请用恢复码登录后重新绑定", code="totp_unreadable"
            ) from None
        step = totp.match(secret, code, after_step=row.last_step)
        if step is None:
            return None
        used = session.execute(
            update(UserTotp)
            .where(UserTotp.user_id == user.id, UserTotp.last_step < step)
            .values(last_step=step)
        )
        return "totp" if used.rowcount == 1 else None  # type: ignore[attr-defined]
    normalized = totp.normalize_recovery_code(code)
    if normalized is None:
        return None
    used = session.execute(
        update(RecoveryCode)
        .where(
            RecoveryCode.user_id == user.id,
            RecoveryCode.code_digest == totp.recovery_digest(user.id, normalized),
            RecoveryCode.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )
    return "recovery" if used.rowcount == 1 else None  # type: ignore[attr-defined]


def _new_recovery_codes(session: Session, user_id: uuid.UUID) -> list[str]:
    session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
    codes = [totp.new_recovery_code() for _ in range(totp.RECOVERY_CODES)]
    for code in codes:
        digest = totp.recovery_digest(user_id, code.replace("-", ""))
        session.add(RecoveryCode(user_id=user_id, code_digest=digest))
    return codes


def _recovery_left(session: Session, user_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(RecoveryCode)
            .where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None))
        )
        or 0
    )


def _remove_mfa(session: Session, user: User) -> None:
    session.execute(delete(UserTotp).where(UserTotp.user_id == user.id))
    session.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    user.mfa_enabled_at = None


def _totp_context(user_id: uuid.UUID) -> str:
    return f"totp:{user_id}"


# ---------------------------------------------------------------- devices (login sessions)


def list_sessions(session: Session, user: UserOut, current_token: str | None) -> list[SessionOut]:
    current = token_digest(current_token) if current_token else ""
    rows = session.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.expires_at > utcnow())
        .order_by(AuthSession.created_at.desc())
    )
    items = [
        SessionOut(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            ip=row.ip,
            user_agent=row.user_agent,
            method=row.method,
            mfa=row.mfa,
            current=row.token_digest == current,
        )
        for row in rows
    ]
    return sorted(items, key=lambda s: not s.current)


def revoke_session(session: Session, user: UserOut, session_id: uuid.UUID) -> None:
    """Sign one of the user's devices out."""
    row = session.get(AuthSession, session_id)
    if row is None or row.user_id != user.id:
        raise NotFound("这台设备已经退出登录", code="session_not_found")
    details = {"session": str(row.id), "user_agent": row.user_agent, "ip": row.ip}
    session.delete(row)
    _own_event(session, "auth.session_revoked", user, details=details)
    session.flush()


def sign_out_others(session: Session, user: UserOut, current_token: str | None) -> int:
    """Sign out every device but this one. Returns how many were signed out."""
    count = _end_sessions(session, user.id, keep_token=current_token)
    if count:
        _own_event(session, "auth.session_revoked", user, details={"others": True, "count": count})
    session.flush()
    return count


def _end_sessions(session: Session, user_id: uuid.UUID, *, keep_token: str | None) -> int:
    query = delete(AuthSession).where(AuthSession.user_id == user_id)
    if keep_token:
        query = query.where(AuthSession.token_digest != token_digest(keep_token))
    return session.execute(query).rowcount  # type: ignore[attr-defined]


def _mark_current_session(session: Session, token: str | None) -> None:
    """The session that just set up the authenticator counts as having passed it."""
    if token:
        session.execute(
            update(AuthSession).where(AuthSession.token_digest == token_digest(token)).values(mfa=True)
        )


# ---------------------------------------------------------------- helpers


def _confirm_password(session: Session, user_id: uuid.UUID, password: str) -> User:
    record = session.get(User, user_id)
    if record is None or not verify_password(record.password_hash, password):
        raise Forbidden("当前密码不正确", code="wrong_password")
    return record


def _own_event(
    session: Session, action: str, user: User | UserOut, *, details: dict[str, object] | None = None
) -> None:
    """A security event the user caused on their own account."""
    audit.record_security(
        session,
        action,
        user_id=user.id,
        email=user.email,
        actor_id=user.id,
        actor_name=user.display_name,
        details=dict(details or {}),
    )


def _admin_event(
    session: Session, action: str, actor: UserOut, user: User, *, details: dict[str, object] | None = None
) -> None:
    """A security event a super admin caused on someone's account."""
    audit.record_security(
        session,
        action,
        user_id=user.id,
        email=user.email,
        actor_id=actor.id,
        actor_name=actor.display_name,
        details=dict(details or {}),
    )
