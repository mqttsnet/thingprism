"""the workspace at the vendor a sign-in is for, and the resets of a quota a vendor has given

Revision ID: 0069
Revises: 0068
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0069"
down_revision: str | None = "0068"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("vendor_workspace", sa.String(length=120), nullable=True))
    with op.batch_alter_table("quota_states", schema=None) as batch_op:
        batch_op.add_column(sa.Column("resets", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
