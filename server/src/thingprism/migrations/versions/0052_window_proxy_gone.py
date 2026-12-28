"""windows whose own proxy was deleted

Revision ID: 0052
Revises: 0051
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("instances", schema=None) as batch_op:
        batch_op.add_column(sa.Column("proxy_gone", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("instances", schema=None) as batch_op:
        batch_op.alter_column("proxy_gone", server_default=None)


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
