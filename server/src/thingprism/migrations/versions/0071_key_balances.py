"""telling when the balance of an API key is low

Revision ID: 0071
Revises: 0070
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0071"
down_revision: str | None = "0070"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("balance_alert", sa.Double(), nullable=True))
    with op.batch_alter_table("quota_states", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("balance_told", sa.Boolean(), server_default=sa.false(), nullable=False)
        )


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
