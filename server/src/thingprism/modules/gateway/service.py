"""The gateway as other modules and its own API see it: who may connect, where, and with which key."""

import uuid
from collections.abc import Sequence
from datetime import timedelta
from ipaddress import ip_address

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import get_or_add, utcnow
from thingprism.core.errors import Conflict, Forbidden
from thingprism.core.live_rows import follow
from thingprism.core.schemas import Reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountModels
from thingprism.modules.activity import service as activity
from thingprism.modules.activity.schemas import ActivitySource
from thingprism.modules.audit import service as audit
from thingprism.modules.pools import service as pools
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext

from . import apps, catalog
from .apps import key_of, only_pool_of_window, scope_of, seen_by, window_is_there, window_key_again
from .callers import Caller, Refused
from .listener import GatewayListener, lan_address
from .models import GatewayApp, GatewayModel, GatewaySettings
from .origin import came_from
from .reading import read_json
from .reasons import reason
from .running import REQUESTS
from .schemas import GatewayAddresses, GatewayAppIn, GatewayOut, GatewaySettingsIn
from .telling import TELLING

__all__ = [
    "Caller",
    "Refused",
    "came_from",
    "key_for_window",
    "key_of",
    "only_pool_of_window",
    "only_there",
    "path_for",
    "provision_cli_key",
    "read_json",
    "read_settings",
    "require_connect",
    "retire_cli_key",
    "save_settings",
    "window_is_there",
    "window_key_again",
]


class _Models:
    def known(self, session: Session, account_id: uuid.UUID) -> AccountModels:
        return catalog.known(session, account_id)

    def typed(self, session: Session, account: accounts.Account, before: Sequence[str]) -> list[str]:
        return catalog.typed(session, account, before)

    def type_in(self, session: Session, account: accounts.Account, names: list[str]) -> None:
        catalog.type_in(session, account, names)


accounts.connect_models(_Models())

RECENT = timedelta(minutes=10)
"""An application that has not asked for that long is not at work, and stands in the way."""

follow(
    GatewayApp,
    "gateway",
    permission="gateway.read",
    id=lambda _: None,  # members hear it as well, and have only their own applications
    quiet={"used_tokens", "used_month", "used_tokens_today", "used_day", "last_used_at"},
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
            GatewayApp.window_id.is_(None),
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
    row = get_or_add(session, GatewaySettings, ctx.workspace_id)
    row.enabled, row.scope = data.enabled, data.scope
    audit.record(session, ctx, "gateway.settings_changed", details=data.model_dump())
    session.flush()


def provision_cli_key(
    session: Session,
    ctx: WorkspaceContext,
    *,
    tool_name: str,
    computer: str,
    pool_id: uuid.UUID | None,
) -> tuple[str, str, bool]:
    """A key of its own for one tool on one computer: ``(name of the app, key, only_there)``. Switching
    again gives the same app a new key; ``only_there``: the gateway answers the server's computer only."""
    here_only = require_connect(session, ctx)
    if pool_id is not None:
        pools.get(session, ctx.workspace_id, pool_id)
    app_name, existing = _cli_app(session, ctx, tool_name, computer)
    if existing is not None:
        if existing.pool_id != pool_id:
            existing.pool_id = pool_id
            existing.every_key = pool_id is None
            session.flush()
        created = apps.rotate(session, ctx, existing.id)
    else:
        created = apps.create(session, ctx, GatewayAppIn(name=app_name, pool_id=pool_id))
    return app_name, created.key, here_only


def _cli_app(
    session: Session, ctx: WorkspaceContext, tool_name: str, computer: str
) -> tuple[str, GatewayApp | None]:
    name = f"{tool_name} · {computer}"[:80]
    found = session.scalar(
        select(GatewayApp).where(
            GatewayApp.workspace_id == ctx.workspace_id,
            GatewayApp.created_by == ctx.user.id,
            GatewayApp.name == name,
            GatewayApp.revoked_at.is_(None),
            GatewayApp.window_id.is_(None),
        )
    )
    return name, found


def retire_cli_key(session: Session, ctx: WorkspaceContext, *, tool_name: str, computer: str) -> None:
    """The tool works with something else now, and only its settings had the key. One that somebody has given
    another name is theirs to end."""
    _, found = _cli_app(session, ctx, tool_name, computer)
    if found is not None:
        apps.revoke(session, ctx, found.id)


def require_connect(session: Session, ctx: WorkspaceContext) -> bool:
    """Whether this member may connect something now. Returns whether the gateway answers the server's
    computer only."""
    if Feature.GATEWAY not in ctx.features:
        raise Forbidden.because(reason("gateway_no_feature"))
    workspace.require(ctx, "gateway.connect")
    enabled, scope = scope_of(session, ctx.workspace_id)
    if not enabled:
        raise Conflict.because(reason("gateway_off"))
    return scope == "local"


def only_there(session: Session, workspace_id: uuid.UUID) -> bool:
    """Whether it answers the server's computer only."""
    return scope_of(session, workspace_id)[1] == "local"


def path_for(protocol: str) -> str:
    """What comes after the gateway's address for a tool. Two protocols put the version there themselves."""
    return "" if protocol in ("messages", "generate") else "/v1"


def key_for_window(
    session: Session,
    ctx: WorkspaceContext,
    box: SecretBox,
    *,
    window_id: uuid.UUID,
    pool_id: uuid.UUID,
    name: str,
) -> tuple[str, bool]:
    """A new key for a window that is about to open with this pool: ``(key, only_there)``. The one from its
    last start stops working."""
    here_only = require_connect(session, ctx)
    return apps.key_for_window(session, ctx, box, window_id=window_id, pool_id=pool_id, name=name), here_only
