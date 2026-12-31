"""Users and login sessions. Other modules use ``current_user`` and the functions here, never the models."""

import hashlib
import math
import secrets
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, NoReturn

from fastapi import Depends, Request, Response
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core import signed_in, totp
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import DB, get_or_add, hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound, TooManyRequests, Unauthorized
from thingprism.core.reasons import reason, register_reasons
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

from . import oauth, password_links
from .models import (
    AuthSession,
    EmailCode,
    RecoveryCode,
    SignupLink,
    SystemSettings,
    User,
    UserIdentity,
    UserTotp,
)
from .schemas import (
    PLATFORM_ROLE_RANK,
    AppStart,
    IdentityOut,
    Language,
    MfaStatus,
    NewPerson,
    NewUser,
    PasswordChange,
    PasswordLinkOut,
    PlatformRole,
    ProfileUpdate,
    RecoveryCodesOut,
    RegisterIn,
    RegistrationMode,
    RegistrationSettings,
    RegistrationStatus,
    SessionOut,
    SignupLinkIn,
    SignupLinkOut,
    SignupLinkStatus,
    TotpSetupOut,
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


def first_come(session: Session) -> bool:
    """Whether there is no user yet, for whoever is about to make the first one. Of two at the same moment the
    second waits here, and then there is one."""
    get_or_add(session, SystemSettings, 1, updated_at=utcnow())
    hold_row(session, SystemSettings, 1)
    return not has_users(session)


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
        session.scalars(
            select(User.id).where(
                User.platform_role == PlatformRole.SUPERADMIN, User.status == UserStatus.ACTIVE
            )
        ).all()
    )


def runs_the_server(session: Session, user_id: uuid.UUID | None) -> bool:
    """Whether this person answers for the installation itself (superadmin), as the database says now.
    A workspace's owner need not: everybody who signs up may have a workspace of their own."""
    if user_id is None:
        return False
    found = select(User.id).where(
        User.id == user_id,
        User.platform_role == PlatformRole.SUPERADMIN,
        User.status == UserStatus.ACTIVE,
    )
    return session.scalar(found) is not None


def users_by_id(session: Session, user_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, UserOut]:
    wanted = set(user_ids)
    if not wanted:
        return {}
    return {u.id: UserOut.model_validate(u) for u in session.scalars(select(User).where(User.id.in_(wanted)))}


def hold_user(session: Session, user_id: uuid.UUID) -> bool:
    """Before what one person has is counted. ``False``: they are gone."""
    return hold_row(session, User, user_id) is not None


def is_active(session: Session, user_id: uuid.UUID) -> bool:
    """Whether this person may use the installation now."""
    found = select(User.id).where(User.id == user_id, User.status == UserStatus.ACTIVE)
    return session.scalar(found) is not None


def email_exists(session: Session, email: str) -> bool:
    return bool(
        session.scalar(select(func.count()).select_from(User).where(User.email == normalize_email(email)))
    )


def update_profile(session: Session, user: UserOut, data: ProfileUpdate) -> UserOut:
    record = session.get(User, user.id)
    if record is None:  # pragma: no cover - the session's user exists
        raise Unauthorized("请先登录")
    if data.display_name is not None:
        record.display_name = data.display_name.strip()
    if data.language is not None:
        record.language = data.language
    session.flush()
    return UserOut.model_validate(record)


def change_password(session: Session, user: UserOut, data: PasswordChange, keep_token: str | None) -> None:
    """Set a new password and end the user's other sessions. The first one, on a desktop installation, needs
    no old one but the app's own window: a session that somebody took would not do."""
    record = session.get(User, user.id)
    if record is not None and not record.has_password:
        if _method_of(session, keep_token) != DESKTOP:
            raise Forbidden("第一次设置密码，请在这台电脑的应用里做", code="first_password_in_app")
        if data.email is None:
            raise AppError("写一个邮箱，以后用它登录", code="email_needed")
        email = normalize_email(data.email)
        if not gets_mail(email):
            raise AppError("写一个邮箱，以后用它登录", code="email_needed")
        if email_exists(session, email) and email != record.email:
            raise Conflict("该邮箱已被使用", code="email_in_use")
        record.email, record.email_proven = email, False
        record.app_opens = True  # as it did before; the owner may change that
    else:
        record = _confirm_password(session, user.id, data.current_password or "")
    signed_out = _give_password(session, record, data.new_password, keep_token=keep_token)
    _own_event(session, "auth.password_changed", record, details={"signed_out": signed_out})
    session.flush()


def create_user(
    session: Session,
    data: NewPerson,
    *,
    platform_role: PlatformRole = PlatformRole.USER,
    status: UserStatus = UserStatus.ACTIVE,
    signup_link_id: uuid.UUID | None = None,
    email_proven: bool = False,
    actor: UserOut | None = None,
) -> UserOut:
    """Create a user. ``actor`` is the platform admin creating it, recorded in the security log.
    ``email_proven``: a code that was sent to the address came back. An invitation is no proof, since its
    link is shown to whoever makes it."""
    email = normalize_email(data.email)
    if session.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise Conflict("该邮箱已被使用", code="email_in_use")
    user = User(
        email=email,
        display_name=data.display_name.strip(),
        password_hash=hash_password(data.password) if isinstance(data, NewUser) else "",
        platform_role=platform_role,
        status=status,
        signup_link_id=signup_link_id,
        email_proven=email_proven,
    )
    session.add(user)
    session.flush()
    if actor is not None:
        _admin_event(
            session, "admin.user_created", actor, user, details={"platform_role": platform_role.value}
        )
    return UserOut.model_validate(user)


register_reasons(
    {
        "login_locked": (
            "登录失败次数太多，请 {minutes} 分钟后再试",
            "Too many failed sign-ins. Try again in {minutes} minutes",
        ),
        "login_locked_network": (
            "这个网络的登录失败次数太多，请 {minutes} 分钟后再试",
            "Too many failed sign-ins from this network. Try again in {minutes} minutes",
        ),
        "mfa_locked": (
            "验证码错误次数太多，请 {minutes} 分钟后再试",
            "Too many wrong codes. Try again in {minutes} minutes",
        ),
        "mfa_invalid_left": (
            "验证码不正确，还可以再试 {left} 次",
            "The code is not correct. You can try {left} more times",
        ),
        "mfa_invalid_last": (
            "验证码不正确，请稍后重新登录",
            "The code is not correct. Sign in again later",
        ),
    }
)


safe_path = oauth.safe_next
"""A path of this site, else ``/``: for addresses that lead on after signing in."""

DESKTOP = "desktop"
"""``auth_sessions.method`` of the desktop app's own window."""
NO_MAIL = ".invalid"
"""How an address ends that is none: nothing is ever sent there."""


def create_owner_without_password(session: Session, display_name: str, language: Language) -> UserOut:
    """The first and only user of a desktop installation. The app lets them in; they may choose an address and
    a password later."""
    user = User(
        email=f"owner@this-computer{NO_MAIL}",
        display_name=display_name.strip()[:80] or "ThingPrism",
        password_hash="",
        platform_role=PlatformRole.SUPERADMIN,
        status=UserStatus.ACTIVE,
        language=language,
    )
    session.add(user)
    session.flush()
    return UserOut.model_validate(user)


def let_in_by_the_app(session: Session) -> UserOut | None:
    """The one user of this installation, if there is only one and the app shall not ask them."""
    users = session.scalars(select(User).limit(2)).all()
    alone = len(users) == 1 and not users[0].app_asks and users[0].status == UserStatus.ACTIVE
    return UserOut.model_validate(users[0]) if alone else None


def ask_at_app_start(session: Session, user: UserOut, data: AppStart) -> UserOut:
    if not data.asks:
        confirm_password(session, user.id, data.my_password.get_secret_value() if data.my_password else "")
    record = session.get_one(User, user.id)
    if not record.has_password:
        raise Forbidden("先设置一个密码，才能做这件事", code="password_needed")
    if record.app_opens == data.asks:
        record.app_opens = not data.asks
        _own_event(session, "auth.app_start_asks" if data.asks else "auth.app_start_open", record)
        session.flush()
    return UserOut.model_validate(record)


def start_desktop_session(session: Session, user: UserOut, days: int) -> str:
    """The app's window gets in. Its session from the last start ends, so that the list of devices names this
    computer once."""
    earlier = list(
        session.scalars(
            select(AuthSession.id).where(AuthSession.user_id == user.id, AuthSession.method == DESKTOP)
        )
    )
    session.execute(delete(AuthSession).where(AuthSession.id.in_(earlier)))
    signed_in.ended(session, earlier)
    return start_session(session, user, days, method=DESKTOP)


def gets_mail(email: str) -> bool:
    return not email.endswith(NO_MAIL)


def _method_of(session: Session, token: str | None) -> str | None:
    if not token:
        return None
    return session.scalar(select(AuthSession.method).where(AuthSession.token_digest == token_digest(token)))


class AccountUnavailable(Forbidden):
    """The password is right but the account cannot sign in (yet)."""


def record_signup(session: Session, user: UserOut, method: str, **details: object) -> None:
    """Note in the security log how a user came to exist: ``setup`` (the first admin, recorded as
    ``system.setup``), ``email_code`` (signed up with a code from their mailbox), ``form`` (signed up
    without one) or ``invitation``."""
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
"""For one address from one network: whoever guesses there locks out themselves, not the person elsewhere."""
LOGIN_FAILURES_EVERYWHERE = 100
"""For one address from all networks together, against somebody who has many."""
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
    elif not verify_password(user.password_hash or _DUMMY_HASH, password) or not user.has_password:
        reason = "wrong_password"  # who has none yet is not told apart from the others, by the time neither
    elif user.status == UserStatus.PENDING:
        reason = "pending"
    elif user.status != UserStatus.ACTIVE:
        reason = "disabled"
    else:
        return UserOut.model_validate(user)
    _note_failure(session, email, user, method="password", reason=reason)
    # Only someone who knows the password learns that the account waits or is disabled.
    if reason == "pending":
        raise AccountUnavailable("账号正在等待管理员审核，通过后就可以登录", code="account_pending")
    if reason == "disabled":
        raise AccountUnavailable("账号已停用，请联系管理员", code="account_disabled")
    raise Unauthorized("邮箱或密码不正确", code="invalid_credentials")


def _note_failure(session: Session, email: str, user: User | None, *, method: str, reason: str) -> None:
    """In the security log, which is also what the limits count."""
    audit.record_security(
        session,
        "auth.login_failed",
        user_id=user.id if user else None,
        email=email,
        details={"method": method, "reason": reason},
    )
    # The request fails, which rolls the session back: commit first so the failure counts.
    session.commit()


def _check_login_limits(session: Session, email: str) -> None:
    since = utcnow() - LOGIN_WINDOW
    ip = current_client().ip
    for where, most in ((ip, LOGIN_FAILURES_PER_EMAIL), (None, LOGIN_FAILURES_EVERYWHERE)):
        by_email = audit.failure_times(
            session, "auth.login_failed", since=since, email=email, ip=where, limit=most
        )
        if len(by_email) >= most:
            _too_many(by_email[-1], "login_locked")
    if ip:
        by_ip = audit.failure_times(
            session, "auth.login_failed", since=since, ip=ip, limit=LOGIN_FAILURES_PER_IP
        )
        if len(by_ip) >= LOGIN_FAILURES_PER_IP:
            _too_many(by_ip[-1], "login_locked_network")


def _too_many(oldest_counted: datetime, code: str) -> NoReturn:
    wait = max(1, math.ceil((oldest_counted + LOGIN_WINDOW - utcnow()).total_seconds()))
    minutes = math.ceil(wait / 60)
    raise TooManyRequests.because(reason(code, minutes=minutes), details={"retry_after": wait})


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
        signed_in.ended(session, [record.id])


def user_for_token(session: Session, token: str) -> UserOut | None:
    found = sign_in_for_token(session, token)
    return found[0] if found is not None else None


def sign_in_for_token(session: Session, token: str) -> tuple[UserOut, uuid.UUID] | None:
    """Who is signed in with ``token``, and the ID of the session."""
    row = session.execute(
        select(User, AuthSession)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_digest == token_digest(token))
    ).first()
    if row is None:
        return None
    user, auth = row
    now = utcnow()
    if auth.expires_at <= now or user.status != UserStatus.ACTIVE:
        return None
    if auth.last_seen_at is None or auth.last_seen_at < now - SEEN_EVERY:
        auth.last_seen_at = now
    return UserOut.model_validate(user), auth.id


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
    checked = signed_in.now()
    token = request.cookies.get(SESSION_COOKIE)
    found = sign_in_for_token(session, token) if token else None
    if found is None:
        raise Unauthorized("请先登录")
    user, sign_in = found
    signed_in.remember(request, sign_in, checked)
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
    ``link_first``: a user has such an address, but it was never proven here that it is theirs.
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
    addresses (primary first) to an existing user and linked to it, if the user has proven the address as
    well: else somebody could register with another person's address and wait for them to walk in. Users are
    never created here: people sign up, are created by a platform admin, or accept an invitation.
    """
    # Every refusal comes before the first write: the callback commits even when it refuses.
    identity = _identity(session, provider, profile.subject)
    if identity is not None:
        user = session.get(User, identity.user_id)
    else:
        if not profile.emails:
            raise OAuthRefused("no_verified_email")
        found = {u.email: u for u in session.scalars(select(User).where(User.email.in_(profile.emails)))}
        if not found:
            raise OAuthRefused("no_account")
        user = next((found[e] for e in profile.emails if e in found and found[e].email_proven), None)
        if user is None:
            raise OAuthRefused("link_first")
    if user is not None and user.status == UserStatus.PENDING:
        raise OAuthRefused("account_pending")
    if user is None or user.status != UserStatus.ACTIVE:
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
    record = _user(session, user.id)
    # Only the address the vendor has verified, which need not be the one this user has here.
    record.email_proven = record.email_proven or record.email in profile.emails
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
    row = get_or_add(session, SystemSettings, 1, updated_at=utcnow())
    row.registration_mode = data.mode
    row.email_verification = data.email_verification
    row.approval_required = data.approval_required
    row.registration_domains = list(data.domains)
    row.updated_at = utcnow()
    row.updated_by = actor.id
    audit.record_security(
        session,
        "admin.registration_changed",
        actor_id=actor.id,
        actor_name=actor.display_name,
        details={
            "mode": data.mode.value,
            "email_verification": data.email_verification,
            "approval_required": data.approval_required,
            "domains": list(data.domains),
        },
    )
    session.flush()


def sync_allowed(session: Session) -> bool:
    row = session.get(SystemSettings, 1)
    return row is None or row.sync_allowed


def allow_sync(session: Session, actor: UserOut, allowed: bool) -> None:
    row = get_or_add(session, SystemSettings, 1, updated_at=utcnow())
    if row.sync_allowed == allowed:
        return
    row.sync_allowed, row.updated_at, row.updated_by = allowed, utcnow(), actor.id
    audit.record_security(
        session,
        "admin.sync_allowed" if allowed else "admin.sync_stopped",
        actor_id=actor.id,
        actor_name=actor.display_name,
    )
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
            f"只能使用 {allowed} 邮箱注册",
            code="domain_not_allowed",
            details={"domains": settings.domains},
            params={"allowed": allowed},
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
            f"请 {wait} 秒后再获取验证码",
            code="code_cooldown",
            details={"retry_after": wait},
            params={"seconds": wait},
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
        email_proven=signup.email_verification,
    )
    record_signup(
        session,
        user,
        "email_code" if signup.email_verification else "form",
        link_id=str(signup.link_id) if signup.link_id else None,
        pending=signup.pending,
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
    audit.record_security(
        session,
        "admin.signup_link_created",
        actor_id=actor.id,
        actor_name=actor.display_name,
        details={"link_id": str(link.id), "note": link.note, "max_uses": link.max_uses, "days": data.days},
    )
    session.flush()
    return _link_out(link, box, {actor.id: actor.display_name})


def list_signup_links(session: Session, box: SecretBox) -> list[SignupLinkOut]:
    links = session.scalars(select(SignupLink).order_by(SignupLink.created_at.desc()).limit(200)).all()
    names = display_names(session, [link.created_by for link in links])
    return [_link_out(link, box, names) for link in links]


def revoke_signup_link(session: Session, box: SecretBox, actor: UserOut, link_id: uuid.UUID) -> SignupLinkOut:
    link = session.get(SignupLink, link_id)
    if link is None:
        raise NotFound("注册链接不存在", code="signup_link_not_found")
    if link.revoked_at is None:
        link.revoked_at = utcnow()
        audit.record_security(
            session,
            "admin.signup_link_revoked",
            actor_id=actor.id,
            actor_name=actor.display_name,
            details={"link_id": str(link.id), "note": link.note, "used_count": link.used_count},
        )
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
    if row is not None:
        row = hold_row(session, EmailCode, row.id)  # guesses at the same moment count one by one
    if row is None or row.attempts >= CODE_ATTEMPTS:
        raise AppError("验证码已失效，请重新获取", code="code_expired")
    if not tokens_match(row.code_digest, _code_digest(email, code)):
        row.attempts += 1
        # The request fails, which rolls the session back: commit first so wrong guesses count.
        session.commit()
        left = CODE_ATTEMPTS - row.attempts
        if left:
            raise AppError(f"验证码不正确，还可以再试 {left} 次", code="code_invalid", params={"left": left})
        raise AppError("验证码不正确，请重新获取一个", code="code_used_up")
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
        raise Forbidden("需要超级管理员权限", code="superadmin_required")


def check_new_user_role(actor: UserOut, role: PlatformRole) -> None:
    if role != PlatformRole.USER and not at_least(actor, PlatformRole.SUPERADMIN):
        raise Forbidden("需要超级管理员权限", code="superadmin_required")


DisabledHandler = Callable[[Session, uuid.UUID], None]
_disabled: list[DisabledHandler] = []


def on_disabled(handler: DisabledHandler) -> DisabledHandler:
    """``handler(session, user_id)`` when somebody may not use this installation any more, in that
    transaction: what goes on without a sign-in has to end too, in every workspace."""
    _disabled.append(handler)
    return handler


def update_user(session: Session, actor: UserOut, user_id: uuid.UUID, data: UserUpdate) -> UserSummary:
    user = _user(session, user_id)
    if not (user.id == actor.id and data.status is None and data.platform_role is None):
        for id in sorted({actor.id, user.id}):  # two who take the role from each other: one of them keeps it
            hold_row(session, User, id)
        me = _user(session, actor.id)
        if me.status != UserStatus.ACTIVE or me.platform_role != actor.platform_role:
            raise Conflict.because(reason("changed_meanwhile"))
        _check_manage(actor, user)  # renaming oneself is fine
    changes: dict[str, object] = {}
    if data.platform_role is not None and data.platform_role != user.platform_role:
        check_new_user_role(actor, data.platform_role)
        changes["platform_role"] = data.platform_role.value
        user.platform_role = data.platform_role
    if data.status is not None and data.status != user.status:
        if UserStatus.PENDING in (user.status, data.status):
            raise AppError("待审核的用户请用「通过」或「拒绝」处理", code="user_pending")
        changes["status"] = data.status.value
        user.status = data.status
        if data.status == UserStatus.DISABLED:
            _end_sessions(session, user.id, keep_token=None)
            for handler in _disabled:
                handler(session, user.id)
    if data.display_name is not None and data.display_name.strip() != user.display_name:
        changes["display_name"] = data.display_name.strip()
        user.display_name = data.display_name.strip()
    if changes:
        _admin_event(session, "admin.user_updated", actor, user, details=changes)
    session.flush()
    return user_summary(session, user.id)


def approve_user(session: Session, actor: UserOut, user_id: uuid.UUID) -> UserOut:
    """Let a pending sign-up in. The caller gives them their own workspace."""
    user = _pending(session, actor, user_id)
    user.status = UserStatus.ACTIVE
    _admin_event(session, "admin.user_approved", actor, user)
    session.flush()
    return UserOut.model_validate(user)


def reject_user(session: Session, actor: UserOut, user_id: uuid.UUID) -> None:
    """Delete a pending sign-up. Nothing else exists for them yet; the address may sign up again."""
    user = _pending(session, actor, user_id)
    _admin_event(session, "admin.user_rejected", actor, user)
    session.delete(user)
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


def _give_password(session: Session, user: User, password: str, *, keep_token: str | None = None) -> int:
    """Whoever was in with the old one is out, and a link to choose one is used up. Returns how many
    sessions ended."""
    user.password_hash = hash_password(password)
    password_links.forget(session, user.email)
    return _end_sessions(session, user.id, keep_token=keep_token)


def set_password(session: Session, actor: UserOut, user_id: uuid.UUID, password: str) -> UserOut:
    """Set another user's password and sign them out everywhere. Whoever knows it can sign in as this person,
    so this is for super admins, who run the server and could do so anyway. Platform admins send a link
    (``new_password_link``)."""
    if not at_least(actor, PlatformRole.SUPERADMIN):
        raise Forbidden("需要超级管理员权限", code="superadmin_required")
    user = _user(session, user_id)
    _check_manage(actor, user)
    _give_password(session, user, password)
    _admin_event(session, "admin.password_reset", actor, user)
    session.flush()
    return UserOut.model_validate(user)


def new_password_link(session: Session, actor: UserOut, user_id: uuid.UUID) -> tuple[UserOut, str, datetime]:
    """Help somebody who cannot sign in without becoming them: the secret of a link by which they choose
    their password, and until when it works. The caller mails it to them and shows it to nobody."""
    user = _user(session, user_id)
    _check_manage(actor, user)
    if user.status != UserStatus.ACTIVE:
        raise Conflict("这个用户现在不能登录，请先启用或者通过审核", code="user_not_active")
    token, until = password_links.new(session, user.email)
    _admin_event(session, "admin.password_link_sent", actor, user)
    session.flush()
    return UserOut.model_validate(user), token, until


class PasswordLinkGone(AppError):
    status = 410
    code = "password_link_gone"


def by_password_link(session: Session, token: str) -> PasswordLinkOut:
    """Whose link this is, for whoever has it. Looking does not use it up: mail programs do so too."""
    user, until = _of_password_link(session, token)
    return PasswordLinkOut(email=user.email, display_name=user.display_name, expires_at=until)


def choose_password(session: Session, token: str, password: str) -> None:
    """Signs nobody in: the new password does, together with the second step if there is one. The mail has
    reached them, so the address is proven."""
    user, _ = _of_password_link(session, token)
    hold_row(session, User, user.id)  # whoever comes second with it, at this very moment, finds it used
    user, _ = _of_password_link(session, token)
    signed_out = _give_password(session, user, password)
    user.email_proven = True
    _own_event(session, "auth.password_chosen", user, details={"signed_out": signed_out})
    session.flush()


def _of_password_link(session: Session, token: str) -> tuple[User, datetime]:
    link = password_links.find(session, token)
    user = session.scalar(select(User).where(User.email == link.email)) if link is not None else None
    if link is None or user is None or user.status != UserStatus.ACTIVE:
        raise PasswordLinkGone("这个链接已经用过或者过期了，请让管理员重新发一个")
    return user, link.expires_at


def reset_mfa(session: Session, actor: UserOut, user_id: uuid.UUID) -> UserOut:
    """Turn off someone's two-step sign-in (they lost their phone and recovery codes) and sign
    them out everywhere. They can sign in with their password and turn it on again."""
    user = _user(session, user_id)
    if user.id == actor.id:
        raise Forbidden("不能在这里重置自己的两步验证，请到「账户安全」里操作", code="cannot_reset_own_mfa")
    _remove_mfa(session, user)
    _end_sessions(session, user.id, keep_token=None)
    _admin_event(session, "admin.mfa_reset", actor, user)
    session.flush()
    return UserOut.model_validate(user)


def reset_mfa_by_email(session: Session, email: str) -> bool:
    """For ``thingprism users reset-mfa``: someone with access to the server unlocks an account.
    Returns whether the user exists."""
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        return False
    _remove_mfa(session, user)
    _end_sessions(session, user.id, keep_token=None)
    _cli_event(session, "admin.mfa_reset", user)
    session.flush()
    return True


# ---------------------------------------------------------------- command line (recovery)


def reset_password(session: Session, email: str, password: str) -> UserOut:
    """Set a password and sign the user out everywhere. A disabled account is enabled again, so
    whoever runs this on the server can always get back in. A sign-up that waits for approval is
    refused: approving it also gives it its workspace, and that happens under 设置 → 管理 → 用户."""
    user = _by_email(session, email)
    if user.status == UserStatus.PENDING:
        raise Conflict(
            f"{user.email} 的注册还在等待审核，请在「设置 → 管理 → 用户」里通过或拒绝",
            code="sign_up_waiting",
            params={"email": user.email},
        )
    activated = user.status != UserStatus.ACTIVE
    user.status = UserStatus.ACTIVE
    _give_password(session, user, password)
    _cli_event(session, "admin.password_reset", user, status="active" if activated else None)
    session.flush()
    return UserOut.model_validate(user)


def set_platform_role(session: Session, email: str, role: PlatformRole) -> UserOut:
    user = _by_email(session, email)
    if user.platform_role != role:
        user.platform_role = role
        _cli_event(session, "admin.user_updated", user, platform_role=role.value)
    session.flush()
    return UserOut.model_validate(user)


def _cli_event(session: Session, action: str, user: User, **details: object) -> None:
    """A security event from ``thingprism users`` on the server, where nobody is signed in."""
    audit.record_security(
        session,
        action,
        user_id=user.id,
        email=user.email,
        actor_name="命令行",
        details={"cli": True, **{k: v for k, v in details.items() if v is not None}},
    )


def all_users(session: Session) -> list[UserSummary]:
    return _summaries(session, session.scalars(select(User).order_by(User.created_at, User.id)).all())


def _by_email(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise NotFound("用户不存在", code="user_not_found")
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
            mfa_enabled=u.mfa_enabled,
            has_password=u.has_password,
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
        raise Conflict("两步验证已经开启，如需更换验证器请先关闭", code="mfa_already_enabled")
    if row is None:
        raise Conflict("请先扫码添加验证器", code="totp_not_started")
    try:
        secret = box.open(row.secret_sealed, context=_totp_context(user.id))
    except SecretUnreadable:
        raise Conflict("请先扫码添加验证器", code="totp_not_started") from None
    step = totp.match(secret, code, after_step=0)
    if step is None:
        raise AppError("验证码不正确，请确认手机时间准确后再试", code="mfa_setup_code_wrong")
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
    _ask_second_step(session, box, record, code, Forbidden)
    _remove_mfa(session, record)
    _own_event(session, "auth.mfa_disabled", record)
    session.flush()


def reset_recovery_codes(
    session: Session, box: SecretBox, user: UserOut, password: str, code: str
) -> RecoveryCodesOut:
    """Ten new recovery codes; the old ones stop working. Each of them is a second step, so the password
    alone does not get them."""
    record = _confirm_password(session, user.id, password)
    if not record.mfa_enabled:
        raise Conflict("两步验证没有开启", code="mfa_not_enabled")
    _ask_second_step(session, box, record, code, Forbidden)
    codes = _new_recovery_codes(session, user.id)
    _own_event(session, "auth.recovery_codes_reset", record)
    session.flush()
    return RecoveryCodesOut(codes=codes)


def password_mark(session: Session, user_id: uuid.UUID) -> str:
    """Says which password a user has, without saying anything about it. A first step remembers it, and is
    worth nothing once the password is another one."""
    return hashlib.sha256(_user(session, user_id).password_hash.encode()).hexdigest()[:32]


def finish_mfa_login(
    session: Session, box: SecretBox, user_id: uuid.UUID, mark: str, code: str
) -> tuple[UserOut, str]:
    """Check the second step of a sign-in whose first step was passed with ``mark`` (``password_mark``).
    Returns the user and the factor used (``totp`` or ``recovery``)."""
    record = session.get(User, user_id)
    if (
        record is None
        or record.status != UserStatus.ACTIVE
        or not record.mfa_enabled
        or password_mark(session, user_id) != mark
    ):
        raise Unauthorized("登录已过期，请重新输入密码", code="mfa_expired")
    factor = _ask_second_step(session, box, record, code, Unauthorized)
    return UserOut.model_validate(record), factor


def _ask_second_step(
    session: Session, box: SecretBox, record: User, code: str, refusal: type[AppError]
) -> str:
    """The factor used. Every question for a code counts together, wherever it is asked: five wrong ones in
    15 minutes lock the second step for this user."""
    hold_row(session, User, record.id)  # one after the other, or as many are free as are sent at once
    failures = audit.failure_times(
        session, "auth.mfa_failed", since=utcnow() - LOGIN_WINDOW, user_id=record.id, limit=MFA_FAILURES
    )
    if len(failures) >= MFA_FAILURES:
        _too_many(failures[-1], "mfa_locked")
    factor = _second_factor(session, box, record, code)
    if factor is None:
        _own_event(session, "auth.mfa_failed", record)
        session.commit()  # the request fails and rolls back: keep the failure, it counts
        left = MFA_FAILURES - len(failures) - 1
        why = reason("mfa_invalid_left", left=left) if left else reason("mfa_invalid_last")
        raise refusal.because(why, details={"attempts_left": left})
    if factor == "recovery":
        _own_event(
            session, "auth.recovery_code_used", record, details={"left": _recovery_left(session, record.id)}
        )
    return factor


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
    signed_in.ended(session, [row.id])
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
    query = select(AuthSession.id).where(AuthSession.user_id == user_id)
    if keep_token:
        query = query.where(AuthSession.token_digest != token_digest(keep_token))
    ids = list(session.scalars(query))
    session.execute(delete(AuthSession).where(AuthSession.id.in_(ids)))
    signed_in.ended(session, ids)
    return len(ids)


def _mark_current_session(session: Session, token: str | None) -> None:
    """The session that just set up the authenticator counts as having passed it."""
    if token:
        session.execute(
            update(AuthSession).where(AuthSession.token_digest == token_digest(token)).values(mfa=True)
        )


# ---------------------------------------------------------------- helpers


def confirm_password(session: Session, user_id: uuid.UUID, password: str) -> None:
    """Before something that only the person themselves may do. Raises ``Forbidden``. The owner of a desktop
    installation without a password has to choose one first: an app that was left open is no proof."""
    if not session.get_one(User, user_id).has_password:
        raise Forbidden("先设置一个密码，才能做这件事", code="password_needed")
    _confirm_password(session, user_id, password)


def _confirm_password(session: Session, user_id: uuid.UUID, password: str) -> User:
    """Every question for one's own password. A wrong one counts like one at the sign-in, together with
    those: a session that was left open is no place to go on guessing."""
    record = session.get_one(User, user_id)
    _check_login_limits(session, record.email)
    if not verify_password(record.password_hash, password):
        session.rollback()  # what the request had begun does not happen; only the failure is kept
        _note_failure(session, record.email, record, method="confirm", reason="wrong_password")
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
    """A security event a platform admin caused on someone's account."""
    audit.record_security(
        session,
        action,
        user_id=user.id,
        email=user.email,
        actor_id=actor.id,
        actor_name=actor.display_name,
        details=dict(details or {}),
    )
