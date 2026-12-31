import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Enum, ForeignKey, Index, String, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7

from .schemas import PlatformRole, RegistrationMode, UserStatus


def _enum(kind: type[enum.StrEnum], name: str) -> Enum:
    return Enum(kind, name=name, native_enum=False, length=16, values_callable=lambda e: [m.value for m in e])


class User(Timestamped, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    email_proven: Mapped[bool] = mapped_column(default=False, server_default=false())
    """Somebody has shown here that mail to this address reaches them. Anybody can write down any address, so
    only then does it lead to this user from outside (``user_for_profile``)."""
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    platform_role: Mapped[PlatformRole] = mapped_column(
        _enum(PlatformRole, "platform_role"),
        default=PlatformRole.USER,
        server_default=PlatformRole.USER.value,
    )
    """What the user may manage on this installation, beyond any workspace role."""
    status: Mapped[UserStatus] = mapped_column(
        _enum(UserStatus, "user_status"), default=UserStatus.ACTIVE, server_default=UserStatus.ACTIVE.value
    )
    signup_link_id: Mapped[uuid.UUID | None]
    """The sign-up link the user registered with. Links are revoked, never deleted."""
    language: Mapped[str] = mapped_column(String(8), default="auto", server_default="auto")
    """``auto`` (as the browser), ``zh-CN`` or ``en``: pages, notifications and mail."""
    app_opens: Mapped[bool] = mapped_column(default=False, server_default=false())
    """The desktop app on this computer lets them in although they have a password. So it stays for an owner
    who began without one; with several people it means nothing."""
    last_login_at: Mapped[datetime | None]
    mfa_enabled_at: Mapped[datetime | None]
    """When two-step sign-in was turned on; unset while it is off. The authenticator is in
    ``user_totp``; any later second factor (passkeys) also sets this."""

    @property
    def mfa_enabled(self) -> bool:
        return self.mfa_enabled_at is not None

    @property
    def has_password(self) -> bool:
        """The owner of a desktop installation has none until they choose one: then the app lets them in, and
        no password fits (``core.security.verify_password``)."""
        return bool(self.password_hash)

    @property
    def app_asks(self) -> bool:
        return self.has_password and not self.app_opens


class AuthSession(Timestamped, Base):
    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str] = mapped_column(String(200), default="", server_default="")
    method: Mapped[str] = mapped_column(String(16), default="password", server_default="password")
    """How the session began: ``password``, ``google``, ``github``, ``setup``, ``register`` or
    ``invitation``."""
    mfa: Mapped[bool] = mapped_column(default=False, server_default=false())
    """The sign-in passed a second factor."""
    last_seen_at: Mapped[datetime | None]
    """Last request, written at most every few minutes."""


class UserTotp(Base):
    """A user's authenticator app. Unconfirmed until a code from it has been entered once."""

    __tablename__ = "user_totp"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    secret_sealed: Mapped[str] = mapped_column(String(512))
    """The base32 secret, sealed with ``SecretBox`` (context ``totp:<user_id>``)."""
    confirmed_at: Mapped[datetime | None]
    last_step: Mapped[int] = mapped_column(default=0)
    """The time step of the last accepted code; codes from it or earlier are refused."""
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class RecoveryCode(Timestamped, Base):
    """A one-time code for signing in without the authenticator. Only its digest is stored."""

    __tablename__ = "recovery_codes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_digest: Mapped[str] = mapped_column(String(64))
    used_at: Mapped[datetime | None]


class UserIdentity(Timestamped, Base):
    """A Google or GitHub account linked to a user, so the user can sign in with it.

    One account belongs to one user, and a user links at most one account per provider.
    """

    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("provider", "subject"), UniqueConstraint("user_id", "provider"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(String(255))
    """The provider's stable account ID (Google ``sub``, GitHub user ID)."""
    label: Mapped[str] = mapped_column(String(254))
    """The GitHub login or Google address, refreshed at every sign-in."""
    last_used_at: Mapped[datetime | None]


class EmailCode(Timestamped, Base):
    """A verification code sent by email. Only its digest is stored; rows stay a day for rate limits."""

    __tablename__ = "email_codes"
    __table_args__ = (Index("ix_email_codes_email_created_at", "email", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    email: Mapped[str] = mapped_column(String(254))
    purpose: Mapped[str] = mapped_column(String(16))
    code_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)


class SystemSettings(Base):
    """Installation-wide settings managed by super admins. A single row, ``id = 1``."""

    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_mode: Mapped[RegistrationMode] = mapped_column(
        _enum(RegistrationMode, "registration_mode"), default=RegistrationMode.CLOSED
    )
    email_verification: Mapped[bool] = mapped_column(default=True)
    approval_required: Mapped[bool] = mapped_column(default=False)
    registration_domains: Mapped[list[Any]] = mapped_column(JSON, default=list)
    """Lowercase domains new users' addresses must be under; empty allows any."""
    sync_allowed: Mapped[bool] = mapped_column(default=True, server_default=true())
    """Whether this server keeps the locked lists of people who sync their computers (``modules/vault``)."""
    updated_at: Mapped[datetime]
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SignupLink(Timestamped, Base):
    """A link (or the code in it) that lets people sign up while registration is by link only,
    and skips approval while it is open. Revoked, never deleted: users keep pointing at it."""

    __tablename__ = "signup_links"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    code_digest: Mapped[str] = mapped_column(String(64), unique=True)
    code_sealed: Mapped[str] = mapped_column(String(255))
    """The code sealed with the server's secret key, so admins can copy the link again."""
    note: Mapped[str] = mapped_column(String(80), default="")
    max_uses: Mapped[int | None]
    used_count: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None]
