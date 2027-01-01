"""What other modules may use of the windows, and what the windows offer to the pools."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.errors import NotFound
from thingprism.core.schemas import Reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.pools import service as pools
from thingprism.modules.pools.service import ActiveUse

from . import counting, history, moving, results, telling, temporary, windows
from . import leaving as leaving  # hears when a member goes
from .actions import OPEN, configure, focus, start, stop, stop_all, stop_row, switch, switch_row, verify
from .here import Here
from .models import Instance, InstanceRun
from .schemas import Switching

__all__ = [
    "configure",
    "counting",
    "focus",
    "history",
    "moving",
    "results",
    "start",
    "stop",
    "stop_all",
    "switch",
    "telling",
    "temporary",
    "touch_accounts",
    "verify",
    "windows",
]


class _Windows:
    """``pools.ports.Windows``: which windows run with which account, and moving them."""

    def active(self, session: Session, workspace_id: uuid.UUID) -> list[ActiveUse]:
        rows = session.execute(
            select(Instance, InstanceRun.started_at)
            .outerjoin(InstanceRun, InstanceRun.id == Instance.run_id)
            .where(
                Instance.workspace_id == workspace_id,
                Instance.state.in_(OPEN),
                Instance.active_account_id.is_not(None),
            )
        ).all()
        found: list[ActiveUse] = []
        online = devices.online_among(
            session, {row.device_id for row, _ in rows if row.device_id is not None}
        )
        for row, since in rows:
            if row.active_account_id is None or row.device_id is None:
                continue
            if row.device_id not in online:
                continue  # what it does now nobody knows, and it could not be moved
            found.append(
                ActiveUse(
                    instance_id=row.id,
                    name=row.name,
                    pool_id=row.pool_id,
                    account_id=row.active_account_id,
                    since=since or row.started_at or row.created_at,
                    conversation_id=row.conversation_id,
                )
            )
        return found

    def switch(
        self,
        session: Session,
        workspace_id: uuid.UUID,
        instance_id: uuid.UUID,
        account_id: uuid.UUID,
        reason: Reason,
        automatic: bool,
    ) -> None:
        row = self._get(session, workspace_id, instance_id)
        plan = Switching(account_id=account_id, pool_id=row.pool_id, reason=reason, automatic=automatic)
        switch_row(session, row, plan, keep=True, ctx=None)

    def stop(self, session: Session, workspace_id: uuid.UUID, instance_id: uuid.UUID, reason: Reason) -> None:
        stop_row(session, self._get(session, workspace_id, instance_id))

    @staticmethod
    def _get(session: Session, workspace_id: uuid.UUID, instance_id: uuid.UUID) -> Instance:
        row = session.get(Instance, instance_id)
        if row is None or row.workspace_id != workspace_id:
            raise NotFound("这个窗口不存在", code="instance_gone")
        return row


pools.connect_users(_Windows())
devices.connect_windows(Here())


def touch_accounts(session: Session, now: datetime) -> list[uuid.UUID]:
    """Say of every account with an open window that it is in use. Returns the workspaces that have any."""
    rows = session.execute(
        select(Instance.workspace_id, Instance.active_account_id, Instance.device_id)
        .where(Instance.state.in_(OPEN), Instance.active_account_id.is_not(None))
        .distinct()
    ).all()
    found: set[uuid.UUID] = set()
    for workspace_id, account_id, device_id in rows:
        if device_id is not None and account_id is not None and devices.online(session, device_id):
            accounts.touch(session, account_id, now)
            found.add(workspace_id)
    return sorted(found)
