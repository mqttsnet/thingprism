"""post metrics: observed values of published posts with their source, the official pull schedule,
and each publish job's post ID and link on the platform

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import thingprism.core.db

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = thingprism.core.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("publish_jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("post_id", sa.String(length=512), nullable=True))
        batch_op.add_column(sa.Column("post_url", sa.String(length=2048), nullable=True))
        batch_op.create_index(
            "ix_publish_jobs_workspace_id_post_id", ["workspace_id", "post_id"], unique=False
        )

    op.create_table(
        "post_metrics",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("post_id", sa.String(length=512), nullable=True),
        sa.Column("metric", sa.String(length=16), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("observed_at", TS, nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_post_metrics_actor_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["publish_jobs.id"],
            name=op.f("fk_post_metrics_job_id_publish_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_post_metrics_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_post_metrics")),
    )
    with op.batch_alter_table("post_metrics", schema=None) as batch_op:
        batch_op.create_index(
            "ix_post_metrics_job_id_metric_observed_at", ["job_id", "metric", "observed_at"], unique=False
        )
        batch_op.create_index(
            "ix_post_metrics_workspace_id_observed_at", ["workspace_id", "observed_at"], unique=False
        )

    op.create_table(
        "metric_pulls",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("post_id", sa.String(length=512), nullable=False),
        sa.Column("published_at", TS, nullable=False),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("next_at", TS, nullable=True),
        sa.Column("last_at", TS, nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["platform_accounts.id"],
            name=op.f("fk_metric_pulls_account_id_platform_accounts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["publish_jobs.id"],
            name=op.f("fk_metric_pulls_job_id_publish_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_metric_pulls_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_metric_pulls")),
    )
    with op.batch_alter_table("metric_pulls", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_metric_pulls_next_at"), ["next_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_metric_pulls_workspace_id"), ["workspace_id"], unique=False)


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
