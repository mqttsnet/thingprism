"""What a team gives its members: pools of API keys, seats of a subscription the company bought, proxies,
and the team's skills and MCP servers."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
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
