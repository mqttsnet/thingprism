"""a banner and a sound for each kind of notification, one notice for one matter, and where people are

What a member had switched off for pop-ups becomes a choice of theirs. What pops up by itself is no
longer kept for everybody, so a later default reaches those who changed nothing.

Revision ID: 0031
Revises: 0030
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from thingprism.core.db import UTCDateTime

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("notification_preferences") as batch_op:
        batch_op.add_column(sa.Column("choices", sa.JSON(), nullable=False, server_default="{}"))
        batch_op.add_column(
            sa.Column("quiet_in_front", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.add_column(sa.Column("everywhere", sa.Boolean(), nullable=False, server_default=sa.false()))
    _carry_over()
    with op.batch_alter_table("notification_preferences") as batch_op:
        batch_op.drop_column("muted_push")

    with op.batch_alter_table("notifications") as batch_op:
        batch_op.add_column(sa.Column("matter", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("settled_at", TS, nullable=True))
        batch_op.add_column(sa.Column("shown_at", TS, nullable=True))
        batch_op.create_index("ix_notifications_workspace_id_matter", ["workspace_id", "matter"])
    with op.batch_alter_table("notification_events") as batch_op:
        batch_op.add_column(sa.Column("matter", sa.String(length=80), nullable=True))

    op.create_table(
        "notification_places",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("place_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("able", sa.Boolean(), nullable=False),
        sa.Column("seen_at", TS, nullable=False),
        sa.Column("active_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_notification_places_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "place_id", name=op.f("pk_notification_places")),
    )


def _carry_over() -> None:
    table = sa.table(
        "notification_preferences",
        sa.column("workspace_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("muted_push", sa.JSON()),
        sa.column("choices", sa.JSON()),
    )
    connection = op.get_bind()
    for row in connection.execute(sa.select(table)).all():
        muted = json.loads(row.muted_push) if isinstance(row.muted_push, str) else row.muted_push
        if not muted:
            continue
        connection.execute(
            table.update()
            .where(table.c.workspace_id == row.workspace_id, table.c.user_id == row.user_id)
            .values(choices={str(category): {"banner": False} for category in muted})
        )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
