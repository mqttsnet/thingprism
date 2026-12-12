"""ai: offer every model a service lists, and remember the list it last returned

Existing configurations keep offering exactly the models they chose (``all_models`` false).

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import thingprism.core.db

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = thingprism.core.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table("ai_providers") as batch:
        batch.add_column(sa.Column("all_models", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("catalog", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("catalog_at", TS, nullable=True))
        batch.add_column(sa.Column("catalog_error", sa.String(length=500), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("ai_providers") as batch:
        batch.drop_column("catalog_error")
        batch.drop_column("catalog_at")
        batch.drop_column("catalog")
        batch.drop_column("all_models")
