"""Proxies of a workspace: the list, and what other modules need to use one.

Accounts and windows never see more of this module than ``endpoint``, ``region`` and ``blocked``.
The rule behind them: whoever asks for a proxy that cannot be used gets a reason, never nothing, so a
failed proxy cannot turn into a direct connection by accident.
"""

import uuid
from collections.abc import Callable, Collection, Sequence
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint
from thingprism.core.db import get_or_add, hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.live_rows import follow
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.integrations.ip_quality import SOURCES
from thingprism.integrations.proxies import ProxyEndpoint, is_local
from thingprism.integrations.proxies.paste import PasteError, parse_line, parse_lines
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.notifications import service as notifications
from thingprism.modules.workspace.service import WorkspaceContext

from . import access, showing
from . import cards as cards  # how a notice shows one
from .access import withheld
from .models import Proxy, ProxySettings
from .reasons import reason
from .schemas import (
    PastedLine,
    ProxyImport,
    ProxyImportFailure,
    ProxyIn,
    ProxyOut,
    ProxySettingsIO,
    ProxyUpdate,
)
from .state import Status, accept

# Without the ID: members hear it as well, and not every proxy is theirs to know of.
follow(Proxy, "proxies", permission="proxies.read", id=lambda _: None)


class ProxyNotFound(NotFound):
    code = "proxy_not_found"


# ------------------------------------------------------------------ ports for other modules


class ProxyUsers(Protocol):
    """Whoever uses proxies; the accounts module fills this in when it is imported."""

    def count(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]: ...

    def move(
        self,
        session: Session,
        ctx: WorkspaceContext,
        from_id: uuid.UUID,
        to_id: uuid.UUID | None,
        *,
        pause: bool,
    ) -> int: ...

    def distribute(self, session: Session, ctx: WorkspaceContext, proxy_ids: Sequence[uuid.UUID]) -> int: ...

    def exit_changed(self, session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None: ...


Listener = Callable[[Session, uuid.UUID, uuid.UUID], None]
Mover = Callable[[Session, WorkspaceContext, uuid.UUID, uuid.UUID | None, bool], None]

_users: ProxyUsers | None = None
_listeners: list[Listener] = []
_movers: list[Mover] = []


def connect_users(users: ProxyUsers) -> None:
    global _users
    _users = users


def on_change(listener: Listener) -> Listener:
    """``listener(session, workspace_id, proxy_id)`` whenever a proxy becomes usable or unusable, or
    comes out somewhere else: whoever has a relay open for it can hold or resume it."""
    _listeners.append(listener)
    return listener


def on_move(mover: Mover) -> Mover:
    """``mover(session, ctx, from_id, to_id, pause)`` before a proxy is deleted, for anything besides
    accounts that points to it."""
    _movers.append(mover)
    return mover


def users() -> ProxyUsers | None:
    return _users


def tell(session: Session, row: Proxy) -> None:
    for listener in _listeners:
        listener(session, row.workspace_id, row.id)


# ------------------------------------------------------------------ using a proxy


def get(session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> Proxy:
    row = session.get(Proxy, proxy_id)
    if row is None or row.workspace_id != workspace_id:
        raise ProxyNotFound("代理不存在")
    return row


def hold(session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> Proxy:
    """Before something is bound to it, and before it is deleted: one of the two comes first."""
    row = hold_row(session, Proxy, proxy_id)
    if row is None or row.workspace_id != workspace_id:
        raise ProxyNotFound("代理不存在")
    return row


def blocked(session: Session, proxy_id: uuid.UUID) -> Reason | None:
    """Why nothing may go through the proxy now; ``None``: it may."""
    return blocked_many(session, [proxy_id]).get(proxy_id)


def blocked_many(session: Session, proxy_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Reason]:
    """The proxies that cannot be used, each with the reason. One that has not been checked yet can."""
    if not proxy_ids:
        return {}
    rows = {row.id: row for row in session.scalars(select(Proxy).where(Proxy.id.in_(proxy_ids)))}
    out: dict[uuid.UUID, Reason] = {}
    for proxy_id in proxy_ids:
        row = rows.get(proxy_id)
        if row is None:
            out[proxy_id] = reason("proxy_down", name="?")
        elif (why := why_blocked(row)) is not None and stand_in(session, row) is None:
            out[proxy_id] = why
    return out


def why_blocked(row: Proxy) -> Reason | None:
    """The proxy by itself, without its backup."""
    if row.state == "down":
        return reason("proxy_down", name=access.public_name(row))
    if row.state == "changed" and row.pending_exit is not None:
        after = str(row.pending_exit.get("country") or "?")
        name = access.public_name(row)
        return reason("proxy_exit_moved", name=name, before=row.exit_country or "?", after=after)
    return None


def stand_in(session: Session, row: Proxy) -> Proxy | None:
    """The proxy that stands in for one that is down: it has to work and to come out in the same
    country, or the accounts would move."""
    if row.state != "down" or row.on_down != "backup" or row.backup_id is None:
        return None
    other = session.get(Proxy, row.backup_id)
    if other is None or other.state != "ok" or row.exit_country is None:
        return None
    return other if other.exit_country == row.exit_country else None


def endpoint(session: Session, box: SecretBox, proxy_id: uuid.UUID) -> ProxyEndpoint:
    """How to reach the proxy, with its password, or its backup while it is down. Raises ``Conflict``
    with the reason when neither can be used."""
    row = session.get(Proxy, proxy_id)
    if row is None:
        raise ProxyNotFound("代理不存在")
    if (why := why_blocked(row)) is not None:
        backup = stand_in(session, row)
        if backup is None:
            raise Conflict.because(why)
        row = backup
    return endpoint_of(row, box)


def way_out(session: Session, box: SecretBox, proxy_id: uuid.UUID) -> ProxyEndpoint:
    """As ``endpoint``, but the proxy itself when it cannot be used now: for a page the user wants open all
    the same, and for a check that finds out what is wrong. What goes there fails or comes out somewhere
    else; it never becomes a direct connection."""
    row = session.get(Proxy, proxy_id)
    if row is None:
        raise ProxyNotFound("代理不存在")
    return endpoint_of(stand_in(session, row) or row, box)


def exit_ip(session: Session, proxy_id: uuid.UUID) -> str | None:
    """The address the proxy last came out at, as far as it is known and accepted."""
    row = session.get(Proxy, proxy_id)
    return row.exit_ip if row is not None else None


def endpoint_of(row: Proxy, box: SecretBox) -> ProxyEndpoint:
    """The proxy as it is saved, whatever its state."""
    password = None
    if row.password_sealed:
        try:
            password = box.open(row.password_sealed, context=_seal_context(row.id))
        except SecretUnreadable:
            raise Conflict.because(reason("proxy_password_unreadable", name=row.name)) from None
    return ProxyEndpoint(showing.kind(row), row.host, row.port, row.username, password)


def region(session: Session, proxy_id: uuid.UUID) -> tuple[str | None, str | None]:
    """Time zone and language of the place where the proxy comes out. A new country counts only once the
    user has confirmed it."""
    row = session.get(Proxy, proxy_id)
    return (row.exit_timezone, row.exit_locale) if row is not None else (None, None)


# ------------------------------------------------------------------ the list


def list_proxies(session: Session, ctx: WorkspaceContext) -> list[ProxyOut]:
    """Admins see all of them, members those that were given to them."""
    query = select(Proxy).where(Proxy.workspace_id == ctx.workspace_id)
    if not access.manages(ctx):
        query = query.where(Proxy.id.in_(access.given(session, ctx.workspace_id, ctx.user.id)))
    return _shown(session, ctx, list(session.scalars(query.order_by(Proxy.created_at, Proxy.id))))


def visible(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID) -> Proxy:
    """The proxy, if this member may know of it and use it. ``get`` is for the server's own work."""
    row = get(session, ctx.workspace_id, proxy_id)
    if not access.manages(ctx) and row.id not in access.given(session, ctx.workspace_id, ctx.user.id):
        raise ProxyNotFound("代理不存在")
    return row


def same_as(
    session: Session, ctx: WorkspaceContext, host: str, port: int, username: str | None
) -> uuid.UUID | None:
    """The proxy with this address and user name, among those this member may use."""
    row = _known(
        session, ctx.workspace_id, ProxyEndpoint("http", host.strip("[]").lower(), port, username, None)
    )
    return (
        row.id
        if row is not None
        and (access.manages(ctx) or row.id in access.given(session, ctx.workspace_id, ctx.user.id))
        else None
    )


def _shown(session: Session, ctx: WorkspaceContext, rows: Sequence[Proxy]) -> list[ProxyOut]:
    found = show(session, ctx.workspace_id, rows)
    if access.manages(ctx):
        return found
    return [access.for_a_member(proxy, row) for proxy, row in zip(found, rows, strict=True)]


def show(session: Session, workspace_id: uuid.UUID, rows: Sequence[Proxy]) -> list[ProxyOut]:
    count = _users.count(session, workspace_id) if _users is not None else {}
    return showing.proxies(session, workspace_id, rows, count, settings_of(session, workspace_id))


def read(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID) -> ProxyOut:
    return _shown(session, ctx, [visible(session, ctx, proxy_id)])[0]


def create(session: Session, ctx: WorkspaceContext, data: ProxyIn, box: SecretBox) -> Proxy:
    """Save a proxy. It is checked afterwards, outside of this transaction."""
    with hiding(data.address or "", data.password or ""):
        found, pasted_name = _address(data)
        row = Proxy(workspace_id=ctx.workspace_id, name="", quality_source=_source(data.quality_source))
        row.expires_on = data.expires_on
        row.hold_on_country_change = data.hold_on_country_change
        _add(session, ctx, row, found, data.name or pasted_name, box)
        row.device_id = _device(session, ctx, found.host, data.device_id)
        _set_backup(session, ctx, row, data.on_down, data.backup_id)
        _audit(session, ctx, "proxy.created", row)
        session.flush()
    return row


def _address(data: ProxyIn | ProxyUpdate) -> tuple[ProxyEndpoint, str | None]:
    if data.address and data.address.strip():
        try:
            found, name, known = parse_line(data.address)
        except PasteError as exc:
            raise AppError.because(reason(exc.code)) from None
        if data.kind is not None and not known:
            found = ProxyEndpoint(data.kind, found.host, found.port, found.username, found.password)
        return found, name
    if not data.host or not data.port:  # pragma: no cover - the schema asks for one of the two
        raise AppError.because(reason("proxy_line_unreadable"))
    host = data.host.strip().strip("[]").lower()
    username = data.username or None
    return ProxyEndpoint(data.kind or "http", host, data.port, username, data.password or None), None


def _add(
    session: Session,
    ctx: WorkspaceContext,
    row: Proxy,
    found: ProxyEndpoint,
    name: str | None,
    box: SecretBox,
) -> None:
    if _known(session, ctx.workspace_id, found) is not None:
        raise Conflict.because(reason("proxy_line_known"))
    row.name = " ".join((name or "").split())[:80] or f"{found.host}:{found.port}"[:80]
    row.auto_named = not (name and name.strip())
    row.kind, row.host, row.port, row.username = found.kind, found.host, found.port, found.username
    session.add(row)
    session.flush()
    _seal(row, found.password, box)


def _known(session: Session, workspace_id: uuid.UUID, found: ProxyEndpoint) -> Proxy | None:
    """The same proxy, if it is in the list: one seller's address may serve many user names."""
    return session.scalar(
        select(Proxy).where(
            Proxy.workspace_id == workspace_id,
            Proxy.host == found.host,
            Proxy.port == found.port,
            Proxy.username.is_(None) if found.username is None else Proxy.username == found.username,
        )
    )


def _seal_context(proxy_id: uuid.UUID) -> str:
    return f"proxy:{proxy_id}"


def _seal(row: Proxy, password: str | None, box: SecretBox) -> None:
    row.password_sealed = box.seal(password, context=_seal_context(row.id)) if password else None
    row.password_hint = key_hint(password)[:8] if password else None


def _device(session: Session, ctx: WorkspaceContext, host: str, wanted: uuid.UUID | None) -> uuid.UUID | None:
    """Which computer reaches the proxy. An address of "this computer" means the user's, which is not
    the server's when the server runs elsewhere."""
    if wanted is not None:
        return devices.require_use(session, wanted, ctx.user.id, "view").id
    if not is_local(host) or devices.local(session, ctx.workspace_id) is not None:
        return None
    own = devices.usable_by(session, ctx)
    return next(iter(own)) if len(own) == 1 else None


def _source(wanted: str | None) -> str | None:
    if wanted is not None and wanted not in SOURCES:
        raise AppError("不认识这个检测网站", code="unknown_quality_source")
    return wanted


def _set_backup(
    session: Session, ctx: WorkspaceContext, row: Proxy, on_down: str, backup_id: uuid.UUID | None
) -> None:
    if backup_id is not None:
        if backup_id == row.id:
            raise AppError("不能用自己做备用", code="proxy_own_backup")
        get(session, ctx.workspace_id, backup_id)
    elif on_down == "backup":
        raise AppError("请选一个备用代理", code="proxy_no_backup")
    row.on_down, row.backup_id = on_down, backup_id


def _replace_backup(session: Session, row: Proxy, target: uuid.UUID | None) -> None:
    """Proxies that ``row`` stands in for get the one that takes its place. Without any their accounts wait
    while they are down, and the setting says so instead of naming a backup that is not there."""
    for other in session.scalars(select(Proxy).where(Proxy.backup_id == row.id)):
        found = target if target != other.id else None
        other.on_down, other.backup_id = ("pause" if found is None else other.on_down), found


def _audit(session: Session, ctx: WorkspaceContext, action: str, row: Proxy, **details: Any) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="proxy",
        target_id=row.id,
        target_label=row.name,
        proxy_id=row.id,
        details=details,
    )


def add_many(
    session: Session, ctx: WorkspaceContext, data: ProxyImport, box: SecretBox
) -> tuple[list[Proxy], list[ProxyImportFailure]]:
    """Every line that can be read; the others are named with the reason."""
    source = _source(data.quality_source)
    added: list[Proxy] = []
    failed: list[ProxyImportFailure] = []
    with hiding(*data.text.split()):
        for line in parse_lines(data.text):
            place = PastedLine(number=line.line, text=line.text)
            found = line.endpoint
            if found is None:
                code = line.error or "proxy_line_unreadable"
                failed.append(ProxyImportFailure(line=place, reason=reason(code)))
                continue
            if data.kind is not None and not line.kind_known:
                found = ProxyEndpoint(data.kind, found.host, found.port, found.username, found.password)
            row = Proxy(workspace_id=ctx.workspace_id, name="", quality_source=source)
            try:
                _add(session, ctx, row, found, line.name, box)
            except Conflict:
                failed.append(ProxyImportFailure(line=place, reason=reason("proxy_line_known")))
                continue
            row.device_id = _device(session, ctx, found.host, None)
            added.append(row)
        if added:
            audit.record(session, ctx, "proxy.imported", details={"added": len(added), "failed": len(failed)})
        session.flush()
    return added, failed


def update(
    session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID, data: ProxyUpdate, box: SecretBox
) -> bool:
    """Change what was sent. Returns whether the proxy is another one now and has to be checked."""
    row = get(session, ctx.workspace_id, proxy_id)
    sent = data.model_fields_set
    with hiding(data.address or "", data.password or ""):
        moved = _change_address(session, ctx, row, data, box) if sent & _ADDRESS_FIELDS else False
        if "name" in sent:
            name = " ".join((data.name or "").split())
            row.name, row.auto_named = (name[:80], False) if name else (row.name, True)
        if "expires_on" in sent:
            row.expires_on = data.expires_on
        if data.hold_on_country_change is not None:
            row.hold_on_country_change = data.hold_on_country_change
        if "quality_source" in sent:
            row.quality_source = _source(data.quality_source)
        if "device_id" in sent:
            row.device_id = _device(session, ctx, row.host, data.device_id)
        if sent & {"on_down", "backup_id"}:
            backup_id = data.backup_id if "backup_id" in sent else row.backup_id
            _set_backup(session, ctx, row, data.on_down or row.on_down, backup_id)
        if row.auto_named:
            showing.name_after_place(session, row)
        row.updated_at = utcnow()
        _audit(session, ctx, "proxy.updated", row, fields=sorted(sent), address_changed=moved)
        session.flush()
    return moved


_ADDRESS_FIELDS = {"address", "kind", "host", "port", "username", "password"}


def _change_address(
    session: Session, ctx: WorkspaceContext, row: Proxy, data: ProxyUpdate, box: SecretBox
) -> bool:
    old = (
        endpoint_of(row, box)
        if data.password is None
        else ProxyEndpoint(showing.kind(row), row.host, row.port, row.username, data.password or None)
    )
    if data.address and data.address.strip():
        new, _ = _address(data)
        kept = new.password is None and new.username == old.username
        if kept:
            new = ProxyEndpoint(new.kind, new.host, new.port, new.username, old.password)
    else:
        username = (data.username or None) if "username" in data.model_fields_set else old.username
        host = (data.host or old.host).strip().strip("[]").lower()
        new = ProxyEndpoint(data.kind or old.kind, host, data.port or old.port, username, old.password)
        kept = data.password is None
    if new == old and data.password is None:
        return False
    if kept and new.password is not None and (new.host, new.port) != (old.host, old.port):
        # Whoever changes the address may be somebody who does not know the password.
        raise Conflict.because(reason("proxy_address_needs_password"))
    other = _known(session, ctx.workspace_id, new)
    if other is not None and other.id != row.id:
        raise Conflict.because(reason("proxy_line_known"))
    row.kind, row.host, row.port, row.username = new.kind, new.host, new.port, new.username
    _seal(row, new.password, box)
    # The exit that accounts rely on stays: if the new proxy comes out in another country, the user is
    # asked as with any other change.
    row.state = "unknown" if row.state == "down" else row.state
    row.error_code, row.failures, row.latency_ms, row.reach = None, 0, None, {}
    return True


def delete(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID, move_to: str | None) -> None:
    """``move_to``: another proxy's id, ``direct`` or ``pause``; needed while accounts use it.

    The one that new accounts get goes only when another takes its place. ``direct`` is said for the
    accounts that are there: those added later would connect directly without anybody having said so."""
    row = hold(session, ctx.workspace_id, proxy_id)
    is_default = settings_of(session, ctx.workspace_id).default_proxy_id == row.id
    if is_default and move_to in (None, "direct", "pause"):
        raise Conflict.because(reason("proxy_is_default"))
    used = _users.count(session, ctx.workspace_id).get(row.id, 0) if _users is not None else 0
    if used and move_to is None:
        raise Conflict(
            f"还有 {used} 个账号在用这个代理，先为它们选好新的出口",
            code="proxy_in_use",
            params={"count": used},
            details={"accounts": used},
        )
    target: uuid.UUID | None = None
    if move_to not in (None, "direct", "pause"):
        try:
            target = get(session, ctx.workspace_id, uuid.UUID(move_to)).id
        except ValueError:
            raise ProxyNotFound("代理不存在") from None
        if target == row.id:
            raise AppError("请选另一个代理", code="proxy_same")
    pause = move_to == "pause"
    if _users is not None:
        _users.move(session, ctx, row.id, target, pause=pause)
    for mover in _movers:
        mover(session, ctx, row.id, target, pause)
    if is_default:
        get_or_add(session, ProxySettings, ctx.workspace_id).default_proxy_id = target
    _replace_backup(session, row, target)
    _audit(session, ctx, "proxy.deleted", row, accounts=used, move_to=move_to)
    notifications.settle_about(session, ctx.workspace_id, row.id)
    session.delete(row)
    session.flush()


def accept_exit(session: Session, ctx: WorkspaceContext, proxy_id: uuid.UUID) -> None:
    """The user has looked at the new country and wants to go on."""
    row = get(session, ctx.workspace_id, proxy_id)
    before = showing.status(row)
    if before.pending is None:
        return
    showing.store(row, accept(before))
    if row.auto_named:
        showing.name_after_place(session, row)
    after = before.pending
    _audit(
        session,
        ctx,
        "proxy.exit_accepted",
        row,
        before=before.exit.country if before.exit else None,
        after=after.country,
        ip=after.ip,
    )
    exit_changed(session, row)
    session.flush()


def exit_changed(session: Session, row: Proxy) -> None:
    """The accepted exit is another one now."""
    if _users is not None:
        _users.exit_changed(session, row.workspace_id, row.id)
    tell(session, row)


def distribute(session: Session, ctx: WorkspaceContext) -> int:
    """Give every account without a proxy the least used one that works."""
    rows = session.scalars(select(Proxy).where(Proxy.workspace_id == ctx.workspace_id, Proxy.state == "ok"))
    ids = [row.id for row in rows]
    if not ids:
        raise Conflict("还没有能用的代理，先添加或检测一次", code="no_working_proxy")
    return _users.distribute(session, ctx, ids) if _users is not None else 0


# ------------------------------------------------------------------ settings


def settings_of(session: Session, workspace_id: uuid.UUID) -> ProxySettingsIO:
    row = session.get(ProxySettings, workspace_id)
    return ProxySettingsIO() if row is None else ProxySettingsIO.model_validate(row, from_attributes=True)


def save_settings(session: Session, ctx: WorkspaceContext, data: ProxySettingsIO) -> ProxySettingsIO:
    _source(data.quality_source)
    if data.default_proxy_id is not None:
        hold(session, ctx.workspace_id, data.default_proxy_id)  # not while it is being deleted
    row = get_or_add(session, ProxySettings, ctx.workspace_id)
    for name, value in data.model_dump().items():
        setattr(row, name, value)
    session.flush()
    return data


def default_proxy(session: Session, workspace_id: uuid.UUID) -> uuid.UUID | None:
    """What an account gets when the user chose nothing."""
    return settings_of(session, workspace_id).default_proxy_id


__all__ = [
    "ProxyNotFound",
    "ProxyUsers",
    "Status",
    "blocked",
    "blocked_many",
    "connect_users",
    "default_proxy",
    "endpoint",
    "get",
    "on_change",
    "on_move",
    "region",
    "same_as",
    "stand_in",
    "visible",
    "withheld",
]
