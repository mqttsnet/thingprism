"""a colour for every account, to tell their lines and bars apart

Accounts that exist get the eight slots of the palette in turn, the oldest first.

Revision ID: 0027
Revises: 0026
"""

import itertools
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SLOTS = "12345678"


def upgrade() -> None:
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.add_column(sa.Column("color", sa.String(length=4), nullable=True))
    _give_colors()
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.alter_column("color", existing_type=sa.String(length=4), nullable=False)


def _give_colors() -> None:
    accounts = sa.table(
        "accounts",
        sa.column("workspace_id", sa.Uuid()),
        sa.column("identity_id", sa.Uuid()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("color", sa.String()),
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(accounts.c.workspace_id, accounts.c.identity_id)
        .group_by(accounts.c.workspace_id, accounts.c.identity_id)
        .order_by(accounts.c.workspace_id, sa.func.min(accounts.c.created_at))
    ).all()
    turns: dict[uuid.UUID, itertools.cycle[str]] = {}
    for workspace_id, identity_id in rows:
        color = next(turns.setdefault(workspace_id, itertools.cycle(SLOTS)))
        connection.execute(accounts.update().where(accounts.c.identity_id == identity_id).values(color=color))


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
