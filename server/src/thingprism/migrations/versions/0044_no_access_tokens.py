"""personal access tokens for MCP are gone: an application's key opens /mcp

Revision ID: 0044
Revises: 0043
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nobody loses one that still worked: 0025 has emptied the table, and no release since made new ones.
    op.drop_table("access_tokens")


def downgrade() -> None:
    raise NotImplementedError("ThingPrism migrations are forward-only; restore a backup instead.")
