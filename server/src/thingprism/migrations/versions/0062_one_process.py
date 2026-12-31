"""one process serves an installation, and exporting accounts stays with the owners

What several servers on one database would have told each other is written down no more: requests that are
being answered, live events and counts of tries. And a custom role that holds the right to export accounts
with their keys loses it.

Revision ID: 0062
Revises: 0061
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXPORT = "accounts.export"


def upgrade() -> None:
    for name in ("gateway_in_flight", "live_events", "rate_limit_hits"):
        op.drop_table(name)
    roles = sa.table("custom_roles", sa.column("id", sa.Uuid()), sa.column("permissions", sa.JSON()))
    connection = op.get_bind()
    for role_id, held in connection.execute(sa.select(roles.c.id, roles.c.permissions)).all():
        if EXPORT in held:
            # With nothing left it holds nothing: whoever has it may do nothing until an owner decides.
            left = [key for key in held if key != EXPORT]
            connection.execute(roles.update().where(roles.c.id == role_id).values(permissions=left))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
