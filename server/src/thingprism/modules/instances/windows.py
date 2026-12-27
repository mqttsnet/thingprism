"""The list of windows: reading it, setting windows up, changing and deleting them."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, NotFound
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import showing, starting
from .models import Instance
from .reasons import reason
from .schemas import InstanceCreate, InstanceOut, InstanceUpdate

AT_REST = ("stopped", "failed")
NULLABLE = ("account_id", "pool_id", "proxy_id", "terminal")


class InstanceNotFound(NotFound):
    code = "instance_gone"


def _devices(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, Device]:
    return {d.id: d for d in session.scalars(select(Device).where(Device.workspace_id == workspace_id))}


def listing(session: Session, ctx: WorkspaceContext) -> list[InstanceOut]:
    """The windows on computers this member may use. Of other people's computers nothing is told."""
    known, usable, now = _devices(session, ctx.workspace_id), devices.usable_by(session, ctx), utcnow()
    rows = session.scalars(
        select(Instance).where(Instance.workspace_id == ctx.workspace_id).order_by(Instance.created_at)
    )
    visible = [row for row in rows if row.device_id is None or row.device_id in usable]
    goes = showing.until(session, visible)
    return [showing.out(row, known, usable, now, goes.get(row.id)) for row in visible]


def get(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> Instance:
    row = session.get(Instance, instance_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        raise InstanceNotFound("这个窗口不存在")
    if row.device_id is not None and row.device_id not in devices.usable_by(session, ctx):
        raise InstanceNotFound("这个窗口不存在")
    return row


def mine(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> Instance:
    """The window, unless this member may not do anything with it."""
    row = get(session, ctx, instance_id)
    if row.device_id is not None:
        devices.require_run(session, ctx, row.device_id)
    return row


def read(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> InstanceOut:
    row = get(session, ctx, instance_id)
    known, usable = _devices(session, ctx.workspace_id), devices.usable_by(session, ctx)
    return showing.out(row, known, usable, utcnow(), showing.until(session, [row]).get(row.id))


def create(session: Session, ctx: WorkspaceContext, data: InstanceCreate) -> Instance:
    provider = registry.get(data.provider)
    if provider is None or data.open_mode not in provider.open_modes:
        raise NotFound("这个工具不能这样打开", code="tool_unknown")
    device_id = data.device_id or _usual_device(session, ctx, data)
    if device_id is None:
        raise Conflict.because(reason("window_no_device"))
    devices.require_run(session, ctx, device_id)
    row = Instance(
        workspace_id=ctx.workspace_id,
        device_id=device_id,
        created_by=ctx.user.id,
        open_mode=data.open_mode.value,
        **data.model_dump(exclude={"start", "device_id", "open_mode"}),
    )
    check_binding(session, ctx, row.provider, row.account_id, row.pool_id, row.proxy_id)
    if row.copy_from is not None:
        copied = get(session, ctx, row.copy_from)
        if copied.provider != row.provider or copied.device_id != row.device_id:
            raise Conflict("只能复制同一台电脑上同一个工具的窗口", code="copy_other_tool")
    session.add(row)
    session.flush()
    record(session, ctx, "instance.created", row)
    return row


def _usual_device(session: Session, ctx: WorkspaceContext, data: InstanceCreate) -> uuid.UUID | None:
    """Where the account is signed in; for a pool or a key, the server's own computer."""
    if data.account_id is not None:
        account = accounts.get(session, ctx.workspace_id, data.account_id)
        if account.device_id is not None:
            return account.device_id
    local = devices.local(session, ctx.workspace_id)
    return local.id if local is not None else None


def check_binding(
    session: Session,
    ctx: WorkspaceContext,
    provider: str,
    account_id: uuid.UUID | None,
    pool_id: uuid.UUID | None,
    proxy_id: uuid.UUID | None,
) -> None:
    """The binding fits the tool, and the member may use it. Whether it works right now is asked at the
    start: a window may be set up while its account rests.

    Takes the ids and not the row: looking them up writes a changed row to the database first, and an id
    that does not exist would fail there instead of being named here."""
    if proxy_id is not None:
        proxies.get(session, ctx.workspace_id, proxy_id)
    if pool_id is not None:
        pool = pools.require_use(session, ctx, pool_id)
        if pool.use != "launch" or pool.provider != provider:
            raise Conflict("这个号池里不是这个工具的账号", code="pool_other_tool")
    elif account_id is not None:
        account = accounts.get(session, ctx.workspace_id, account_id)
        if account.provider != provider:
            raise Conflict.because(reason("window_wrong_tool", tool=starting.tool_name(provider)))
        if (why := accounts.may_use(session, ctx, account)) is not None:
            raise Conflict.because(why)


def change(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID, data: InstanceUpdate) -> None:
    row = mine(session, ctx, instance_id)
    given = data.model_dump(exclude_unset=True, mode="python")
    if given.get("account_id") is not None:
        given["pool_id"] = None
    elif given.get("pool_id") is not None:
        given["account_id"] = None
    else:
        given.pop("account_id", None)
        given.pop("pool_id", None)
    if row.temporary and data.working_dir is not None:
        raise Conflict.because(reason("window_is_temporary"))
    if data.open_mode is not None:
        provider = registry.get(row.provider)
        if provider is None or data.open_mode not in provider.open_modes:
            raise NotFound("这个工具不能这样打开", code="tool_unknown")
        given["open_mode"] = data.open_mode.value
    changed = {name: value for name, value in given.items() if value is not None or name in NULLABLE}
    after = {name: changed.get(name, getattr(row, name)) for name in ("account_id", "pool_id", "proxy_id")}
    check_binding(session, ctx, row.provider, **after)
    for name, value in changed.items():
        setattr(row, name, value)
    row.updated_at = utcnow()
    session.flush()
    record(session, ctx, "instance.updated", row)


def duplicate(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> Instance:
    """The same settings once more. Not the original space: that can be open once only."""
    row = mine(session, ctx, instance_id)
    data = InstanceCreate.model_validate(
        {
            "name": f"{row.name[:76]} 2",
            "space": "new" if row.space == "original" else row.space,
            "start": False,
            **{
                name: getattr(row, name)
                for name in (
                    "provider", "device_id", "account_id", "pool_id", "temporary", "open_mode",
                    "copy_from", "proxy_id", "args", "terminal", "share",
                )
            },
            "working_dir": "" if row.temporary else row.working_dir,
        }
    )  # fmt: skip
    return create(session, ctx, data)


def delete(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> None:
    row = mine(session, ctx, instance_id)
    if row.state not in AT_REST:
        raise Conflict.because(reason("window_is_open"))
    if row.device_id is not None:
        devices.send(session, row.device_id, Kind.FORGET_WINDOW, {"instance_id": str(row.id)}, None)
        if row.temporary:
            devices.send(session, row.device_id, Kind.FORGET_FOLDER, {"instance_id": str(row.id)}, None)
    record(session, ctx, "instance.deleted", row)
    session.delete(row)
    session.flush()


def record(session: Session, ctx: WorkspaceContext, action: str, row: Instance) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="instance",
        target_id=row.id,
        target_label=row.name,
        account_id=row.active_account_id or row.account_id,
        details={"provider": row.provider},
    )
