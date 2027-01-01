"""Turning a window into what its computer needs to open it."""

import uuid
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import Conflict, Forbidden
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import LaunchSpec, ProxySpec
from thingprism.runner.terminals import OURS as OUR_TERMINAL

from . import serving
from .models import Instance
from .owning import LOGIN
from .reasons import reason
from .serving import Used


def choose(session: Session, ctx: WorkspaceContext, row: Instance, now: datetime) -> Used:
    """What to start with, as the window is set. Raises with the reason when it does not work now."""
    if row.via == LOGIN:
        return Used(choose_account(session, ctx, row, now))
    service = serving.service_of(row, row.via)  # type: ignore[arg-type]
    if row.via == "gateway" and row.pool_id is not None:
        pools.require_use(session, ctx, row.pool_id)
        serving.check(session, ctx, row, "gateway", None)
        return Used(None, service)
    if row.via != "key" or row.account_id is None:
        raise Conflict.because(reason("window_no_account"))
    account = accounts.get(session, ctx, row.account_id)
    serving.check(session, ctx, row, "key", account)
    if (why := accounts.usable(session, row.workspace_id, account.id)) is not None:
        raise Conflict.because(why)
    return Used(account, service)


def choose_account(session: Session, ctx: WorkspaceContext | None, row: Instance, now: datetime) -> Account:
    """The account to start with: the bound one, or the pool's next. Raises ``Conflict`` with the reason
    when there is none that works."""
    if row.pool_id is not None:
        if ctx is not None:
            pools.require_use(session, ctx, row.pool_id)
        here = session.scalars(
            select(Account.id).where(
                Account.workspace_id == row.workspace_id,
                Account.provider == row.provider,
                or_(Account.device_id == row.device_id, Account.device_id.is_(None)),
            )
        )
        choice = pools.pick(session, row.workspace_id, row.pool_id, now, only=set(here))
        if choice.account_id is None:
            raise Conflict.because(choice.reason)
        return accounts.get(session, row.workspace_id, choice.account_id)
    if row.account_id is None:
        raise Conflict.because(reason("window_no_account"))
    return check_account(session, ctx, row, row.account_id)


def check_account(
    session: Session, ctx: WorkspaceContext | None, row: Instance, account_id: uuid.UUID
) -> Account:
    """The account, unless it cannot be used in this window by this member."""
    return check_account_on(session, ctx or row.workspace_id, row.provider, row.device_id, account_id)


def check_account_on(
    session: Session,
    asker: WorkspaceContext | uuid.UUID,
    provider: str,
    device_id: uuid.UUID | None,
    account_id: uuid.UUID,
) -> Account:
    """The same for a window there is not yet."""
    ctx = None if isinstance(asker, uuid.UUID) else asker
    workspace_id = asker if isinstance(asker, uuid.UUID) else asker.workspace_id
    account = accounts.get(session, asker, account_id)
    if account.provider != provider:
        raise Conflict.because(reason("window_wrong_tool", tool=tool_name(provider)))
    if ctx is not None and (why := accounts.may_use(session, ctx, account)) is not None:
        raise Conflict.because(why)
    if account.device_id is not None and account.device_id != device_id:
        raise Conflict.because(reason("account_elsewhere", name=account.name))
    if (why := accounts.usable(session, workspace_id, account.id)) is not None:
        raise Conflict.because(why)
    return account


def spec(
    session: Session,
    box: SecretBox,
    row: Instance,
    used: Used,
    run_id: uuid.UUID,
    *,
    ctx: WorkspaceContext | None = None,
    person: uuid.UUID | None = None,
    resume: str | None = None,
    again: bool = False,
) -> LaunchSpec:
    """``person``: who starts it. A proxy of the window's own has to be shared with them still. ``again``: the
    window is open, and keeps the key it has from the gateway."""
    service = None
    if used.service is not None:
        tool, service = serving.spec(session, box, row, used, ctx, again=again)
    elif used.account is not None:
        tool = accounts.tool_spec(session, box, used.account.id)
    else:
        raise Conflict.because(reason("window_no_account"))
    proxy = tool.proxy
    if row.proxy_gone:
        raise Conflict.because(reason("window_proxy_gone"))
    if row.proxy_id is not None:  # the window's own proxy goes before the account's
        uses = [(person, row.proxy_id)] if person is not None else []
        for why in proxies.withheld(session, row.workspace_id, uses).values():
            raise Conflict.because(why)
        found = proxies.endpoint(session, box, row.proxy_id)
        proxy = ProxySpec(
            kind=found.kind,
            host=found.host,
            port=found.port,
            username=found.username,
            password=found.password,
        )
    copied = session.get(Instance, row.copy_from) if row.copy_from is not None else None
    return LaunchSpec(
        account=tool.account,
        proxy=proxy,
        instance_id=row.id,
        run_id=run_id,
        name=row.name,
        open_mode=row.open_mode,  # type: ignore[arg-type]
        space=row.space,  # type: ignore[arg-type]
        copy_from=f"{copied.id}/{copied.active_account_id or ''}" if copied is not None else None,
        working_dir="" if row.temporary else row.working_dir,
        temporary=row.temporary,
        args=row.args,
        terminal=row.terminal or _usual_terminal(session, row),
        share=row.share,
        resume=resume,
        service=service,
    )


def _usual_terminal(session: Session, row: Instance) -> str | None:
    """Nobody sits in front of another computer, so a window there opens in ThingPrism. None: the first
    terminal of the computer, as where it has told which ones it has and ours is not among them (Windows)."""
    device = session.get(Device, row.device_id) if row.device_id is not None else None
    if device is None or device.kind == "embedded":
        return None
    told = {terminal.get("id") for terminal in device.terminals}
    return OUR_TERMINAL.id if not told or OUR_TERMINAL.id in told else None


def check_args(
    session: Session, ctx: WorkspaceContext, provider_id: str, device_id: uuid.UUID | None, args: str
) -> None:
    """Only the owner of a computer starts a tool so that it goes on with an earlier conversation: with
    ``--continue`` it takes the last one of the folder, whoever led it. This keeps people from getting into
    somebody else's by accident. It is no wall: who may start programs on a computer can read its files."""
    provider = registry.get(provider_id)
    if provider is None or not provider.opens_earlier or not args:
        return
    device = session.get(Device, device_id) if device_id is not None else None
    if device is not None and devices.belongs_to(device, ctx.user):
        return
    for word in args.split():
        name = word.strip("\"'").partition("=")[0]
        if name[:1] == "-" != name[1:2]:
            name = name[:2]  # a short one may have its value right behind it
        if name in provider.opens_earlier:
            raise Forbidden.because(reason("args_open_earlier", argument=name))


def tool_name(provider_id: str) -> str:
    provider = registry.get(provider_id)
    return provider.descriptor.name if provider is not None else provider_id
