"""The gateway as other modules and its own API see it: who may connect, where, and with which key."""

from ipaddress import ip_address

from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.schemas import Reason
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from .apps import PREFIX, Caller, Refused, authenticate, check_place, key_of, scope_of
from .listener import GatewayListener, lan_address
from .models import GatewaySettings
from .origin import came_from
from .reasons import reason
from .schemas import GatewayAddresses, GatewayOut, GatewaySettingsIn

__all__ = [
    "PREFIX",
    "Caller",
    "Refused",
    "authenticate",
    "came_from",
    "check_place",
    "key_of",
    "read_settings",
    "save_settings",
]


def read_settings(
    session: Session, ctx: WorkspaceContext, settings: Settings, listener: GatewayListener
) -> GatewayOut:
    enabled, scope = scope_of(session, ctx.workspace_id)
    open_already = not _loopback(settings.host)
    here = lan_address() if scope == "lan" else None
    port = settings.port if open_already else listener.port
    lan = f"http://{here}:{port}" if here and settings.deployment != "docker" else None
    problem = _problem(scope, settings, listener, open_already) if enabled else None
    return GatewayOut(
        enabled=enabled,
        scope=scope,
        running=enabled and problem is None,
        addresses=GatewayAddresses(
            local=f"http://127.0.0.1:{settings.port}", lan=lan, server=settings.public_url
        ),
        problem=problem,
    )


def _problem(scope: str, settings: Settings, listener: GatewayListener, open_already: bool) -> Reason | None:
    if scope == "server" and not settings.public_url:
        return reason("gateway_no_public_url")
    if scope == "lan" and not open_already and not listener.running:
        return reason("gateway_port_busy", port=listener.port)
    return None


def _loopback(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def save_settings(session: Session, ctx: WorkspaceContext, data: GatewaySettingsIn) -> None:
    row = session.get(GatewaySettings, ctx.workspace_id)
    if row is None:
        row = GatewaySettings(workspace_id=ctx.workspace_id)
        session.add(row)
    row.enabled, row.scope = data.enabled, data.scope
    audit.record(session, ctx, "gateway.settings_changed", details=data.model_dump())
    session.flush()
