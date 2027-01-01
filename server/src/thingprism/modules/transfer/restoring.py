"""From a file into the workspace: proxies first, then the accounts that use them, then their pools.

Each account stands for itself: one that cannot be added is named with the reason, the others are there.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import Identity, LoginMethod, Provider, ProviderKind
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus, AccountUpdate
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environment
from thingprism.modules.pools import service as pools
from thingprism.modules.pools.schemas import PoolCreate, PoolMemberIn, PoolOut
from thingprism.modules.proxies import service as proxies
from thingprism.modules.proxies.schemas import ProxyIn, ProxyUpdate
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from . import comparing, moving
from .content import Account, Login, Opened, Place, Pool, Proxy
from .reasons import reason
from .schemas import IfHere, TransferImport, TransferSkipped


@dataclass(slots=True)
class Restored:
    added: list[uuid.UUID] = field(default_factory=list)
    updated: list[uuid.UUID] = field(default_factory=list)
    skipped: list[TransferSkipped] = field(default_factory=list)
    to_sign_in: list[uuid.UUID] = field(default_factory=list)
    arriving: list[uuid.UUID] = field(default_factory=list)
    """Their sign-in came along; their computer is putting it into place."""
    not_in_pool: list[str] = field(default_factory=list)
    proxies: list[uuid.UUID] = field(default_factory=list)
    """New ones, to be checked."""


@dataclass(frozen=True, slots=True)
class _Work:
    session: Session
    ctx: WorkspaceContext
    box: SecretBox
    device_id: uuid.UUID | None
    done: Restored = field(default_factory=Restored)
    rows: dict[str, accounts.Account] = field(default_factory=dict)
    """A login's key in the file -> the login here."""


def restore(
    session: Session, ctx: WorkspaceContext, box: SecretBox, opened: Opened, data: TransferImport
) -> Restored:
    content = opened.content
    choices: dict[str, IfHere] = {c.key: c.if_here for c in data.accounts}
    chosen = [a for a in content.accounts if a.key in choices]
    if not chosen:
        raise Conflict.because(reason("transfer_nothing_chosen"))
    device_id = _device(session, ctx, data.device_id)
    now = utcnow()
    coming = sum(opened.carried(login, now) is not None for a in chosen for login in a.logins)
    # First of all, because the computer answers only after a commit.
    door = moving.open_door(session, ctx, device_id, coming) if coming else None
    work = _Work(session, ctx, box, device_id)
    here = comparing.accounts_here(session, ctx, box, chosen)
    wanted = [a for a in chosen if _wanted(work, a, choices[a.key], here.get(a.key))]
    if data.proxy == "own":
        ways = _proxies(work, content.proxies, {a.proxy for a in wanted if a.proxy})
    else:
        ways = dict.fromkeys({a.proxy for a in wanted}, proxies.visible(session, ctx, data.proxy).id)
    for account in wanted:
        existing = here.get(account.key) if choices[account.key] == "replace" else None
        before = dict(work.rows)
        try:
            with session.begin_nested():
                _one(work, account, existing, ways.get(account.proxy))
        except AppError as exc:
            work.rows.clear()
            work.rows.update(before)
            work.done.skipped.append(
                _skipped(account, Reason(code=exc.code, text=exc.message, params=exc.params))
            )
        else:
            first = accounts.logins(session, work.rows[_supported(account)[0].key], ctx)[0]
            (work.done.updated if existing is not None else work.done.added).append(first.id)
    _pools(work, content.pools, wanted)
    logins = {login.key: login for a in wanted for login in a.logins}
    for key, row in work.rows.items():
        if row.status == AccountStatus.NEEDS_LOGIN:
            came = door is not None and _take_in(work, door, opened, logins[key], row)
            if opened.used(logins[key], now):
                row.status_reason = reason("sign_in_used")
            (work.done.arriving if came else work.done.to_sign_in).append(row.id)
    if work.done.added or work.done.updated:
        audit.record(
            session,
            ctx,
            "account.imported",
            target_type="account",
            details={
                "count": len(work.done.added),
                "updated": len(work.done.updated),
                "from": content.made.computer,
            },
        )
    session.flush()
    return work.done


def _device(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID | None) -> uuid.UUID | None:
    """Where the tools will be signed in. Without a computer it is asked for at the first sign-in."""
    if device_id is None:
        usual = devices.usual(session, ctx)
        return usual.id if usual is not None else None
    devices.get(session, ctx.workspace_id, device_id)
    return devices.require_use(session, device_id, ctx.user.id, "manage").id


def _skipped(account: Account, why: Reason) -> TransferSkipped:
    return TransferSkipped(key=account.key, name=account.name, reason=why)


def _supported(account: Account) -> list[Login]:
    return [login for login in account.logins if registry.get(login.provider) is not None]


def _wanted(work: _Work, account: Account, choice: IfHere, here: accounts.Account | None) -> bool:
    if not _supported(account):
        work.done.skipped.append(_skipped(account, reason("provider_missing")))
        return False
    if here is not None and choice == "skip":
        work.done.skipped.append(_skipped(account, reason("transfer_here_already")))
        return False
    return True


# ------------------------------------------------------------------ proxies


def _proxies(work: _Work, incoming: Sequence[Proxy], wanted: set[str]) -> dict[str | None, uuid.UUID]:
    """Those the accounts use, and the ones that stand in for them. One that is here is used as it is."""
    by_key = {p.key: p for p in incoming}
    waiting, needed = list(wanted), set[str]()
    while waiting:
        key = waiting.pop()
        if key not in needed:
            needed.add(key)
            waiting += [backup] if (backup := by_key[key].backup) else []
    found: dict[str | None, uuid.UUID] = {}
    known = comparing.proxies_here(work.session, work.ctx, incoming)
    new = [p for p in incoming if p.key in needed and p.key not in known]
    if new:
        workspace.require(work.ctx, "proxies.manage")
    found.update({key: proxy_id for key, proxy_id in known.items() if key in needed})
    for proxy in new:
        data = ProxyIn(
            name=proxy.name,
            kind=proxy.kind,
            host=proxy.host,
            port=proxy.port,
            username=proxy.username,
            password=proxy.password,
            expires_on=proxy.expires_on,
            hold_on_country_change=proxy.hold_on_country_change,
        )
        found[proxy.key] = proxies.create(work.session, work.ctx, data, work.box).id
        work.done.proxies.append(found[proxy.key])
    for proxy in new:
        if proxy.backup is not None and found[proxy.backup] != found[proxy.key]:
            data = ProxyUpdate(on_down="backup", backup_id=found[proxy.backup])
            proxies.update(work.session, work.ctx, found[proxy.key], data, work.box)
    return found


# ------------------------------------------------------------------ accounts


def _one(
    work: _Work, account: Account, existing: accounts.Account | None, proxy_id: uuid.UUID | None
) -> None:
    group = accounts.logins(work.session, existing, work.ctx) if existing is not None else []
    if existing is not None:
        _bring_up_to_date(work, account, existing, proxy_id)
    name = account.name.strip() if existing is not None else _free_name(work, account.name)
    for login in _supported(account):
        old = next((r for r in group if r.provider == login.provider), None)
        if old is not None:
            _update_login(work, login, old)
            work.rows[login.key] = old
            continue
        row = _add(work, login, name, account, proxy_id, group[0] if group else None)
        group.append(row)
        work.rows[login.key] = row
    if account.otp:
        accounts.keep_otp(work.box, group, account.otp)
    environment.restore(work.session, work.ctx, group[0].identity_id, account.environment)
    work.session.flush()


def _bring_up_to_date(
    work: _Work, account: Account, row: accounts.Account, proxy_id: uuid.UUID | None
) -> None:
    data = AccountUpdate(
        name=account.name,
        color=account.color,
        tags=account.tags,
        note=account.note,
        cli_timezone=account.cli_timezone,
    )
    if proxy_id is not None:  # one that has a proxy here does not lose it: that would show this computer
        data.proxy_id = proxy_id
    accounts.update(work.session, work.ctx, row.id, data, work.box)


def _update_login(work: _Work, login: Login, row: accounts.Account) -> None:
    fields: dict[str, object] = {}
    if login.api_key and row.kind == ProviderKind.API:
        fields["api_key"] = login.api_key
        fields["base_url"] = login.base_url
    if login.models:
        fields["models"] = login.models
    if login.expires_on is not None:
        fields["expires_on"] = login.expires_on
    if fields:
        accounts.update(work.session, work.ctx, row.id, AccountUpdate.model_validate(fields), work.box)


def _free_name(work: _Work, name: str) -> str:
    """Two accounts of one name could not be told apart."""
    taken = {r.name for r in accounts.every_login(work.session, work.ctx)}
    base = name.strip()[:80]
    if base not in taken:
        return base
    return next(n for i in range(2, 10_000) if (n := f"{base[:74]} {i}") not in taken)


def _add(
    work: _Work,
    login: Login,
    name: str,
    account: Account,
    proxy_id: uuid.UUID | None,
    belongs_to: accounts.Account | None,
) -> accounts.Account:
    found = accounts.provider(login.provider)
    tool = found.descriptor.kind is ProviderKind.TOOL
    row = accounts.add(
        work.session,
        work.ctx,
        found,
        method=_method(found, login.method),
        name=name,
        color=account.color,
        proxy_id=proxy_id,
        device_id=work.device_id if tool else None,
        belongs_to=belongs_to,
    )
    if belongs_to is None:
        accounts.describe(row, tags=account.tags, note=account.note, cli_timezone=account.cli_timezone)
    if login.api_key:
        accounts.keep_key(work.box, row, login.api_key)
    signed_out = found.descriptor.kind is not ProviderKind.API
    brought = accounts.Brought(
        who=Identity(email=login.email, plan=login.plan, key=login.identity_key, workspace=login.workspace),
        status=AccountStatus.NEEDS_LOGIN if signed_out else AccountStatus.UNKNOWN,
        expires_on=login.expires_on,
        base_url=login.base_url,
        share=login.share,
        options=login.options,
        models=login.models,
    )
    accounts.arrived(work.session, work.ctx, row, brought)
    if tool and login.api_key and accounts.sign_in_with_key(work.session, work.ctx, row, work.box):
        row.status, row.status_reason = AccountStatus.UNKNOWN.value, None
    return row


def _method(found: Provider, before: LoginMethod) -> LoginMethod:
    """How it was signed in, as far as that is possible here: ``existing`` was the sign-in of the other
    computer's own directory."""
    offered = [m for m in found.descriptor.login_methods if m is not LoginMethod.EXISTING]
    return before if before in offered else offered[0] if offered else before


def _take_in(work: _Work, door: moving.Door, opened: Opened, login: Login, row: accounts.Account) -> bool:
    sealed, until = opened.carried(login, utcnow()), opened.content.made.sign_ins_until
    if sealed is None or until is None or login.sign_in is None or row.device_id != door.device_id:
        return False
    try:
        with work.session.begin_nested():
            return moving.take_in(work.session, work.box, door, row, login.sign_in, sealed, use_until=until)
    except IntegrityError:  # another import of the same file was faster
        row.status_reason = reason("sign_in_used")
        return False
    except AppError:  # its proxy is down, for example: the account is there, and can be signed in later
        return False


# ------------------------------------------------------------------ pools


def _pools(work: _Work, incoming: Sequence[Pool], chosen: Sequence[Account]) -> None:
    """Into the pool of the same name and kind, or a new one with the settings it had."""
    names = {login.key: a.name for a in chosen for login in a.logins}
    places = {login.key: login.place for a in chosen for login in a.logins}
    for pool in incoming:
        joining = sorted(
            (place.position, key, place)
            for key, row in work.rows.items()
            if (place := places[key]) is not None and place.pool == pool.key
        )
        if not joining:
            continue
        workspace.require(work.ctx, "pools.manage")
        members = [(key, _member(work.rows[key], place)) for _, key, place in joining]
        try:
            with work.session.begin_nested():
                target = _pool(work, pool)
        except AppError:
            work.done.not_in_pool += [names[key] for key, _ in members]
            continue
        work.done.not_in_pool += [names[key] for key in _join(work, target.id, members)]


def _member(row: accounts.Account, place: Place) -> PoolMemberIn:
    return PoolMemberIn(
        account_id=row.id,
        backup=place.backup,
        paused=place.paused,
        limit_five_hour=place.limit_five_hour,
        weight=place.weight,
        max_concurrency=place.max_concurrency,
    )


def _pool(work: _Work, pool: Pool) -> PoolOut:
    for known in pools.list_pools(work.session, work.ctx):
        if (known.name, known.use, known.provider) == (pool.name.strip(), pool.use, pool.provider):
            return known
    settings = pool.model_dump(exclude={"key"})
    return pools.create(work.session, work.ctx, PoolCreate.model_validate(settings))


def _join(work: _Work, pool_id: uuid.UUID, members: Sequence[tuple[str, PoolMemberIn]]) -> list[str]:
    """Behind those that are there. Returns who does not fit; one of them must not keep out the others."""
    if _set(work, pool_id, [m for _, m in members]):
        return []
    return [key for key, member in members if not _set(work, pool_id, [member])]


def _set(work: _Work, pool_id: uuid.UUID, joining: Sequence[PoolMemberIn]) -> bool:
    before = pools.pool_out(work.session, work.ctx, pool_id).members
    new = {m.account_id for m in joining}
    kept = [
        PoolMemberIn(
            account_id=m.account_id,
            backup=m.backup,
            paused=m.paused,
            limit_five_hour=m.limit_five_hour,
            weight=m.weight,
            max_concurrency=m.max_concurrency,
        )
        for m in before
        if m.account_id not in new
    ]
    try:
        with work.session.begin_nested():
            pools.set_members(work.session, work.ctx, pool_id, [*kept, *joining])
    except AppError:
        return False
    return True
