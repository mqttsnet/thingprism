"""Who may open no pages any more keeps none open: a member who leaves, is removed, or may only look."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.modules.accounts.service import Account
from thingprism.modules.workspace import service as workspace

from . import service
from .models import WebView


@workspace.on_member_removed
@workspace.on_only_watching
def close_all(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Inside the app the way out ends with it; on a computer of the workspace the window is closed. A
    computer of their own is disconnected in the same step, and its relays end with that."""
    rows = session.execute(
        select(WebView, Account)
        .join(Account, Account.id == WebView.account_id)
        .where(
            WebView.workspace_id == workspace_id,
            WebView.opened_by == user_id,
            WebView.state.in_(service.OPEN),
        )
    ).all()
    for row, account in rows:
        service.act(session, account, row, "close")
    session.flush()
