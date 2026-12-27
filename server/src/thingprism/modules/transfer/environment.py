"""The settings of an account's environment, for as long as they have no module of their own.

``modules.environments.service`` will have the same three functions; then this file goes. Until then an
environment is what the account itself keeps: its time zone and its language.
"""

import uuid
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountUpdate
from thingprism.modules.workspace.service import WorkspaceContext


class _Settings(BaseModel):
    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16)


def portable(session: Session, workspace_id: uuid.UUID, identity_id: uuid.UUID) -> dict[str, Any]:
    """Plain JSON without secrets and IDs."""
    row = accounts.get(session, workspace_id, identity_id)
    return {"version": 1, "timezone": row.timezone, "locale": row.locale}


def restore(session: Session, ctx: WorkspaceContext, identity_id: uuid.UUID, data: dict[str, Any]) -> None:
    """Untrusted input: what does not fit is left at its default."""
    try:
        wanted = _Settings.model_validate(data)
        change = AccountUpdate(timezone=wanted.timezone, locale=wanted.locale)
    except ValidationError:
        return
    row = accounts.get(session, ctx.workspace_id, identity_id)
    for login in accounts.logins(session, row):
        login.timezone, login.locale = change.timezone, change.locale


def seen(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID | None, identity_id: uuid.UUID | None
) -> dict[str, Any]:
    """Nobody has looked yet."""
    return {}
