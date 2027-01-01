"""From the workspace into a file: the chosen accounts with everything they need to be the same
somewhere else, except their sign-ins."""

import uuid
from collections import Counter
from collections.abc import Collection, Sequence

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.integrations.providers.base import LoginMethod
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import Share
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environment
from thingprism.modules.pools import service as pools
from thingprism.modules.pools.schemas import PoolOut
from thingprism.modules.proxies import service as proxies
from thingprism.modules.proxies.schemas import ProxyOut
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace.service import WorkspaceContext

from .content import Account, Content, Login, Made, Place, Pool, Proxy, Seen
from .reasons import reason

Rows = list[tuple[Login, accounts.Account]]
"""Each login of the content with the one here that it was made from."""


def collect(
    session: Session, ctx: WorkspaceContext, box: SecretBox, ids: Collection[uuid.UUID]
) -> tuple[Content, Rows]:
    """``ids`` may name any login of an account; the whole account goes along."""
    chosen = _chosen(session, ctx, ids)
    used_pools = _pools(session, ctx, chosen)
    used_proxies = _proxies(session, ctx, chosen)
    proxy_keys = {p.id: f"p{n}" for n, p in enumerate(used_proxies, 1)}
    pool_keys = {p.id: f"g{n}" for n, p in enumerate(used_pools, 1)}
    places = {
        m.account_id: Place(
            pool=pool_keys[p.id],
            position=m.position,
            backup=m.backup,
            paused=m.paused,
            limit_five_hour=m.limit_five_hour,
            weight=m.weight,
            max_concurrency=m.max_concurrency,
        )
        for p in used_pools
        for m in p.members
    }
    out: list[Account] = []
    rows: Rows = []
    for n, group in enumerate(chosen, 1):
        logins: list[Login] = []
        for row in group:
            login = _login(session, box, f"l{len(rows) + 1}", row, places.get(row.id))
            rows.append((login, row))
            logins.append(login)
        first = group[0]
        out.append(
            Account(
                key=f"a{n}",
                name=first.name,
                color=first.color,
                tags=list(first.tags),
                note=first.note,
                cli_timezone=first.cli_timezone,
                otp=_otp(box, first),
                proxy=proxy_keys[first.proxy_id] if first.proxy_id else None,
                environment=environment.portable(session, ctx.workspace_id, first.identity_id),
                seen=_seen(session, ctx, group),
                logins=logins,
            )
        )
    content = Content(
        made=_made(session, ctx, chosen),
        accounts=out,
        proxies=[_proxy(session, ctx, box, p, proxy_keys) for p in used_proxies],
        pools=[_pool(p, pool_keys[p.id]) for p in used_pools],
    )
    return content, rows


def _chosen(
    session: Session, ctx: WorkspaceContext, ids: Collection[uuid.UUID]
) -> list[list[accounts.Account]]:
    """Only what ``every_login`` tells the member of: their own logins and the workspace's API keys. A seat
    is a login of its holder, but the subscription is the team's, and stays with it."""
    wanted = set(ids)
    groups: dict[uuid.UUID, list[accounts.Account]] = {}
    for row in accounts.every_login(session, ctx):
        groups.setdefault(row.identity_id, []).append(row)
    chosen = [g for g in groups.values() if wanted & {r.id for r in g}]
    if len(wanted) > sum(len(wanted & {r.id for r in g}) for g in chosen):
        raise accounts.AccountNotFound("账号不存在")
    seats = {s.account_id for s in sharing.seats(session, ctx.workspace_id)}
    for group in chosen:
        if any(row.id in seats for row in group):
            raise Conflict.because(reason("transfer_seat", name=group[0].name))
    return chosen


def _login(session: Session, box: SecretBox, key: str, row: accounts.Account, place: Place | None) -> Login:
    try:
        api_key = accounts.secret(session, box, row.id) or None
    except Conflict:
        raise Conflict.because(reason("transfer_secret_unreadable", name=row.name)) from None
    return Login(
        key=key,
        provider=row.provider,
        method=LoginMethod(row.login_method),
        email=row.email,
        plan=row.plan,
        expires_on=row.expires_on,
        identity_key=row.identity_key,
        workspace=row.vendor_workspace,
        api_key=api_key,
        base_url=row.base_url,
        share=Share(skills=row.share_skills, mcp=row.share_mcp, history=row.share_history),
        options=dict(row.options),
        models=accounts.typed_models(session, row),
        place=place,
    )


def _otp(box: SecretBox, row: accounts.Account) -> str | None:
    try:
        found = accounts.otp_secret(box, row)
    except Conflict:
        raise Conflict.because(reason("transfer_secret_unreadable", name=row.name)) from None
    return found.address() if found else None


def _seen(session: Session, ctx: WorkspaceContext, group: Sequence[accounts.Account]) -> Seen:
    device_id = next((r.device_id for r in group if r.device_id is not None), None)
    found = environment.seen(session, ctx.workspace_id, device_id, group[0].identity_id)
    return Seen.model_validate(found)


def _pools(
    session: Session, ctx: WorkspaceContext, chosen: Sequence[Sequence[accounts.Account]]
) -> list[PoolOut]:
    ids = {row.id for group in chosen for row in group}
    return [p for p in pools.list_pools(session, ctx) if ids & {m.account_id for m in p.members}]


def _pool(pool: PoolOut, key: str) -> Pool:
    return Pool(
        key=key,
        name=pool.name,
        use=pool.use,
        provider=pool.provider,
        strategy=pool.strategy,
        limit_five_hour=pool.limit_five_hour,
        limit_week=pool.limit_week,
        on_low=pool.on_low,
        when_empty=pool.when_empty,
        sticky=pool.sticky,
    )


def _proxies(
    session: Session, ctx: WorkspaceContext, chosen: Sequence[Sequence[accounts.Account]]
) -> list[ProxyOut]:
    """The accounts' proxies, and those that stand in for them."""
    known = {p.id: p for p in proxies.list_proxies(session, ctx)}
    wanted: dict[uuid.UUID, ProxyOut] = {}
    waiting = [group[0].proxy_id for group in chosen]
    while waiting:
        proxy_id = waiting.pop()
        if proxy_id is not None and proxy_id not in wanted:
            wanted[proxy_id] = known[proxy_id]
            waiting.append(_backup_of(known[proxy_id]))
    return [p for p in known.values() if p.id in wanted]


def _backup_of(proxy: ProxyOut) -> uuid.UUID | None:
    return proxy.backup_id if proxy.on_down == "backup" else None


def _proxy(
    session: Session, ctx: WorkspaceContext, box: SecretBox, proxy: ProxyOut, keys: dict[uuid.UUID, str]
) -> Proxy:
    endpoint = proxies.endpoint_of(proxies.get(session, ctx.workspace_id, proxy.id), box)
    return Proxy(
        key=keys[proxy.id],
        name=proxy.name,
        kind=endpoint.kind,
        host=endpoint.host,
        port=endpoint.port,
        username=endpoint.username,
        password=endpoint.password,
        expires_on=proxy.expires_on,
        hold_on_country_change=proxy.hold_on_country_change,
        backup=keys[backup] if (backup := _backup_of(proxy)) else None,
        exit=proxy.exit,
    )


def _made(session: Session, ctx: WorkspaceContext, chosen: Sequence[Sequence[accounts.Account]]) -> Made:
    """Named after the computer most of the accounts are signed in on."""
    used = Counter(row.device_id for group in chosen for row in group if row.device_id is not None)
    device_id = used.most_common(1)[0][0] if used else None
    device = (
        devices.get(session, ctx.workspace_id, device_id)
        if device_id is not None
        else devices.local(session, ctx.workspace_id)
    )
    return Made(at=utcnow(), computer=device.name if device else "", system=device.os if device else "")


def record(session: Session, ctx: WorkspaceContext, found: Content, *, sign_ins: Sequence[str] = ()) -> None:
    """Who took which accounts along, and whether with their keys. The other owners are told of it."""
    names = [a.name for a in found.accounts]
    audit.record(
        session,
        ctx,
        "account.exported",
        target_type="account",
        target_label="、".join(names),
        details={
            "locked": True,
            "count": len(names),
            "accounts": names,
            "keys": any(login.api_key for a in found.accounts for login in a.logins),
            **({"sign_ins": list(sign_ins)} if sign_ins else {}),
        },
    )
