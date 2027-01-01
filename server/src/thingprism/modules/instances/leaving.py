"""When somebody leaves a workspace, or is removed: their windows and conversations go with them."""

import contextlib
import uuid

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from thingprism.core.errors import Conflict
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace
from thingprism.runner.protocol import Kind

from . import actions, owning, serving, windows
from .models import Conversation, Instance


@workspace.on_member_removed
def member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Their windows go: those with an account of their own or with a key, and those on a computer of theirs.
    Asked before the accounts and the computers are taken care of. On their own computer nothing is closed."""
    theirs = select(Account.id).where(Account.workspace_id == workspace_id, Account.owner_id == user_id)
    computers = select(Device.id).where(Device.workspace_id == workspace_id, Device.owner_id == user_id)
    own = set(session.scalars(computers))
    with_a_key = or_(Instance.via != owning.LOGIN, Instance.active_via != owning.LOGIN)
    rows = session.scalars(
        select(Instance).where(
            Instance.workspace_id == workspace_id,
            or_(
                Instance.active_account_id.in_(theirs),
                Instance.account_id.in_(theirs),
                Instance.device_id.in_(own),
                and_(Instance.created_by == user_id, with_a_key),
            ),
        )
    ).all()
    for row in rows:
        if row.device_id is not None and row.device_id not in own:
            about = {"instance_id": str(row.id)}
            if row.state not in windows.AT_REST:
                devices.send(session, row.device_id, Kind.STOP, about, None)
            devices.send(session, row.device_id, Kind.FORGET_WINDOW, about, None)
            if row.temporary:
                devices.send(session, row.device_id, Kind.FORGET_FOLDER, about, None)
        session.delete(row)
    session.execute(
        delete(Conversation).where(
            Conversation.workspace_id == workspace_id,
            or_(Conversation.account_id.in_(theirs), Conversation.device_id.in_(own)),
        )
    )
    session.flush()


@devices.leaving.on_let_go
def computer_goes(session: Session, device: Device) -> None:
    """Nobody here can close what is open there any more."""
    for window_id in session.scalars(select(Instance.id).where(Instance.device_id == device.id)).all():
        serving.ended(session, window_id)


@workspace.on_only_watching
def only_watching(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """A viewer starts nothing, so what they have open on the workspace's computers is closed. The windows
    stay theirs, for the day they may work again."""
    _close_all_of(session, user_id, Instance.workspace_id == workspace_id)


@identity.on_disabled
def disabled(session: Session, user_id: uuid.UUID) -> None:
    """The same in every workspace: a window goes on without a sign-in here, and so would they."""
    _close_all_of(session, user_id)


def _close_all_of(session: Session, user_id: uuid.UUID, *more: ColumnElement[bool]) -> None:
    """On their own computers nothing is closed: what runs there is theirs."""
    rows = session.scalars(
        select(Instance)
        .join(Device, Device.id == Instance.device_id)
        .where(
            Instance.created_by == user_id,
            Instance.state.not_in(windows.AT_REST),
            or_(Device.owner_id.is_(None), Device.owner_id != user_id),
            *more,
        )
    ).all()
    for row in rows:
        with contextlib.suppress(Conflict):  # its computer is away, and closes nothing now
            actions.stop_row(session, row)
