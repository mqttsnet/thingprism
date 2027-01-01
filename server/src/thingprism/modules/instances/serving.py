"""Windows that work with an API key or a pool of the gateway instead of a sign-in.

It is for one window alone: the address, the key and the model go into its start, and the settings of the
tool on that computer stay as they are (``providers.base.Service``). It is the same pair as for switching the
tool as a whole (``modules/devices/tools.py``), and the same rule: a key that is handed to a computer can be
read there, so only who looks after the keys takes one; the others take the gateway, where each window has a
key of its own that ends with it. Nobody is signed in to the vendor in such a window.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError, Conflict
from thingprism.integrations.providers.base import CliApiSwitch, OpenMode, ProviderKind
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.devices.service import Device
from thingprism.modules.gateway import service as gateway
from thingprism.modules.pools.service import Pool
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import AccountSpec, GatewayAt, ServiceSpec, ToolSpec

from .models import Instance, InstanceRun
from .owning import LOGIN
from .reasons import reason
from .schemas import Service, Via


@dataclass(frozen=True, slots=True)
class Used:
    """What a window is started with."""

    account: Account | None
    """None: the gateway chooses one for every request."""
    service: Service | None = None
    """None: somebody is signed in to the tool with the account."""

    @property
    def via(self) -> Via:
        return self.service.via if self.service is not None else "login"


def via_of(account: Account | None, pool: Pool | None) -> Via:
    if account is not None and account.kind == ProviderKind.API:
        return "key"
    return "gateway" if pool is not None and pool.use == "gateway" else "login"


def check(
    session: Session, ctx: WorkspaceContext, row: Instance, via: Via, account: Account | None
) -> CliApiSwitch | None:
    """Raises what stands in the way of a window like this. Whether the key works right now is asked at the
    start, as for an account."""
    if via == LOGIN:
        return None
    provider = registry.get(row.provider)
    tool = provider.descriptor.name if provider is not None else row.provider
    switcher = provider.cli.api_switch if provider is not None and provider.cli is not None else None
    if switcher is None or not switcher.in_window:
        raise Conflict.because(reason("window_service_unsupported", tool=tool))
    if row.open_mode != OpenMode.CLI.value:
        raise Conflict.because(reason("window_service_cli_only"))
    if switcher.needs_model and not row.model:
        raise AppError.because(reason("tool_switch_needs_model", tool=tool))
    if account is not None:
        accounts.require_manage(ctx)
        accounts.key_address(account, switcher.protocols, tool)
    else:
        gateway.require_connect(session, ctx)
    return switcher


def service_of(row: Instance, via: Via) -> Service | None:
    """As the window is set."""
    if via == LOGIN:
        return None
    pool_id = row.pool_id if via == "gateway" else None
    return Service(via=via, pool_id=pool_id, model=row.model, small_model=row.small_model)


def running_with(session: Session, row: Instance) -> Used | None:
    """What an open window was started with. None: nobody knows any more, its account was deleted."""
    run = session.get(InstanceRun, row.run_id) if row.run_id is not None else None
    service = Service.model_validate(run.service) if run is not None and run.service else None
    account = None
    if row.active_account_id is not None:
        account = accounts.get(session, row.workspace_id, row.active_account_id)
    if account is None and (service is None or service.via != "gateway"):
        return None
    return Used(account, service)


def there(session: Session, row: Instance) -> None:
    """Raises when its computer has a version that would open the tool signed out instead."""
    device = session.get(Device, row.device_id) if row.device_id is not None else None
    for tool in device.tools if device is not None else ():
        known = tool.get("provider") == row.provider and tool.get("mode") == OpenMode.CLI.value
        if device is not None and known and not tool.get("takes_service"):
            raise Conflict.because(reason("window_service_old_computer", name=device.label))


def spec(
    session: Session,
    box: SecretBox,
    row: Instance,
    used: Used,
    ctx: WorkspaceContext | None,
    *,
    again: bool,
) -> tuple[ToolSpec, ServiceSpec]:
    """What its computer needs. ``again``: with the key it has now, if it has one from this pool."""
    service, provider = used.service, registry.get(row.provider)
    switcher = provider.cli.api_switch if provider is not None and provider.cli is not None else None
    if service is None or provider is None or switcher is None:
        raise Conflict.because(reason("window_no_account"))
    there(session, row)
    tool = provider.descriptor.name
    model, small_model = service.model or "", service.small_model or ""
    if used.account is not None:
        protocol, address = accounts.key_address(used.account, switcher.protocols, tool)
        its = accounts.tool_spec(session, box, used.account.id)  # with its proxy, or why there is none
        about = its.account
        account = AccountSpec(
            id=about.id,
            provider=row.provider,
            timezone=about.timezone,
            locale=about.locale,
            cli_timezone=about.cli_timezone,
        )
        found = ServiceSpec(
            protocol=protocol,
            base_url=address,
            api_key=about.api_key or "",
            model=model,
            small_model=small_model,
        )
        return ToolSpec(account=account, proxy=its.proxy), found
    if service.pool_id is None:
        raise Conflict.because(reason("window_no_account"))
    key = gateway.window_key_again(session, box, row.id, service.pool_id) if again else ""
    only_there = gateway.only_there(session, row.workspace_id)
    if not key and ctx is not None:
        device = session.get(Device, row.device_id) if row.device_id is not None else None
        key, only_there = gateway.key_for_window(
            session,
            ctx,
            box,
            window_id=row.id,
            pool_id=service.pool_id,
            # Admins see it among the requests, and the name of the window is its owner's business.
            name=f"{tool} · {device.label}" if device is not None else tool,
        )
    protocol = switcher.protocols[0]
    at = GatewayAt(path=gateway.path_for(protocol), only_there=only_there)
    account = AccountSpec(id=service.pool_id, provider=row.provider)
    found = ServiceSpec(protocol=protocol, gateway=at, api_key=key, model=model, small_model=small_model)
    return ToolSpec(account=account), found


def opened(session: Session, window_id: uuid.UUID, run: InstanceRun) -> None:
    """It works with this now, so what it had before ends."""
    service = Service.model_validate(run.service) if run.service else None
    gateway.only_pool_of_window(session, window_id, service.pool_id if service is not None else None)


def opened_after_all(session: Session, window_id: uuid.UUID, run: InstanceRun) -> None:
    """Nobody waited for it any more, and there it is, with the key it was started with."""
    service = Service.model_validate(run.service) if run.service else None
    if service is not None and service.pool_id is not None:
        gateway.window_is_there(session, window_id, service.pool_id)


def ended(session: Session, window_id: uuid.UUID) -> None:
    """Closed, failed or gone with its computer: what it had to ask the gateway with is worth nothing from
    now on. The next start gets a new one."""
    gateway.only_pool_of_window(session, window_id, None)
