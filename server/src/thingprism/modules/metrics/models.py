import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, utcnow
from thingprism.core.ids import uuid7


class PostMetric(Base):
    """One observed value of one metric of one published post. Rows are only ever added: a newer
    observation (another pull, a later import, a correction typed in) becomes the latest value."""

    __tablename__ = "post_metrics"
    __table_args__ = (
        Index("ix_post_metrics_job_id_metric_observed_at", "job_id", "metric", "observed_at"),
        Index("ix_post_metrics_workspace_id_observed_at", "workspace_id", "observed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publish_jobs.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(32))
    post_id: Mapped[str | None] = mapped_column(String(512))
    """The post's ID on the platform, when known."""
    metric: Mapped[str] = mapped_column(String(16))
    value: Mapped[int] = mapped_column(BigInteger)
    observed_at: Mapped[datetime]
    """When the value was true: the pull, or the time the imported table or the member gave."""
    source: Mapped[str] = mapped_column(String(16))
    """``official`` (the platform's API), ``import`` (a table from the platform) or ``manual``."""
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    """Who imported or typed it; empty for official pulls."""
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class MetricPull(Base):
    """When to read a post's metrics from its platform's official API next: 1 hour, 24 hours,
    72 hours, 7 days and 30 days after it was published (``stage`` checkpoints are done)."""

    __tablename__ = "metric_pulls"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publish_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="SET NULL")
    )
    platform: Mapped[str] = mapped_column(String(32))
    post_id: Mapped[str] = mapped_column(String(512))
    published_at: Mapped[datetime]
    stage: Mapped[int] = mapped_column(default=0)
    next_at: Mapped[datetime | None] = mapped_column(index=True)
    """Empty once the last checkpoint is done."""
    last_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(300))
