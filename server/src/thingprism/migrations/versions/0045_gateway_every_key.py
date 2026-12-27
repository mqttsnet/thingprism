"""an application whose pool was dissolved does not get every key

Revision ID: 0045
Revises: 0044
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("gateway_apps") as batch_op:
        batch_op.add_column(sa.Column("every_key", sa.Boolean(), server_default=sa.false(), nullable=False))
    apps = sa.table("gateway_apps", sa.column("pool_id", sa.Uuid()), sa.column("every_key", sa.Boolean()))
    op.execute(apps.update().where(apps.c.pool_id.is_(None)).values(every_key=True))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
