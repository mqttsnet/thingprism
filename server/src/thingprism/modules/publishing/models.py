import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class PublicationSnapshot(Timestamped, Base):
    """What a publish job sends, frozen when it was queued (rule R5). Media are referenced by blob
    hash; editing the work afterwards never changes a snapshot."""

    __tablename__ = "publication_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    work_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"), index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    revision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("revisions.id", ondelete="SET NULL"))
    revision_number: Mapped[int | None]
    work_title: Mapped[str] = mapped_column(String(200), default="")
    platform: Mapped[str] = mapped_column(String(32))
    format: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    cover: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    images: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    video: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    options: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    price: Mapped[str | None] = mapped_column(String(16))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PublishRequest(Base):
    """Rule R2: one submission from the publish dialog, keyed by the client's request key."""

    __tablename__ = "publish_requests"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    signature: Mapped[str] = mapped_column(String(64))
    job_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PublishJob(Base):
    """One intent to publish one snapshot with one account."""

    __tablename__ = "publish_jobs"
    __table_args__ = (
        Index("ix_publish_jobs_workspace_id_status", "workspace_id", "status"),
        Index("ix_publish_jobs_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_publish_jobs_account_id_status", "account_id", "status"),
        Index("ix_publish_jobs_status_scheduled_at", "status", "scheduled_at"),
        Index("ix_publish_jobs_workspace_id_post_id", "workspace_id", "post_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    batch_id: Mapped[uuid.UUID] = mapped_column(index=True)
    position: Mapped[int] = mapped_column(default=0)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("publication_snapshots.id", ondelete="CASCADE"), index=True
    )
    work_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="SET NULL")
    )
    account_name: Mapped[str] = mapped_column(String(80))
    platform: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24))
    phase: Mapped[str] = mapped_column(String(16), default="ready")
    mode: Mapped[str] = mapped_column(String(8), default="auto")
    """``auto``: the runner clicks the final publish button. ``semi``: it fills the post in and stops
    there; a member checks the page and publishes it themselves."""
    scheduled_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(default=0)
    reviewed_attempt: Mapped[int | None]
    completed_by: Mapped[str | None] = mapped_column(String(8))
    message: Mapped[str] = mapped_column(String(500), default="")
    reason: Mapped[str | None] = mapped_column(String(32))
    """Why the last attempt stopped, as a code, when it is one people look for (``page_changed``)."""
    reason_step: Mapped[str | None] = mapped_column(String(80))
    """For ``page_changed``: the step of the platform's page that failed."""
    receipt_url: Mapped[str | None] = mapped_column(String(2048))
    post_id: Mapped[str | None] = mapped_column(String(512))
    """The post's ID on the platform: from an official API's receipt, or confirmed in a metrics import."""
    post_url: Mapped[str | None] = mapped_column(String(2048))
    """The post's own link (not a "published" page): an official receipt, or confirmed in an import."""
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]


class PublishAttempt(Base):
    """One run of a job on a runner. Reports carry ``attempt_no``; stale ones are dropped (R3)."""

    __tablename__ = "publish_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_no", name="uq_publish_attempts_job_id_attempt_no"),
        # Recent attempts by how they ended: page changes and successes per platform.
        Index("ix_publish_attempts_outcome_ended_at", "outcome", "ended_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("publish_jobs.id", ondelete="CASCADE"), index=True)
    attempt_no: Mapped[int]
    runner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("runners.id", ondelete="SET NULL"))
    phase: Mapped[str] = mapped_column(String(16), default="ready")
    outcome: Mapped[str | None] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(String(500), default="")
    step: Mapped[str | None] = mapped_column(String(80))
    """For ``outcome=page_changed``: the step of the platform's page that failed."""
    receipt_url: Mapped[str | None] = mapped_column(String(2048))
    exit_ip: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]


class PlatformQueue(Base):
    """A platform's publishing queue in one workspace, once it has been paused. While ``resumed_at``
    is empty it is paused: the platform's due jobs wait (nobody claims them) until an admin resumes
    it. Paused by an admin (``reason=manual``) or by itself after the platform's page changed for
    several accounts in a short while (``page_changed``). The columns describe the latest pause."""

    __tablename__ = "platform_queues"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    platform: Mapped[str] = mapped_column(String(32), primary_key=True)
    reason: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(String(300), default="")
    step: Mapped[str | None] = mapped_column(String(80))
    paused_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    paused_at: Mapped[datetime] = mapped_column(default=utcnow)
    resumed_at: Mapped[datetime | None]
    """When an admin resumed it; empty while paused. Page changes before it no longer count."""
