"""gateway cross-model fallback chains

Revision ID: 0056
Revises: 0055
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("gateway_models", schema=None) as batch_op:
        batch_op.add_column(sa.Column("fallback_models", sa.JSON(), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
