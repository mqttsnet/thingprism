"""The gateway as other modules and its own API see it: who may connect, where, and with which key."""

from datetime import timedelta
from ipaddress import ip_address

from sqlalchemy import or_
from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.db import utcnow
from thingprism.core.live_rows import follow
from thingprism.core.schemas import Reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.activity import service as activity
from thingprism.modules.activity.schemas import ActivitySource
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext

from .apps import PREFIX, authenticate, check_place, key_of, scope_of, seen_by
from .callers import Caller, Refused
from .listener import GatewayListener, lan_address
from .models import GatewayApp, GatewayModel, GatewaySettings
from .origin import came_from
from .reasons import reason
from .running import REQUESTS
from .schemas import GatewayAddresses, GatewayOut, GatewaySettingsIn
from .telling import TELLING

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


RECENT = timedelta(minutes=10)
"""An application that has not asked for that long is not at work, and stands in the way."""

follow(
    GatewayApp,
    "gateway",
    permission="gateway.read",
    id=lambda _: None,  # members hear it as well, and have only their own applications
    quiet={"used_tokens", "used_month", "last_used_at"},
)
follow(GatewayModel, "gateway", permission="gateway.read")
follow(GatewaySettings, "gateway", permission="gateway.read", id=lambda _: None)


@activity.provide
def _at_work(session: Session, ctx: WorkspaceContext) -> list[ActivitySource]:
    """The applications that are working, or were a moment ago."""
    if Feature.GATEWAY not in ctx.features:
        return []
    asking = {now.app_id: now.account_id for now in REQUESTS.now(ctx.workspace_id)}
    hidden = accounts.hidden_from(session, ctx)
    rows = session.scalars(
        seen_by(ctx)
        .where(
            GatewayApp.revoked_at.is_(None),
            or_(GatewayApp.id.in_(asking), GatewayApp.last_used_at > utcnow() - RECENT),
        )
        .order_by(GatewayApp.created_at, GatewayApp.id)
    )
    return [
        ActivitySource(
            id=row.id,
            kind="app",
            name=row.name,
            tool=row.icon or None,
            account_id=used
            if (used := asking.get(row.id) or TELLING.account_of(row.id)) not in hidden
            else None,
            pool_id=row.pool_id,
            state="busy" if row.id in asking else "idle",
            minute=TELLING.minute(row.id),
        )
        for row in rows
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
