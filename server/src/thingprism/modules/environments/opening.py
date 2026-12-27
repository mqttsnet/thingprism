"""From an account to a page that may be opened: the one place where that is decided.

A page opens only when its way out is what the user expects. The proxy is down, comes out in another
country, or has another address although the user wants to be asked: then nothing is sent to the
computer, and the reason is told. Where the user has switched one of these off, the page opens and still
goes through the proxy or nowhere.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints
from thingprism.integrations.environment import Applies, Engine, EnvironmentSettings, System, applies, choose
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.environments import PageSpec
from thingprism.runner.protocol import ProxySpec

from . import choosing, places
from .models import EnvironmentPlace

register_reasons(
    {
        "environment_ip_changed": "出口从 {before} 换成了 {after}，确认之后再打开",
        "environment_no_engine": "这台电脑上不能按这个账号的设置打开网页",
        "environment_no_device": "先选一台电脑：网页在那台电脑上打开",
    }
)
register_hints(
    {
        "environment_ip_changed": ("看看是不是你换的代理，没问题就点继续", None),
        "environment_no_engine": ("在这个账号的环境里换一种窗口", None),
    }
)
POSSIBLE: frozenset[Engine] = frozenset({"browser"})
"""``embedded`` joins when the desktop app can show pages itself."""


@dataclass(frozen=True, slots=True)
class Owner:
    """The account a page belongs to, as far as its environment has to know it."""

    workspace_id: uuid.UUID
    identity_id: uuid.UUID
    provider: str
    proxy_id: uuid.UUID | None


def system_of(device: Device) -> System:
    """From how the computer describes itself: ``macOS 27.3``, ``Windows 11``, ``Ubuntu 24.04`` …"""
    name = device.os.lower()
    return "macos" if name.startswith("macos") else "windows" if name.startswith("windows") else "linux"


def applies_on(engine: Engine | None, device: Device | None) -> Applies:
    return applies(engine, system_of(device)) if engine and device else Applies()


def engine_for(
    settings: EnvironmentSettings, device: Device, region: tuple[str | None, str | None]
) -> Engine | None:
    return choose(settings.engine, system_of(device), POSSIBLE, own_region=any(region))


# ---------------------------------------------------------------- where


def usable_device(
    session: Session, ctx: WorkspaceContext, owner: Owner, device_id: uuid.UUID | None
) -> Device:
    """The computer to open the account's pages on. Raises unless this member may use it and it is on."""
    device_id = device_id or places.device_of(session, owner.workspace_id, owner.identity_id)
    if device_id is None:
        raise Conflict.because(reason("environment_no_device"))
    device = devices.require_run(session, ctx, device_id)
    devices.require_online(session, device_id)
    return device


# ---------------------------------------------------------------- whether


def blocked(
    session: Session, owner: Owner, settings: EnvironmentSettings, place: EnvironmentPlace | None
) -> Reason | None:
    """Why no page of the account may open now."""
    if owner.proxy_id is None:
        return None
    why = proxies.blocked(session, owner.proxy_id)
    if why is not None:
        stops = {
            "proxy_down": settings.stop_when_proxy_down,
            "proxy_exit_moved": settings.stop_on_country_change,
        }
        if stops.get(why.code, True):
            return why
    now = proxies.exit_ip(session, owner.proxy_id)
    before = place.exit_ip if place is not None else None
    if settings.on_ip_change == "stop" and before and now and before != now:
        return reason("environment_ip_changed", before=before, after=now)
    return None


def page_spec(
    session: Session, box: SecretBox, owner: Owner, device: Device, url: str = "about:blank"
) -> PageSpec:
    """Everything the computer needs to open ``url`` for this account. Raises ``Conflict`` with the reason
    when it must not be opened."""
    settings = choosing.settings_of(session, owner.identity_id)
    place = places.noted(session, owner.workspace_id, device.id, owner.identity_id)
    why = blocked(session, owner, settings, place)
    if why is not None:
        raise Conflict.because(why)
    region = choosing.region(session, owner.identity_id, owner.proxy_id)
    if engine_for(settings, device, region) is None:
        raise Conflict.because(reason("environment_no_engine"))
    place.opened_at = utcnow()
    if owner.proxy_id is not None:
        place.exit_ip = proxies.exit_ip(session, owner.proxy_id) or place.exit_ip
    return PageSpec(
        identity_id=owner.identity_id,
        provider=owner.provider,
        url=url,
        settings=settings,
        timezone=region[0],
        locale=region[1],
        proxy=way_out(session, box, owner.proxy_id),
    )


def way_out(session: Session, box: SecretBox, proxy_id: uuid.UUID | None) -> ProxySpec | None:
    if proxy_id is None:
        return None
    found = proxies.way_out(session, box, proxy_id)
    return ProxySpec(
        kind=found.kind, host=found.host, port=found.port, username=found.username, password=found.password
    )


def accept_exit(session: Session, owner: Owner) -> None:
    """The user has seen the new address and goes on with it."""
    rows = select(EnvironmentPlace).where(EnvironmentPlace.identity_id == owner.identity_id)
    for place in session.scalars(rows):
        place.exit_ip = proxies.exit_ip(session, owner.proxy_id) if owner.proxy_id is not None else None
