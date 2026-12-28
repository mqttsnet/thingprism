import enum
import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from thingprism.integrations.oauth import OAuthProvider


class PlatformRole(enum.StrEnum):
    """What someone may do on this installation, apart from any workspace role.

    Platform roles never open a workspace: a platform admin manages people, sign-up and what each
    workspace may use, but sees a workspace's content only as one of its members.
    """

    SUPERADMIN = "superadmin"
    """Everything below, plus sign-up policy, new-workspace defaults and platform roles."""
    ADMIN = "admin"
    """Users with the ``user`` role (create, approve, disable, reset passwords), sign-up links,
    and each workspace's features and limits."""
    USER = "user"


PLATFORM_ROLE_LABELS = {
    PlatformRole.SUPERADMIN: "超级管理员",
    PlatformRole.ADMIN: "平台管理员",
    PlatformRole.USER: "用户",
}

PLATFORM_ROLE_RANK = {PlatformRole.USER: 0, PlatformRole.ADMIN: 1, PlatformRole.SUPERADMIN: 2}


class UserStatus(enum.StrEnum):
    ACTIVE = "active"
    PENDING = "pending"
    """Signed up while approval is required; cannot sign in until a platform admin approves."""
    DISABLED = "disabled"


Language = Literal["auto", "zh-CN", "en"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    platform_role: PlatformRole
    mfa_enabled: bool = False
    """Two-step sign-in is on."""
    has_password: bool = True
    """The owner of a desktop installation may have none."""
    app_asks: bool = True
    """The desktop app asks for the sign-in when it opens."""
    language: Language = "auto"
    """``auto``: as the browser."""


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class LoginOut(BaseModel):
    """The result of the password step. With ``mfa_required`` no session exists yet: send a code to
    ``POST /api/auth/login/mfa`` (the browser holds the short-lived challenge cookie)."""

    mfa_required: bool
    user: UserOut | None
    """The signed-in user; empty until the second step is done."""


# ---------------------------------------------------------------- two-step sign-in


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=32)
    """Six digits from the authenticator app, or one recovery code (``xxxx-xxxx-xxxx-xxxx``)."""


class PasswordConfirm(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    """The current password, confirming it is really the account's owner."""


class SecondStepIn(PasswordConfirm):
    code: str = Field(min_length=6, max_length=32)
    """A code from the authenticator app, or a recovery code."""


class MfaStatus(BaseModel):
    enabled: bool
    enabled_at: datetime | None
    recovery_codes_left: int


class TotpSetupOut(BaseModel):
    secret: str
    """Base32, for typing into an authenticator app by hand."""
    uri: str
    """``otpauth://`` address to show as a QR code."""


class RecoveryCodesOut(BaseModel):
    codes: list[str]
    """Shown once. Each signs in one time without the authenticator."""


class SessionOut(BaseModel):
    """A device the current user is signed in on."""

    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime | None
    expires_at: datetime
    ip: str | None
    user_agent: str
    method: str
    """``password``, ``google``, ``github``, ``setup``, ``register`` or ``invitation``."""
    mfa: bool
    current: bool
    """The session this request was made with."""


class NewPerson(BaseModel):
    """Somebody who chooses a password later, by a link."""

    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=80)


class NewUser(NewPerson):
    password: str = Field(min_length=10, max_length=256)


class PasswordLinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    """What stands behind the ``#`` of the link, so that it is in no log of a server on the way."""


class PasswordLinkOut(BaseModel):
    email: str
    display_name: str
    expires_at: datetime


class PasswordByLink(PasswordLinkIn):
    new_password: str = Field(min_length=10, max_length=256)


class ProfileUpdate(BaseModel):
    """What is given changes; the rest stays."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    language: Language | None = None


class AppStart(BaseModel):
    asks: bool
    """Whether the desktop app asks for the sign-in when it opens."""
    my_password: SecretStr | None = Field(default=None, max_length=256)
    """To let it open without asking."""


class PasswordChange(BaseModel):
    current_password: str | None = Field(default=None, max_length=256)
    """Not for the first one."""
    new_password: str = Field(min_length=10, max_length=256)
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    """With the first password: the address to sign in with from then on."""


class OAuthProviderOut(BaseModel):
    """A sign-in provider the deployment has configured."""

    id: OAuthProvider
    name: str


class OAuthStartIn(BaseModel):
    redirect: str | None = Field(default=None, max_length=2048)
    """Path to open afterwards, e.g. ``/w/<id>/works``. Anything but a path on this site is ignored."""
    link: bool = False
    """Bind the account to the signed-in user instead of signing in."""


class OAuthStartOut(BaseModel):
    url: str
    """The provider's page; the browser goes there next."""


class IdentityOut(BaseModel):
    """A Google or GitHub account linked to the current user."""

    model_config = ConfigDict(from_attributes=True)

    provider: OAuthProvider
    label: str
    created_at: datetime
    last_used_at: datetime | None


# ---------------------------------------------------------------- registration

_DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class RegistrationMode(enum.StrEnum):
    CLOSED = "closed"
    """Only platform admins create accounts (and workspace invitations still work)."""
    INVITE = "invite"
    """People sign up with a sign-up link (or its code) a platform admin handed out."""
    OPEN = "open"
    """Anyone may sign up; a sign-up link skips approval."""


class RegistrationSettings(BaseModel):
    """Who may sign up and how. Super admins set it in 设置 → 注册与登录."""

    mode: RegistrationMode
    email_verification: bool
    """Sign-up needs a code mailed to the address (needs ``THINGPRISM_SMTP_*``)."""
    approval_required: bool
    """Open sign-ups wait for a platform admin. Sign-ups through a link never wait."""
    domains: list[str] = Field(max_length=50)
    """Lowercase domains such as ``example.com``; empty allows any address."""

    @field_validator("domains")
    @classmethod
    def _domains(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            domain = item.strip().lower().removeprefix("@")
            if not _DOMAIN.match(domain):
                raise ValueError(f"不是有效的域名：{item}")
            if domain not in cleaned:
                cleaned.append(domain)
        return cleaned


class RegistrationStatus(BaseModel):
    """What the sign-up page needs to know, for a visitor with or without a sign-up link."""

    mode: RegistrationMode
    available: bool
    """Signing up can go ahead now: registration is open, or the link is valid."""
    invite: bool | None
    """Whether the given link code is valid; null when none was given."""
    email_verification: bool
    approval: bool
    """A new account waits for a platform admin before it can sign in."""
    domains: list[str]


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


_INVITE = Field(default=None, max_length=40)
"""A sign-up link's code, from ``/register?invite=<code>`` or typed in."""


class CodeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    invite: str | None = _INVITE

    _email = field_validator("email", mode="before")(_strip)


class CodeSent(BaseModel):
    resend_after: int
    """Seconds before another code may be requested."""
    expires_in: int
    """Seconds the code stays valid."""


class RegisterIn(NewUser):
    code: str | None = Field(default=None, pattern=r"^\d{6}$")
    """The emailed code; required when sign-up needs email verification."""
    invite: str | None = _INVITE

    _trimmed = field_validator("email", "code", "invite", mode="before")(_strip)


class RegisterOut(BaseModel):
    user: UserOut
    pending: bool
    """The account waits for approval; no session was started."""


class SignupLinkIn(BaseModel):
    note: str = Field(default="", max_length=80)
    """Where the link is handed out, e.g. a channel or an event; shown to admins only."""
    max_uses: int | None = Field(default=None, ge=1, le=100_000)
    """Empty: no limit."""
    days: int | None = Field(default=None, ge=1, le=365)
    """Days until it expires. Empty: never."""


SignupLinkStatus = Literal["active", "used_up", "expired", "revoked"]


class SignupLinkOut(BaseModel):
    id: uuid.UUID
    code: str | None
    """The code people type or the link carries (``/register?invite=<code>``). Null if it can no
    longer be read (the server's secret key changed)."""
    note: str
    max_uses: int | None
    used_count: int
    expires_at: datetime | None
    created_at: datetime
    created_by_name: str | None
    status: SignupLinkStatus


# ---------------------------------------------------------------- user administration (platform admins)


class UserSummary(BaseModel):
    """A user as platform admins see it."""

    id: uuid.UUID
    email: str
    display_name: str
    platform_role: PlatformRole
    status: UserStatus
    created_at: datetime
    last_login_at: datetime | None
    providers: list[OAuthProvider]
    """Linked Google or GitHub accounts."""
    signup_link_id: uuid.UUID | None
    """The sign-up link the user came through."""
    mfa_enabled: bool
    has_password: bool
    """``False``: they have got a link by mail and have not chosen one yet."""


class UserPage(BaseModel):
    items: list[UserSummary]
    total: int
    pending: int
    """Users waiting for approval, whatever the filter."""


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    status: UserStatus | None = None
    """``active`` or ``disabled``. Disabling signs the user out everywhere; their workspaces and work
    stay. A pending user is approved with ``/approve`` instead."""
    platform_role: PlatformRole | None = None
    """Super admins only."""


class PasswordIn(BaseModel):
    password: str = Field(min_length=10, max_length=256)
