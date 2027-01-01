import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class Account(Timestamped, Base):
    """One login: a person's account at a vendor, signed in for one of its tools, as an API key, or on
    its website. The logins of the same person at the same vendor share ``identity_id``; to the user
    they are one account."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("identity_id", "provider"),
        Index("ix_accounts_workspace_id_provider", "workspace_id", "provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    identity_id: Mapped[uuid.UUID] = mapped_column(index=True)
    """The first login's own ID. ``name``, ``tags``, ``note``, the proxy, the region and the one-time
    code belong to the whole account and are the same in all of its rows (``service.shared``)."""
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    """Whose login it is: a subscription belongs to the person who signed it in, and nobody else sees or
    uses it, whatever their role. ``None``: the workspace's, as every API key is. It goes with its owner;
    without one it would suddenly belong to everybody."""
    draft: Mapped[bool] = mapped_column(default=False)
    """Made for a sign-in that has not succeeded yet: in no list, and removed when it is given up."""
    provider: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(8))
    """``tool``, ``api`` or ``web``: the provider's kind, kept so that the account still makes sense
    when its provider fails to load."""
    login_method: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(80))
    color: Mapped[str] = mapped_column(String(4))
    """``1`` to ``8``, a slot of the palette, or ``h0`` to ``h359``, a hue. The page makes a colour of it
    that can be told from its background in light and dark. Of the whole account, like the name."""
    email: Mapped[str | None] = mapped_column(String(254))
    plan: Mapped[str | None] = mapped_column(String(40))
    expires_on: Mapped[date | None]
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(String(500), default="")
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    """The provider's own settings, checked by its ``options_model``. Nothing here reads them."""

    status: Mapped[str] = mapped_column(String(16), default="unknown")
    """``ok``, ``needs_login`` or ``unknown``. Pausing is separate, so resuming restores this."""
    status_reason: Mapped[Reason | None]
    paused: Mapped[bool] = mapped_column(default=False)
    is_default: Mapped[bool] = mapped_column(default=False)
    """The one used when nothing else is said; at most one per provider in a workspace."""

    proxy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("proxies.id"), index=True)
    """No ON DELETE action on purpose: a proxied account must never become a direct one by accident."""
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), index=True
    )
    """Where the account is signed in; ``None`` for API keys, which need no device."""
    cli_timezone: Mapped[bool] = mapped_column(default=False)
    share_skills: Mapped[bool] = mapped_column(default=True)
    share_mcp: Mapped[bool] = mapped_column(default=True)
    share_history: Mapped[bool] = mapped_column(default=True)
    environment_note: Mapped[Reason | None]
    environment_changed_at: Mapped[datetime | None]
    """The last change of what the provider sees (exit, time zone, device), so a member can tell."""

    identity_key: Mapped[str | None] = mapped_column(String(64))
    """A fingerprint of the provider's account ID: the same account signed in twice is noticed. Compared with
    ``providers/common/who.py`` and never with ``==``: it may lack the workspace at the vendor."""
    vendor_workspace: Mapped[str | None] = mapped_column(String(120))
    """What the vendor calls the workspace or organisation this sign-in is for, where it has told one."""
    identity_hint: Mapped[str | None] = mapped_column(String(80))
    """The installation ID the official program made for this account, masked. Shown, never compared."""
    base_url: Mapped[str | None] = mapped_column(String(2048))
    balance_alert: Mapped[float | None]
    """Of an API key: tell its admins once when less than this is left, in the currency of the service."""
    secret_sealed: Mapped[str | None] = mapped_column(Text)
    key_hint: Mapped[str | None] = mapped_column(String(16))
    otp_sealed: Mapped[str | None] = mapped_column(Text)

    last_used_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    def __init__(self, **values: Any) -> None:
        # Decided here and not at the flush, because the second ID depends on the first.
        values.setdefault("id", uuid7())
        values.setdefault("identity_id", values["id"])
        values.setdefault("color", "1")
        super().__init__(**values)


class QuotaState(Base):
    """The latest reading of an account's quota as a whole: where from, when, and what went wrong."""

    __tablename__ = "quota_states"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(40), default="")
    observed_at: Mapped[datetime | None]
    """When the numbers were read. A failed reading keeps the numbers and this time."""
    error: Mapped[Reason | None]
    attempts: Mapped[int] = mapped_column(default=0)
    """Failed readings in a row."""
    asked_at: Mapped[datetime | None]
    next_at: Mapped[datetime | None] = mapped_column(index=True)
    """When to read again; ``None`` means now."""
    resets: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    """The vendor's ``Resets`` of the latest reading. ``None``: it told none, or there are none."""
    confirm: Mapped[bool] = mapped_column(default=False)
    """A number jumped back up before its reset: read once more before believing it."""
    balance_told: Mapped[bool] = mapped_column(default=False, server_default=false())
    """It was told that the balance is below ``balance_alert``. Again only after it was above it."""


class ResetUse(Base):
    """The latest time somebody used a reset of this account's quota. Written down before anything is sent: as
    long as nobody knows how it ended, pressing again is the same attempt and never uses a second one."""

    __tablename__ = "reset_uses"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    attempt: Mapped[str] = mapped_column(String(36), unique=True)
    """What the vendor tells one attempt from the next by."""
    state: Mapped[str] = mapped_column(String(16))
    """``running``, ``unsure``, ``done`` or ``failed`` (then it was not used)."""
    message: Mapped[Reason | None]
    asked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    asked_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    trace_id: Mapped[str | None] = mapped_column(String(32))


class QuotaWindowRow(Base):
    """One limit of an account in the latest reading: five hours, a week, or one model's share."""

    __tablename__ = "quota_windows"
    __table_args__ = (UniqueConstraint("account_id", "kind", "scope"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    """``five_hour``, ``day``, ``week``, ``month`` or ``credits``."""
    scope: Mapped[str] = mapped_column(String(80), default="")
    """Empty for the whole account, else the model or model family it is about."""
    remaining: Mapped[int | None]
    """Percent left, 0-100. ``None`` is unknown, which is not 0."""
    amount: Mapped[str | None] = mapped_column(String(40))
    """What is left as the provider says it, for a balance: ``$18.20``."""
    resets_at: Mapped[datetime | None]


class Cooldown(Base):
    """An account resting after an error, as a whole (``scope`` empty) or for one model."""

    __tablename__ = "cooldowns"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    scope: Mapped[str] = mapped_column(String(120), primary_key=True, default="")
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(24), default="")
    """The class of error, so that a different one starts counting afresh."""
    streak: Mapped[int] = mapped_column(default=0)
    until: Mapped[datetime | None]
    """``None`` while errors are only being counted."""
    reason: Mapped[Reason | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class SignIn(Timestamped, Base):
    """One attempt to sign an account in. A device runs it and reports; see ``sign_ins``."""

    __tablename__ = "sign_ins"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(40))
    method: Mapped[str] = mapped_column(String(16))
    pool_id: Mapped[uuid.UUID | None]
    """The pool the account joins once it is signed in."""
    seat_plan_id: Mapped[uuid.UUID | None]
    """The seat of the team this is for."""
    state: Mapped[str] = mapped_column(String(16), default="starting", index=True)
    url: Mapped[str | None] = mapped_column(String(4096))
    user_code: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[Reason | None]
    trace_id: Mapped[str | None] = mapped_column(String(32))
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]


class AccountSettings(Base):
    """How a workspace reads quota. No row means the defaults."""

    __tablename__ = "account_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    quota_refresh_minutes: Mapped[int]
    low_quota_percent: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
