"""why a mail did not go out, with its code, so that it can be said in the reader's language

The sentences that are there are Chinese; they stay as the text of a reason without a known code.

Revision ID: 0034
Revises: 0033
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("outbound_mail") as batch_op:
        batch_op.add_column(sa.Column("error", sa.JSON(), nullable=True))
    mails = sa.table(
        "outbound_mail",
        sa.column("id", sa.Uuid()),
        sa.column("last_error", sa.String()),
        sa.column("error", sa.JSON()),
    )
    connection = op.get_bind()
    failed = sa.select(mails.c.id, mails.c.last_error).where(mails.c.last_error.is_not(None))
    for mail_id, text in connection.execute(failed).all():
        error = {"code": "mail_failed", "text": text, "params": {}}
        connection.execute(mails.update().where(mails.c.id == mail_id).values(error=error))
    with op.batch_alter_table("outbound_mail") as batch_op:
        batch_op.drop_column("last_error")


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
