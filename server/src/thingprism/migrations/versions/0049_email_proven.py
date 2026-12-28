"""Whether the address of a user was proven here, before it signs anybody in from outside

Revision ID: 0049
Revises: 0048
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nobody's, at first: it was never written down. Whoever has linked Google or GitHub signs in as before,
    # everybody else links it once from inside.
    op.add_column("users", sa.Column("email_proven", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
