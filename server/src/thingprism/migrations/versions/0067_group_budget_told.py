"""a group's monthly budget: what whoever looks after the team was told about it this month

Revision ID: 0067
Revises: 0066
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("team_groups", schema=None) as batch_op:
        batch_op.add_column(sa.Column("told_month", sa.String(length=7), nullable=True))
        batch_op.add_column(sa.Column("told_percent", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
