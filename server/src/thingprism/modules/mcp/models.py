import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped
from thingprism.core.ids import uuid7


class AccessToken(Timestamped, Base):
    """A member's personal access token for one workspace, used by MCP clients. Only the token's
    digest is stored; it acts as the member, with their current role, limited to ``access``."""

    __tablename__ = "access_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    hint: Mapped[str] = mapped_column(String(24))
    access: Mapped[str] = mapped_column(String(16))
    """``read``, ``write`` or ``publish``: the riskiest kind of tool the token may call."""
    expires_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
