"""What a team gives its members: pools of API keys, seats of a subscription the company bought, proxies,
and the team's skills and MCP servers."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class SeatPlan(Timestamped, Base):
    """A subscription with seats that the company bought at a vendor. Each seat is for one person, who
    signs in with it on their own."""

    __tablename__ = "seat_plans"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(80))
    places: Mapped[int]
    """How many people can have one."""


class Share(Base):
    """One thing one member may use. Admins and owners use the workspace's things without any."""

    __tablename__ = "shares"
    __table_args__ = (
        UniqueConstraint("user_id", "pool_id", name="uq_shares_user_id_pool_id"),
        UniqueConstraint("user_id", "proxy_id", name="uq_shares_user_id_proxy_id"),
        UniqueConstraint("user_id", "seat_plan_id", name="uq_shares_user_id_seat_plan_id"),
        Index(
            "uq_shares_toolkit",
            "workspace_id",
            "user_id",
            unique=True,
            sqlite_where=text("kind = 'toolkit'"),
            postgresql_where=text("kind = 'toolkit'"),
        ),
        CheckConstraint(
            "(kind = 'pool') = (pool_id IS NOT NULL) AND (kind = 'proxy') = (proxy_id IS NOT NULL)"
            " AND (kind = 'seat') = (seat_plan_id IS NOT NULL)",
            name="target",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))
    """``pool``, ``seat``, ``proxy`` or ``toolkit`` (all of the team's skills and MCP servers)."""
    pool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), index=True)
    proxy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("proxies.id", ondelete="CASCADE"), index=True
    )
    seat_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("seat_plans.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    """A seat: the login its holder made with it; ``None``: they have not signed in yet."""
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SeatRemoval(Timestamped, Base):
    """A seat that was taken back here and is still somebody's at the vendor, who goes on charging for it.
    It stays until an administrator says that it was removed there; nobody else can know."""

    __tablename__ = "seat_removals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    seat_plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("seat_plans.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(80))
    """Of the seat, and below of who had it, as they were then: both may be gone from here."""
    person: Mapped[str] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(254))


class TeamGroup(Timestamped, Base):
    """A department or team group with shared resources and an optional monthly token budget."""

    __tablename__ = "team_groups"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_team_groups_workspace_id_name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    monthly_tokens: Mapped[int | None] = mapped_column(BigInteger, default=None)
    """Combined monthly token budget for members of this group; ``None`` means no group limit."""
    told_month: Mapped[str | None] = mapped_column(String(7), default=None)
    """The month (UTC, ``2027-01``) in which it was last told how much of the budget is used."""
    told_percent: Mapped[int] = mapped_column(default=0)


class TeamGroupMember(Base):
    """Membership of a workspace member in a department group."""

    __tablename__ = "team_group_members"

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("team_groups.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class TeamGroupShare(Base):
    """A pool, proxy or the workspace toolkit shared with every member of a department group."""

    __tablename__ = "team_group_shares"
    __table_args__ = (
        UniqueConstraint("group_id", "pool_id", name="uq_team_group_shares_group_id_pool_id"),
        UniqueConstraint("group_id", "proxy_id", name="uq_team_group_shares_group_id_proxy_id"),
        Index(
            "uq_team_group_shares_toolkit",
            "group_id",
            unique=True,
            sqlite_where=text("kind = 'toolkit'"),
            postgresql_where=text("kind = 'toolkit'"),
        ),
        CheckConstraint(
            "(kind = 'pool') = (pool_id IS NOT NULL) AND (kind = 'proxy') = (proxy_id IS NOT NULL)",
            name="group_share_target",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("team_groups.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    """``pool``, ``proxy`` or ``toolkit``."""
    pool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pools.id", ondelete="CASCADE"), index=True)
    proxy_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("proxies.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
