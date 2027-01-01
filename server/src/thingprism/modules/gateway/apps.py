"""Applications and their keys: one key each, stored as a digest, shown once."""

import ipaddress
import secrets
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode

from fastapi import Request
from sqlalchemy import Select, delete, select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict, NotFound
from thingprism.core.security import token_digest
from thingprism.integrations.proxies import is_local
from thingprism.modules.activity.schemas import ActivitySource, SourceEvent
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.pools import service as pools
from thingprism.modules.usage import service as usage
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext

from .callers import Caller, Refused
from .models import GatewayApp, GatewaySettings
from .origin import classify_origin, docker_host
from .reasons import reason
from .running import REQUESTS
from .schemas import GatewayAppCreated, GatewayAppIn, GatewayAppOut, GatewayAppUpdate, GatewayScope
from .telling import TELLING, who_hears

PREFIX = "tpg_"
RESTORE_WITHIN = timedelta(minutes=10)


class AppNotFound(NotFound):
    code = "gateway_app_not_found"


# ------------------------------------------------------------------ letting one in


def key_of(request: Request) -> str:
    """The key, where each kind of client puts it."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        return token.strip()
    return request.headers.get("x-api-key", "").strip()


def key_in_address(request: Request) -> str:
    """Programs made for Gemini send the key in a header of its own, or in the address. There it is taken
    out at once, so that nobody who looks at the request later can write it down."""
    found = request.headers.get("x-goog-api-key", "").strip()
    asked = parse_qsl(request.scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
    named = [value.strip() for name, value in asked if name == "key"]
    if named:
        rest = urlencode([(name, value) for name, value in asked if name != "key"])
        request.scope["query_string"] = rest.encode("latin-1")
    return found or key_of(request) or next(iter(named), "")


def authenticate(session: Session, key: str, client_ip: str | None) -> Caller:
    """Raises ``Refused``. Where the request comes from is checked after the key, so a stranger only
    learns that the key is wrong."""
    row = (
        session.scalar(select(GatewayApp).where(GatewayApp.key_digest == token_digest(key)))
        if key.startswith(PREFIX)
        else None
    )
    if row is None or row.revoked_at is not None:
        raise Refused(reason("gateway_key_wrong"), 401)
    check_place(session, row.workspace_id, client_ip)
    if not row.enabled:
        raise Refused(reason("gateway_app_paused"), 403)
    if row.expires_at is not None and row.expires_at <= utcnow():
        raise Refused(reason("gateway_key_expired"), 401)
    if row.created_by is not None and not identity.is_active(session, row.created_by):
        raise Refused(reason("gateway_person_disabled"), 403)
    if pool_gone(row):
        raise Refused(reason("gateway_pool_gone"), 403)
    origin_ip, origin_scope = classify_origin(client_ip)
    return Caller(
        app_id=row.id,
        workspace_id=row.workspace_id,
        name=row.name,
        icon=row.icon,
        pool_id=row.pool_id,
        models=tuple(row.models) if row.models is not None else None,
        mcp=row.mcp,
        user_id=row.created_by,
        by_admin=_has_all(session, row.workspace_id, row.created_by),
        rpm_limit=row.rpm_limit,
        client_ip=origin_ip,
        client_scope=origin_scope,
        window_id=row.window_id,
    )


def pool_gone(row: GatewayApp) -> bool:
    return row.pool_id is None and not row.every_key


def _has_all(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID | None) -> bool:
    """Whether every application is this person's business, as ``manages`` says of whoever is asking."""
    return user_id is not None and "gateway.manage" in workspace.held_by(session, workspace_id, user_id)


def check_place(session: Session, workspace_id: uuid.UUID, client_ip: str | None) -> None:
    """Whether this workspace answers requests from there at all. Raises ``Refused``."""
    settings = session.get(GatewaySettings, workspace_id)
    if settings is not None and not settings.enabled:
        raise Refused(reason("gateway_off"), 503)
    if not workspace.has_feature(session, workspace_id, Feature.GATEWAY):
        raise Refused(reason("gateway_no_feature"), 403)
    scope = settings.scope if settings is not None else "local"
    if not _from_inside(scope, client_ip):
        raise Refused(reason("gateway_only_lan" if scope == "lan" else "gateway_only_local"), 403)


def _from_inside(scope: str, client_ip: str | None) -> bool:
    if scope == "server":
        return True
    ip = client_ip or ""
    try:
        loopback = ipaddress.ip_address(ip).is_loopback
    except ValueError:
        # In-process clients have no address; a real connection always has one.
        return ip in ("", "testclient")
    return loopback or ip == docker_host() or (scope == "lan" and is_local(ip))


def _may_use(session: Session, caller: Caller, user_id: uuid.UUID) -> bool:
    """Every key is for who manages the gateway: who did once has only what was given to them now."""
    if caller.pool_id is None:
        return _has_all(session, caller.workspace_id, user_id)
    return pools.open_to(session, caller.workspace_id, user_id, caller.pool_id)


def check_still_welcome(session: Session, caller: Caller, now: datetime) -> None:
    """Raises ``Refused`` when the application was disconnected since it came in, when its pool is no
    longer given to the member who has connected it, or when this month's tokens are used up: its own, or
    the member's."""
    row = session.get(GatewayApp, caller.app_id)
    if row is None or row.revoked_at is not None:
        raise Refused(reason("gateway_key_wrong"), 401)
    if not row.enabled:
        raise Refused(reason("gateway_app_paused"), 403)
    if row.expires_at is not None and row.expires_at <= now:
        raise Refused(reason("gateway_key_expired"), 401)
    if caller.user_id is not None:
        if not _may_use(session, caller, caller.user_id):
            raise Refused(reason("gateway_pool_taken"), 403)
        why = usage.limit_reached(session, caller.workspace_id, caller.user_id, now)
        if why is not None:
            raise Refused(why, 429)
    if row.daily_token_limit is not None and used_today(row, now) >= row.daily_token_limit:
        raise Refused(reason("gateway_daily_limit_reached", limit=row.daily_token_limit), 429)
    if row.monthly_token_limit is None:
        return
    if used_this_month(row, now) >= row.monthly_token_limit:
        raise Refused(reason("gateway_limit_reached", limit=row.monthly_token_limit), 429)


def month(now: datetime) -> str:
    return now.strftime("%Y-%m")


def day(now: datetime) -> str:
    return now.strftime("%Y-%m-%d")


def used_this_month(row: GatewayApp, now: datetime) -> int:
    return row.used_tokens if row.used_month == month(now) else 0


def used_today(row: GatewayApp, now: datetime) -> int:
    return row.used_tokens_today if row.used_day == day(now) else 0


def count(session: Session, app_id: uuid.UUID, tokens: int, now: datetime) -> None:
    """Add an answer's tokens. The row is locked, since an application asks many things at once. Not in
    full: the request that was just written refers to it, which holds it a little already, and two that hold
    it and want it whole would wait for each other for ever (PostgreSQL)."""
    row = session.get(GatewayApp, app_id, with_for_update={"key_share": True}, populate_existing=True)
    if row is not None:
        row.used_tokens = used_this_month(row, now) + tokens
        row.used_month = month(now)
        row.used_tokens_today = used_today(row, now) + tokens
        row.used_day = day(now)
        row.last_used_at = now


# ------------------------------------------------------------------ managing them


def get(session: Session, ctx: WorkspaceContext, app_id: uuid.UUID) -> GatewayApp:
    row = session.get(GatewayApp, app_id)
    if row is None or row.workspace_id != ctx.workspace_id or row.window_id is not None:
        raise AppNotFound("应用不存在")
    if row.created_by != ctx.user.id and not manages(ctx):
        raise AppNotFound("应用不存在")
    return row


def manages(ctx: WorkspaceContext) -> bool:
    """Whether every application is this member's business. The others have only their own."""
    return "gateway.manage" in workspace.permissions_of(ctx)


def seen_by(ctx: WorkspaceContext) -> Select[GatewayApp]:
    query = select(GatewayApp).where(GatewayApp.workspace_id == ctx.workspace_id)
    return query if manages(ctx) else query.where(GatewayApp.created_by == ctx.user.id)


def list_apps(session: Session, ctx: WorkspaceContext) -> list[GatewayAppOut]:
    rows = (
        seen_by(ctx)
        .where(GatewayApp.revoked_at.is_(None), GatewayApp.window_id.is_(None))
        .order_by(GatewayApp.created_at.desc())
    )
    return [out(row) for row in session.scalars(rows)]


def out(row: GatewayApp) -> GatewayAppOut:
    now = utcnow()
    return GatewayAppOut(
        id=row.id,
        name=row.name,
        icon=row.icon,
        key_hint=row.key_hint,
        pool_id=row.pool_id,
        pool_gone=pool_gone(row),
        enabled=row.enabled,
        rpm_limit=row.rpm_limit,
        daily_token_limit=row.daily_token_limit,
        used_tokens_today=used_today(row, now),
        monthly_token_limit=row.monthly_token_limit,
        used_tokens=used_this_month(row, now),
        expires_at=row.expires_at,
        expired=row.expires_at is not None and row.expires_at <= now,
        models=row.models,
        mcp=row.mcp,
        last_used_at=row.last_used_at,
        connected=row.last_used_at is not None,
        created_at=row.created_at,
    )


def _new_key(row: GatewayApp) -> str:
    key = PREFIX + secrets.token_urlsafe(32)
    row.key_digest, row.key_hint = token_digest(key), f"{PREFIX}…{key[-4:]}"
    return key


def create(session: Session, ctx: WorkspaceContext, data: GatewayAppIn) -> GatewayAppCreated:
    _check_pool(session, ctx, data.pool_id)
    row = GatewayApp(workspace_id=ctx.workspace_id, created_by=ctx.user.id, **_values(data.model_dump()))
    row.every_key = data.pool_id is None
    key = _new_key(row)
    session.add(row)
    session.flush()
    _audit(session, ctx, "gateway.app_created", row)
    return GatewayAppCreated(**out(row).model_dump(), key=key)


def update(
    session: Session, ctx: WorkspaceContext, app_id: uuid.UUID, data: GatewayAppUpdate
) -> GatewayAppOut:
    row = get(session, ctx, app_id)
    was_enabled = row.enabled
    sent = data.model_dump(exclude_unset=True)
    if "pool_id" in sent:
        _check_pool(session, ctx, data.pool_id)
        row.every_key = data.pool_id is None
    nullable = ("pool_id", "rpm_limit", "daily_token_limit", "monthly_token_limit", "expires_at", "models")
    for name, value in _values(sent).items():
        if value is not None or name in nullable:
            setattr(row, name, value)
    _audit(session, ctx, "gateway.app_updated", row, fields=sorted(sent))
    session.flush()
    if was_enabled and not row.enabled:
        REQUESTS.stop_after_commit(session, lambda c: c.app_id == app_id, reason("gateway_app_paused"))
    return out(row)


def _values(data: dict[str, object]) -> dict[str, object]:
    if isinstance(name := data.get("name"), str):
        data["name"] = " ".join(name.split()) or "应用"
    if isinstance(models := data.get("models"), Sequence):
        data["models"] = list(dict.fromkeys(models))
    return data


def _check_pool(session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID | None) -> None:
    """``None`` is every key of the workspace, which only an admin can give. The pools themselves say
    which of them this member may use."""
    if pool_id is None:
        if not manages(ctx):
            raise Conflict.because(reason("gateway_own_pool_needed"))
        return
    if pools.pool_out(session, ctx, pool_id).use != "gateway":
        raise Conflict("网关只能用 API Key 的号池", code="gateway_wrong_pool")


def rotate(session: Session, ctx: WorkspaceContext, app_id: uuid.UUID) -> GatewayAppCreated:
    """A new key; the old one stops working at once."""
    row = get(session, ctx, app_id)
    if row.revoked_at is not None:
        raise AppNotFound("应用不存在")
    key = _new_key(row)
    _audit(session, ctx, "gateway.key_rotated", row)
    session.flush()
    return GatewayAppCreated(**out(row).model_dump(), key=key)


def revoke(session: Session, ctx: WorkspaceContext, app_id: uuid.UUID) -> None:
    row = get(session, ctx, app_id)
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        _audit(session, ctx, "gateway.app_deleted", row)
        session.flush()
        REQUESTS.stop_after_commit(session, lambda c: c.app_id == app_id, reason("gateway_stopped"))
        TELLING.forget(row.id)
        gone = ActivitySource(
            id=row.id,
            kind="app",
            name=row.name,
            tool=row.icon or None,
            account_id=None,
            pool_id=row.pool_id,
            state="gone",
        )
        by_admin = _has_all(session, row.workspace_id, row.created_by)
        for permission, user_id in who_hears(row.created_by, by_admin):
            live.tell(
                session, row.workspace_id, SourceEvent(source=gone), permission=permission, user_id=user_id
            )


@workspace.on_member_removed
def _member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Disconnects every application the member has connected, and stops what they are being told right
    now as soon as the removal itself is through."""
    rows = session.scalars(
        select(GatewayApp).where(
            GatewayApp.workspace_id == workspace_id,
            GatewayApp.created_by == user_id,
            GatewayApp.revoked_at.is_(None),
        )
    ).all()
    for row in rows:
        row.revoked_at = utcnow()
        TELLING.forget(row.id)
    session.flush()
    REQUESTS.stop_after_commit(
        session,
        lambda c: (c.workspace_id, c.user_id) == (workspace_id, user_id),
        reason("gateway_member_removed"),
    )


@identity.on_disabled
def _person_disabled(session: Session, user_id: uuid.UUID) -> None:
    """Their applications are refused from now on (``authenticate``) and are as before when the person is
    let in again. What is being answered at this moment ends."""
    REQUESTS.stop_after_commit(session, lambda c: c.user_id == user_id, reason("gateway_person_disabled"))


def restore(session: Session, ctx: WorkspaceContext, app_id: uuid.UUID) -> GatewayAppOut:
    row = get(session, ctx, app_id)
    if row.revoked_at is not None:
        if row.revoked_at < utcnow() - RESTORE_WITHIN:
            raise Conflict.because(reason("gateway_restore_late"))
        row.revoked_at = None
        _audit(session, ctx, "gateway.app_created", row, restored=True)
        session.flush()
    return out(row)


# ------------------------------------------------------------------ windows of the tools


def key_for_window(
    session: Session,
    ctx: WorkspaceContext,
    box: SecretBox,
    *,
    window_id: uuid.UUID,
    pool_id: uuid.UUID,
    name: str,
) -> str:
    """See ``service.key_for_window``. Whoever starts the window answers for what it uses."""
    _check_pool(session, ctx, pool_id)
    row = _of_window(session, window_id, pool_id, ended=True)
    if row is None:
        row = GatewayApp(workspace_id=ctx.workspace_id, window_id=window_id, pool_id=pool_id)
    row.created_by, row.name, row.revoked_at = ctx.user.id, name[:80], None
    key = _new_key(row)
    session.add(row)
    session.flush()
    row.key_sealed = box.seal(key, context=f"gateway-app:{row.id}")
    session.flush()
    return key


def window_key_again(session: Session, box: SecretBox, window_id: uuid.UUID, pool_id: uuid.UUID) -> str:
    """The key an open window has now. Empty when it was taken from it: then its requests are refused."""
    row = _of_window(session, window_id, pool_id)
    if row is None or row.key_sealed is None:
        return ""
    try:
        return box.open(row.key_sealed, context=f"gateway-app:{row.id}")
    except SecretUnreadable:  # the secret of the installation has changed
        return ""


def window_is_there(session: Session, window_id: uuid.UUID, pool_id: uuid.UUID) -> None:
    """It was given up on and has opened after all, so the key it was started with counts again."""
    row = _of_window(session, window_id, pool_id, ended=True)
    if row is not None:
        row.revoked_at = None
        session.flush()


def only_pool_of_window(session: Session, window_id: uuid.UUID, pool_id: uuid.UUID | None) -> None:
    """The window has opened with this pool, or with none of the gateway's: its other keys end. So do all of
    them when it is over."""
    rows = session.scalars(
        select(GatewayApp).where(GatewayApp.window_id == window_id, GatewayApp.revoked_at.is_(None))
    ).all()
    for row in rows:
        if row.pool_id != pool_id or pool_id is None:
            row.revoked_at = utcnow()
            TELLING.forget(row.id)
    session.flush()


def _of_window(
    session: Session, window_id: uuid.UUID, pool_id: uuid.UUID, *, ended: bool = False
) -> GatewayApp | None:
    """``ended``: also when its key counts no more."""
    query = select(GatewayApp).where(GatewayApp.window_id == window_id, GatewayApp.pool_id == pool_id)
    if not ended:
        query = query.where(GatewayApp.revoked_at.is_(None))
    return session.scalars(query).first()


def forget_revoked(session: Session, now: datetime) -> None:
    session.execute(delete(GatewayApp).where(GatewayApp.revoked_at < now - RESTORE_WITHIN))


def _audit(session: Session, ctx: WorkspaceContext, action: str, row: GatewayApp, **details: object) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="gateway_app",
        target_id=row.id,
        target_label=row.name,
        details=details,
    )


def scope_of(session: Session, workspace_id: uuid.UUID) -> tuple[bool, GatewayScope]:
    row = session.get(GatewaySettings, workspace_id)
    if row is None:
        return True, "local"
    return row.enabled, "lan" if row.scope == "lan" else "server" if row.scope == "server" else "local"
