"""The list of windows: reading it, setting windows up, changing and deleting them."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, Forbidden, NotFound
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.notifications import service as notifications
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import owning, serving, showing, starting
from .models import Instance
from .reasons import reason
from .schemas import InstanceCreate, InstanceOut, InstanceUpdate, Via

AT_REST = owning.AT_REST
NULLABLE = ("account_id", "pool_id", "proxy_id", "terminal", "model", "small_model")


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
    goes, owners = showing.until(session, visible), owning.owners_of(session, visible)
    return [
        showing.out(
            row, known, usable, now, goes.get(row.id), theirs=owners[row.id] not in (None, ctx.user.id)
        )
        for row in visible
    ]


def get(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> Instance:
    row = session.get(Instance, instance_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        raise InstanceNotFound("这个窗口不存在")
    if row.device_id is not None and row.device_id not in devices.usable_by(session, ctx):
        raise InstanceNotFound("这个窗口不存在")
    return row


def mine(
    session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID, *, to_close: bool = False
) -> Instance:
    """The window, unless this member may not do anything with it.

    Everything that is done with a window goes through here. On a computer that several people use, a window
    that runs with somebody's own account is theirs: whoever could type into it would work with that
    person's subscription and read what they do. ``to_close``: who looks after the computer may still close
    it, or it could never be switched off, also on the server's own computer, where they start nothing."""
    row = get(session, ctx, instance_id)
    if owning.owner_of(session, row) not in (None, ctx.user.id):
        if not to_close or row.device_id not in devices.usable_by(session, ctx):
            raise Forbidden.because(reason("window_private"))
        workspace.require(ctx, "devices.manage")
        return row
    if row.device_id is not None:
        devices.require_run(session, ctx, row.device_id)
    return row


def read(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> InstanceOut:
    row = get(session, ctx, instance_id)
    known, usable = _devices(session, ctx.workspace_id), devices.usable_by(session, ctx)
    theirs = owning.owner_of(session, row) not in (None, ctx.user.id)
    return showing.out(row, known, usable, utcnow(), showing.until(session, [row]).get(row.id), theirs=theirs)


def create(session: Session, ctx: WorkspaceContext, data: InstanceCreate) -> Instance:
    provider = registry.get(data.provider)
    if provider is None or data.open_mode not in provider.open_modes:
        raise NotFound.because(reason("mode_not_supported", tool=starting.tool_name(data.provider)))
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
    via = check_binding(session, ctx, row.provider, row.account_id, row.pool_id, row.proxy_id)
    _set_via(session, ctx, row, via)
    starting.check_args(session, ctx, row.provider, row.device_id, row.args)
    if row.copy_from is not None:
        copied = get(session, ctx, row.copy_from)
        if copied.provider != row.provider or copied.device_id != row.device_id:
            raise Conflict("只能复制同一台电脑上同一个工具的窗口", code="copy_other_tool")
    if devices.hold(session, device_id) is None or not accounts.hold(session, row.account_id):
        raise Conflict.because(reason("changed_meanwhile"))
    session.add(row)
    session.flush()
    record(session, ctx, "instance.created", row)
    return row


def _usual_device(session: Session, ctx: WorkspaceContext, data: InstanceCreate) -> uuid.UUID | None:
    """Where the account is signed in; for a pool or a key, where this member usually works."""
    if data.account_id is not None:
        account = accounts.get(session, ctx, data.account_id)
        if account.device_id is not None:
            return account.device_id
    usual = devices.usual(session, ctx)
    return usual.id if usual is not None else None


def check_binding(
    session: Session,
    ctx: WorkspaceContext,
    provider: str,
    account_id: uuid.UUID | None,
    pool_id: uuid.UUID | None,
    proxy_id: uuid.UUID | None,
) -> Via:
    """The binding fits the tool, and the member may use it. Whether it works right now is asked at the
    start: a window may be set up while its account rests. Returns what kind it is.

    Takes the ids and not the row: looking them up writes a changed row to the database first, and an id
    that does not exist would fail there instead of being named here."""
    if proxy_id is not None:
        proxies.visible(session, ctx, proxy_id)
    if pool_id is not None:
        pool = pools.require_use(session, ctx, pool_id)
        if pool.use == "gateway":
            return "gateway"
        if pool.provider != provider:
            raise Conflict("这个号池里不是这个工具的账号", code="pool_other_tool")
    elif account_id is not None:
        account = accounts.get(session, ctx, account_id)
        if serving.via_of(account, None) == "key" and account.provider != provider:
            return "key"
        if account.provider != provider:
            raise Conflict.because(reason("window_wrong_tool", tool=starting.tool_name(provider)))
        if (why := accounts.may_use(session, ctx, account)) is not None:
            raise Conflict.because(why)
    return "login"


def _set_via(session: Session, ctx: WorkspaceContext, row: Instance, via: Via) -> None:
    """What the window is set to, now that its other fields are. Only with a key or the gateway is a model
    chosen here; an account of the tool has its models in the tool itself."""
    row.via = via
    if via == "login":
        row.model = row.small_model = None
        return
    row.model, row.small_model = row.model or None, row.small_model or None
    account = accounts.get(session, ctx, row.account_id) if row.account_id is not None else None
    serving.check(session, ctx, row, via, account)
    # They all share one directory without a sign-in, and a folder remembers accounts only.
    row.share, row.remember, row.space, row.copy_from = True, False, "new", None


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
            raise NotFound.because(reason("mode_not_supported", tool=starting.tool_name(row.provider)))
        given["open_mode"] = data.open_mode.value
    changed = {name: value for name, value in given.items() if value is not None or name in NULLABLE}
    after = {name: changed.get(name, getattr(row, name)) for name in ("account_id", "pool_id", "proxy_id")}
    if after["proxy_id"] == row.proxy_id:
        after["proxy_id"] = None  # it may stay when something else is changed; a start asks again
    via = check_binding(session, ctx, row.provider, **after)
    if "proxy_id" in changed:  # somebody has said it, also when it is the account's
        row.proxy_gone = False
    if "args" in changed:
        starting.check_args(session, ctx, row.provider, row.device_id, changed["args"] or "")
    for name, value in changed.items():
        setattr(row, name, value)
    _set_via(session, ctx, row, via)
    row.updated_at = utcnow()
    session.flush()
    record(session, ctx, "instance.updated", row)


def duplicate(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> Instance:
    """The same settings once more. Not the original space: that can be open once only."""
    row = mine(session, ctx, instance_id)
    if row.account_id is None and row.pool_id is None:  # its account was deleted
        raise Conflict.because(reason("window_no_account"))
    if row.proxy_gone:  # the copy would take the account's way without a word
        raise Conflict.because(reason("window_proxy_gone"))
    data = InstanceCreate.model_validate(
        {
            "name": f"{row.name[:76]} 2",
            "space": "new" if row.space == "original" else row.space,
            "start": False,
            **{
                name: getattr(row, name)
                for name in (
                    "provider", "device_id", "account_id", "pool_id", "temporary", "open_mode",
                    "copy_from", "proxy_id", "args", "terminal", "share", "model", "small_model",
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
    notifications.settle_about(session, ctx.workspace_id, row.id)
    session.delete(row)
    session.flush()


def record(session: Session, ctx: WorkspaceContext, action: str, row: Instance) -> None:
    """The records are read by whoever looks after the workspace: of a window with somebody's own account
    they say that it was used and with which tool, not its name or the account."""
    private = owning.owner_of(session, row) is not None
    audit.record(
        session,
        ctx,
        action,
        target_type="instance",
        target_id=row.id,
        target_label=starting.tool_name(row.provider) if private else row.name,
        account_id=None if private else row.active_account_id or row.account_id,
        details={"provider": row.provider},
    )


def last_words(session: Session, ctx: WorkspaceContext, instance_id: uuid.UUID) -> str | None:
    """Why it did not open, in the program's own words. The computer has them in memory for a few minutes;
    they pass through here and are written down nowhere."""
    row = mine(session, ctx, instance_id)
    if row.state != "failed" or row.device_id is None:
        return None
    text = devices.ask(session, row.device_id, Kind.LAST_WORDS, {"instance_id": str(row.id)}).get("text")
    return str(text) if text else None


@proxies.on_move
def _proxy_goes(
    session: Session, ctx: WorkspaceContext, from_id: uuid.UUID, to_id: uuid.UUID | None, _pause: bool
) -> None:
    """Windows with this proxy of their own get the one that takes its place. Without any they stand still:
    what was said for the accounts, such as going direct, was not said for them."""
    rows = session.scalars(
        select(Instance).where(Instance.workspace_id == ctx.workspace_id, Instance.proxy_id == from_id)
    ).all()
    for row in rows:
        row.proxy_id, row.proxy_gone = to_id, to_id is None
    session.flush()
