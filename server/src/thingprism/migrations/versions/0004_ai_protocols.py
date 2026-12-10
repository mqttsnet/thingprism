"""ai: provider protocol (OpenAI or Anthropic) and the models offered in conversations

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("ai_providers") as batch:
        batch.add_column(sa.Column("protocol", sa.String(length=16), nullable=False, server_default="openai"))
        batch.add_column(sa.Column("models", sa.JSON(), nullable=False, server_default="[]"))
