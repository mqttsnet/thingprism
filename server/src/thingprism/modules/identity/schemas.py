import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from thingprism.integrations.oauth import OAuthProvider


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    is_superadmin: bool
    mfa_enabled: bool = False
    """Two-step sign-in is on."""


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


class MfaDisableIn(PasswordConfirm):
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


class NewUser(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=10, max_length=256)


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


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


class RegistrationSettings(BaseModel):
    """Whether people may sign up with an email code, and which address domains they may use."""

    open: bool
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


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


class CodeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    _email = field_validator("email", mode="before")(_strip)


class CodeSent(BaseModel):
    resend_after: int
    """Seconds before another code may be requested."""
    expires_in: int
    """Seconds the code stays valid."""


class RegisterIn(NewUser):
    code: str = Field(pattern=r"^\d{6}$")

    _trimmed = field_validator("email", "code", mode="before")(_strip)


# ---------------------------------------------------------------- user administration (super admins)


class UserSummary(BaseModel):
    """A user as super admins see it."""

    id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    is_superadmin: bool
    created_at: datetime
    last_login_at: datetime | None
    providers: list[OAuthProvider]
    """Linked Google or GitHub accounts."""
    mfa_enabled: bool


class UserPage(BaseModel):
    items: list[UserSummary]
    total: int


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    is_active: bool | None = None
    """Deactivating signs the user out everywhere; their workspaces and work stay."""
    is_superadmin: bool | None = None


class PasswordIn(BaseModel):
    password: str = Field(min_length=10, max_length=256)
