"""Who may open no pages any more keeps none open: a member who leaves, is removed, or may only look, and
a user who was disabled."""

import uuid

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from thingprism.modules.accounts.service import Account
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace

from . import service
from .models import WebView


@workspace.on_member_removed
@workspace.on_only_watching
def no_more_here(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    _close(session, WebView.workspace_id == workspace_id, WebView.opened_by == user_id)


@identity.on_disabled
def no_more_anywhere(session: Session, user_id: uuid.UUID) -> None:
    _close(session, WebView.opened_by == user_id)


def _close(session: Session, *whose: ColumnElement[bool]) -> None:
    """Inside the app the way out ends with it; on a computer the window is closed. A computer of their own
    that is disconnected in the same step hears nothing of it: its relays end with the connection."""
    rows = session.execute(
        select(WebView, Account)
        .join(Account, Account.id == WebView.account_id)
        .where(*whose, WebView.state.in_(service.OPEN))
    ).all()
    for row, account in rows:
        service.act(session, account, row, "close")
    session.flush()
