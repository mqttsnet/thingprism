"""A folder remembers its account: the one place where that is kept.

What is remembered is a suggestion for the next window, never a rule. It is given only to a member who
could open that window right now: an account that is gone, paused or used up is not suggested, and
nothing is told about computers and pools of others.
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.pools import service as pools
from thingprism.modules.workspace.service import WorkspaceContext

from . import paths
from .models import FolderAccount
from .schemas import FolderAccountOut

log = logging.getLogger("thingprism.folders")


def suggested(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, path: str, provider: str
) -> FolderAccountOut | None:
    """What this folder was opened with, if this member could open it so again."""
    row = _find(session, ctx, device_id, path, provider)
    if row is None or not _usable(session, ctx, row):
        return None
    return FolderAccountOut(account_id=row.account_id, pool_id=row.pool_id)


def remember(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    path: str,
    provider: str,
    *,
    account_id: uuid.UUID | None = None,
    pool_id: uuid.UUID | None = None,
) -> None:
    """Keep the choice for this folder; it takes the place of the one before."""
    device = devices.require_run(session, ctx, device_id)
    cleaned, key = _written(device, path)
    _keep(session, device, provider, cleaned, key, account_id, pool_id)


def remember_opened(
    session: Session,
    device_id: uuid.UUID,
    path: str,
    provider: str,
    *,
    account_id: uuid.UUID | None = None,
    pool_id: uuid.UUID | None = None,
) -> None:
    """``remember`` once a computer has opened the window and says where: nobody is asking at that moment,
    and whether the member may use that computer was decided when they opened it. A path that makes no
    sense is only noted, because the report it came with is about more than this."""
    device = session.get(devices.Device, device_id)
    if device is None:
        return
    try:
        cleaned, key = _written(device, path)
    except AppError:
        log.warning("computer %s opened a window in %r, which is no whole path", device_id, path)
        return
    _keep(session, device, provider, cleaned, key, account_id, pool_id)


def _keep(
    session: Session,
    device: devices.Device,
    provider: str,
    path: str,
    key: str,
    account_id: uuid.UUID | None,
    pool_id: uuid.UUID | None,
) -> None:
    if (account_id is None) == (pool_id is None):
        raise ValueError("a folder remembers one account or one pool")
    row = _row(session, device.id, provider, key)
    if row is None:
        row = FolderAccount(
            workspace_id=device.workspace_id,
            device_id=device.id,
            provider=provider,
            path=path,
            path_key=key,
            account_id=account_id,
            pool_id=pool_id,
        )
        try:
            with session.begin_nested():
                session.add(row)
        except IntegrityError:
            # Another window of the same folder was opened at the same moment: the later choice counts.
            row = _row(session, device.id, provider, key)
            if row is None:
                raise
    row.path, row.account_id, row.pool_id, row.updated_at = path, account_id, pool_id, utcnow()
    session.flush()


def forget(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, path: str, provider: str) -> None:
    row = _find(session, ctx, device_id, path, provider)
    if row is not None:
        session.delete(row)
        session.flush()


def _usable(session: Session, ctx: WorkspaceContext, row: FolderAccount) -> bool:
    try:
        if row.pool_id is not None:
            pools.require_use(session, ctx, row.pool_id)
            return True
        account = accounts.get(session, ctx.workspace_id, row.account_id) if row.account_id else None
    except AppError:
        return False
    return (
        account is not None
        # A sign-in stays on its computer: moved to another one, the account no longer opens here.
        and account.device_id in (None, row.device_id)
        and accounts.may_use(session, ctx, account) is None
        and accounts.usable(session, ctx.workspace_id, account.id) is None
    )


def _find(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, path: str, provider: str
) -> FolderAccount | None:
    """Raises unless this member may use the computer, so that nobody learns what others do on theirs."""
    device = devices.require_run(session, ctx, device_id)
    return _row(session, device.id, provider, _written(device, path)[1])


def _row(session: Session, device_id: uuid.UUID, provider: str, key: str) -> FolderAccount | None:
    return session.scalar(
        select(FolderAccount).where(
            FolderAccount.device_id == device_id,
            FolderAccount.provider == provider,
            FolderAccount.path_key == key,
        )
    )


def _written(device: devices.Device, path: str) -> tuple[str, str]:
    """The folder as that computer writes and compares it."""
    windows = paths.is_windows(device.os)
    cleaned = paths.clean(path, windows=windows)
    if cleaned is None:
        raise AppError("请填写完整的文件夹路径", code="folder_not_absolute")
    return cleaned, paths.key(cleaned, windows=windows)
