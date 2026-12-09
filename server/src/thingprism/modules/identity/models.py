import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped
from thingprism.core.ids import uuid7


class User(Timestamped, Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    is_superadmin: Mapped[bool] = mapped_column(default=False, server_default=false())
    """Manages users and registration for the whole installation, beyond any workspace role."""
    last_login_at: Mapped[datetime | None]


class AuthSession(Timestamped, Base):
    __tablename__ = "auth_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]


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
    registration_open: Mapped[bool] = mapped_column(default=False)
    registration_domains: Mapped[list[Any]] = mapped_column(JSON, default=list)
    """Lowercase domains new users' addresses must be under; empty allows any."""
    updated_at: Mapped[datetime]
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
