"""Proxies, accounts and pools as the book says they are.

Everything goes through the modules it belongs to, with the rights of the person whose list it is, one
thing at a time: what cannot be taken over is left as it is here, remembered with its stamp and not tried
again before there is another value. The rules of those modules hold as ever, first of all that an account
with a proxy never goes without one because something is missing.
"""

import logging
import uuid
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from pydantic import ValidationError

from thingprism.core.errors import AppError
from thingprism.integrations.providers.base import Identity, LoginMethod, Provider, ProviderKind
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.sync import book as books
from thingprism.integrations.sync.book import TAG, Record
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import MAX_TAGS, AccountStatus, AccountUpdate, Share
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environment
from thingprism.modules.pools import service as pools
from thingprism.modules.pools.schemas import PoolCreate, PoolMemberIn, PoolSettings
from thingprism.modules.proxies import service as proxies
from thingprism.modules.proxies.schemas import ProxyIn, ProxyUpdate

from . import listing
from .kept import Round
from .listing import ENV
from .reasons import reason

log = logging.getLogger("thingprism.sync")
ALONE = {"on_down": "pause", "backup": None}
"""A proxy nobody stands in for."""


class _NotHereYet(Exception):
    """It names something that is not in this list, and may be there next time."""


def take_over(round: Round) -> None:
    """Whatever is different in the book, in the order in which one thing needs another."""
    book = round.book
    for id, record in list(book.living("proxy")):
        _one(round, id, record, _new_proxy, _change_proxy)
    for id, record in list(book.living("proxy")):  # now those are there that stand in for others
        _fields(round, id, record, {"down": _set_backup})
    logins: dict[uuid.UUID, list[tuple[uuid.UUID, Record]]] = {}
    for id, record in book.living("login"):
        if (account := books.account_of(book, record)) is not None:
            logins.setdefault(account, []).append((id, record))
    for id, record in list(book.living("account")):
        if id not in round.kept.asking:
            _account(round, id, record, logins.get(id, []))
    for id, record in list(book.living("pool")):
        _one(round, id, record, _new_pool, _change_pool)
    _members(round)


Work = Callable[[Round, uuid.UUID, Record], None]
Setter = Callable[[Round, uuid.UUID, Any], None]


def _one(round: Round, id: uuid.UUID, record: Record, make: Work, change: Work) -> None:
    if id in round.kept.here:
        change(round, id, record)
        return
    if _is_refused(round, id, "", record):
        return
    before = dict(round.kept.here)
    try:
        with round.session.begin_nested():
            make(round, id, record)
    except _NotHereYet:
        round.kept.here = before
    except (AppError, ValidationError) as exc:
        round.kept.here = before
        _refuse(round, id, "", record, exc)
    else:
        round.changed += 1


def _fields(round: Round, id: uuid.UUID, record: Record, setters: Mapping[str, Setter]) -> None:
    """Change what is different, each field by itself."""
    seen = round.kept.seen.get(id, {})
    if id not in round.kept.here:
        return
    for name, change in setters.items():
        there = record.fields.get(name)
        if there is None or seen.get(name) == there.v or _is_refused(round, id, name, record):
            continue
        try:
            with round.session.begin_nested():
                change(round, round.kept.here[id], there.v)
        except _NotHereYet:
            continue
        except (AppError, ValidationError) as exc:
            _refuse(round, id, name, record, exc)
        else:
            round.changed += 1


def _made(round: Round, id: uuid.UUID, local: uuid.UUID, record: Record, **besides: Any) -> None:
    """It is in this list now, with everything the record says except ``besides``."""
    round.kept.here[id] = local
    round.kept.seen[id] = {name: value.v for name, value in record.fields.items()} | besides


def _is_refused(round: Round, id: uuid.UUID, name: str, record: Record) -> bool:
    return round.kept.refused.get(id, {}).get(name) == _stamp(record, name)


def _refuse(round: Round, id: uuid.UUID, name: str, record: Record, why: Exception) -> None:
    """The values themselves are never in the log: they are names, notes and passwords."""
    round.kept.refused.setdefault(id, {})[name] = _stamp(record, name)
    code = why.code if isinstance(why, AppError) else type(why).__name__
    log.warning(
        "a change of another computer was not taken over: %s.%s (%s)", record.kind, name or "all", code
    )


def _stamp(record: Record, name: str) -> str:
    if name:
        return record.fields[name].at
    return max((value.at for value in record.fields.values()), default="")


def _local(round: Round, value: Any, *, needed: bool = True) -> uuid.UUID | None:
    """What a record that is named is in this list."""
    id = books.reference(value)
    if id is None:
        return None
    found = round.kept.here.get(round.book.resolve(id))
    if found is None and needed:
        raise _NotHereYet
    return found


# ------------------------------------------------------------------ proxies


def _new_proxy(round: Round, id: uuid.UUID, record: Record) -> None:
    endpoint = record.get("endpoint")
    if not isinstance(endpoint, dict):
        raise _NotHereYet
    data = ProxyIn(
        name=record.get("name"),
        expires_on=record.get("expires_on"),
        hold_on_country_change=record.get("hold", True),
        **_address(endpoint),
    )
    row = proxies.create(round.session, round.ctx, data, round.box)
    _made(round, id, row.id, record, down=ALONE)
    round.new_proxies.append(row.id)


def _address(endpoint: dict[str, Any]) -> dict[str, Any]:
    return {name: endpoint.get(name) for name in ("kind", "host", "port", "username", "password")}


def _change_proxy(round: Round, id: uuid.UUID, record: Record) -> None:
    def update(round: Round, local: uuid.UUID, **values: Any) -> None:
        data = ProxyUpdate.model_validate(values)
        if proxies.update(round.session, round.ctx, local, data, round.box):
            round.new_proxies.append(local)

    def move(round: Round, local: uuid.UUID, value: Any) -> None:
        # Always with its password: the one that is saved here belongs to the address that is saved here.
        address = _address(value if isinstance(value, dict) else {})
        update(round, local, **address | {"password": address["password"] or ""})

    _fields(
        round,
        id,
        record,
        {
            "endpoint": move,
            "name": lambda r, local, value: update(r, local, name=value),
            "expires_on": lambda r, local, value: update(r, local, expires_on=value),
            "hold": lambda r, local, value: update(r, local, hold_on_country_change=value),
        },
    )


def _set_backup(round: Round, local: uuid.UUID, value: Any) -> None:
    value = value if isinstance(value, dict) else ALONE
    data = ProxyUpdate(on_down=value.get("on_down") or "pause", backup_id=_local(round, value.get("backup")))
    proxies.update(round.session, round.ctx, local, data, round.box)


# ------------------------------------------------------------------ accounts


def _account(round: Round, id: uuid.UUID, record: Record, logins: Iterable[tuple[uuid.UUID, Record]]) -> None:
    known = [(login_id, login) for login_id, login in logins if registry.get(str(login.get("provider")))]
    if not known:
        return  # a vendor this version does not have
    _one(round, id, record, lambda *_: _new_account(round, id, record, known), _change_account)
    if id not in round.kept.here:
        return
    for login_id, login in known:
        _one(round, login_id, login, lambda _r, i, r: _new_login(round, i, r, id, record), _change_login)


def _new_account(round: Round, id: uuid.UUID, record: Record, logins: list[tuple[uuid.UUID, Record]]) -> None:
    proxy_id = _local(round, record.get("proxy"))  # not there: the account waits, it does not go direct
    first_id, first = logins[0]
    said = AccountUpdate(color=record.get("color"), note=record.get("note") or "")  # raises when it is none
    name = str(record.get("name") or "")
    row = _add(round, first, name=name, color=said.color, proxy_id=proxy_id, belongs_to=None)
    accounts.describe(
        row, tags=_tags(record, ()), note=said.note or "", cli_timezone=bool(record.get("cli_timezone"))
    )
    _made(round, id, row.identity_id, record)
    _made(round, first_id, row.id, first)
    if round.secrets and record.get("otp"):
        accounts.keep_otp(round.box, [row], str(record.get("otp")))
    for name, value in _environment(record).items():
        environment.change(round.session, round.ctx.workspace_id, row.identity_id, {name: value})
    row.environment_note = row.environment_changed_at = None  # nobody has seen it otherwise from here
    round.session.flush()


def _add(
    round: Round,
    login: Record,
    *,
    name: str,
    color: str | None = None,
    proxy_id: uuid.UUID | None,
    belongs_to: accounts.Account | None,
) -> accounts.Account:
    found = accounts.provider(str(login.get("provider")))
    kind = found.descriptor.kind
    usual = devices.usual(round.session, round.ctx) if kind is ProviderKind.TOOL else None
    row = accounts.add(
        round.session,
        round.ctx,
        found,
        method=_method(found, str(login.get("method"))),
        name=name,
        color=color,
        proxy_id=proxy_id,
        device_id=usual.id if usual is not None else None,
        belongs_to=belongs_to,
    )
    key = _key(login) if round.secrets else None
    if key is not None:
        accounts.keep_key(round.box, row, key["api_key"])
    has_key = key is not None and kind is ProviderKind.API
    brought = accounts.Brought(
        who=Identity(email=login.get("email"), key=login.get("identity"), workspace=login.get("workspace")),
        status=AccountStatus.UNKNOWN if has_key else AccountStatus.NEEDS_LOGIN,
        expires_on=AccountUpdate(expires_on=login.get("expires_on")).expires_on,
        base_url=key["url"] if key is not None else login.get("url"),
        share=Share.model_validate(login.get("share") or {}),
        options=login.get("options") or {},
        models=AccountUpdate(models=login.get("models") or []).models or (),
    )
    accounts.arrived(round.session, round.ctx, row, brought)
    if kind is ProviderKind.API and not has_key:
        row.status_reason = reason("sync_key_needed")
    by_key = kind is ProviderKind.TOOL and key is not None
    if by_key and accounts.sign_in_with_key(round.session, round.ctx, row, round.box):
        row.status, row.status_reason = AccountStatus.UNKNOWN.value, None
    return row


def _method(found: Provider, before: str) -> LoginMethod:
    """How it was signed in, as far as that is possible here."""
    offered = [m for m in found.descriptor.login_methods if m is not LoginMethod.EXISTING]
    known = next((m for m in offered if m.value == before), None)
    return known or (offered[0] if offered else LoginMethod(before))


def _key(login: Record) -> dict[str, Any] | None:
    value = login.get("key")
    good = isinstance(value, dict) and isinstance(value.get("api_key"), str) and value["api_key"]
    return {"url": value.get("url"), "api_key": value["api_key"]} if good else None


def _tags(record: Record, before: Iterable[str]) -> list[str]:
    """In the order they have here; new ones behind, the oldest first."""
    there = {n.removeprefix(TAG): v.at for n, v in record.fields.items() if n.startswith(TAG) and v.v}
    kept = [tag for tag in before if tag in there]
    new = sorted(there.keys() - set(kept), key=lambda tag: (there[tag], tag))
    return [*kept, *new][:MAX_TAGS]


def _environment(record: Record) -> dict[str, Any]:
    names = set(listing.EnvironmentSettings.model_fields) - listing.OWN_WINDOW
    return {name: record.get(ENV + name) for name in names if ENV + name in record.fields}


def _change_account(round: Round, id: uuid.UUID, record: Record) -> None:
    session, ctx = round.session, round.ctx
    group = accounts.of_identity(session, ctx.workspace_id, round.kept.here[id])
    if not group:
        return

    def update(**values: Any) -> None:
        accounts.update(session, ctx, group[0].id, AccountUpdate.model_validate(values), round.box)

    def otp(_round: Round, _local: uuid.UUID, value: Any) -> None:
        if value:
            accounts.keep_otp(round.box, group, str(value))
        else:
            accounts.drop_otp(group)

    def region(name: str) -> Setter:
        return lambda _r, local, value: _set_region(round, local, name, value)

    setters: dict[str, Setter] = {
        "proxy": lambda _r, _l, value: update(proxy_id=_local(round, value)),
        "name": lambda _r, _l, value: update(name=value),
        "color": lambda _r, _l, value: update(color=value),
        "note": lambda _r, _l, value: update(note=value or ""),
        "cli_timezone": lambda _r, _l, value: update(cli_timezone=bool(value)),
        **{ENV + name: region(name) for name in _environment(record)},
    }
    if round.secrets:
        setters["otp"] = otp
    _fields(round, id, record, setters)
    before = list(group[0].tags)
    if (wanted := _tags(record, before)) != before:
        try:
            with session.begin_nested():
                update(tags=wanted)
            round.changed += 1
        except (AppError, ValidationError) as exc:
            log.warning("the tags of an account were not taken over (%s)", type(exc).__name__)


def _set_region(round: Round, local: uuid.UUID, name: str, value: Any) -> None:
    environment.change(round.session, round.ctx.workspace_id, local, {name: value})


def _new_login(round: Round, id: uuid.UUID, login: Record, account_id: uuid.UUID, account: Record) -> None:
    group = accounts.of_identity(round.session, round.ctx.workspace_id, round.kept.here[account_id])
    there = next((row for row in group if row.provider == login.get("provider")), None)
    if there is None:
        first = group[0]
        there = _add(round, login, name=first.name, proxy_id=first.proxy_id, belongs_to=first)
    _made(round, id, there.id, login)


def _change_login(round: Round, id: uuid.UUID, record: Record) -> None:
    def update(local: uuid.UUID, **values: Any) -> None:
        data = AccountUpdate.model_validate(values)
        accounts.update(round.session, round.ctx, local, data, round.box)

    def key(_round: Round, local: uuid.UUID, _value: Any) -> None:
        found, row = _key(record), accounts.get(round.session, round.ctx, local)
        if found is not None and row.kind == ProviderKind.API:
            update(local, api_key=found["api_key"], base_url=found["url"])

    setters: dict[str, Setter] = {
        "expires_on": lambda _r, local, value: update(local, expires_on=value),
        "share": lambda _r, local, value: update(local, share=value),
        "options": lambda _r, local, value: update(local, options=value or {}),
        "models": lambda _r, local, value: update(local, models=value or []),
    }
    if round.secrets:
        setters["key"] = key
    _fields(round, id, record, setters)


# ------------------------------------------------------------------ pools


def _settings(record: Record) -> dict[str, Any]:
    known = {name: record.get(name) for name in PoolSettings.model_fields}
    return {name: value for name, value in known.items() if value is not None}


def _new_pool(round: Round, id: uuid.UUID, record: Record) -> None:
    data = PoolCreate(use=record.get("use"), provider=record.get("provider"), **_settings(record))
    _made(round, id, pools.create(round.session, round.ctx, data).id, record)


def _change_pool(round: Round, id: uuid.UUID, record: Record) -> None:
    def setter(name: str) -> Setter:
        def change(_round: Round, local: uuid.UUID, value: Any) -> None:
            data = PoolSettings.model_validate({name: value})
            pools.update(round.session, round.ctx, local, data)

        return change

    _fields(round, id, record, {name: setter(name) for name in PoolSettings.model_fields})


def _members(round: Round) -> None:
    """Which pool an account is in is said by the account, so it is never in two."""
    book, here = round.book, round.kept.here
    present = {row.id for row in accounts.every_login(round.session, round.ctx)}
    members: dict[uuid.UUID, list[tuple[uuid.UUID, dict[str, Any], str]]] = {}
    decided: set[uuid.UUID] = set()
    for id, record in book.living("login"):
        place = record.fields.get("place")
        if here.get(id) not in present or place is None or _is_refused(round, id, "place", record):
            continue
        decided.add(here[id])
        pool = books.reference(place.v.get("pool")) if isinstance(place.v, dict) else None
        if pool is not None:
            members.setdefault(book.resolve(pool), []).append((id, place.v, place.at))
    before = {p.id: p.members for p in pools.list_pools(round.session, round.ctx)}
    for id, record in list(book.living("pool")):
        if id not in here or here[id] not in before:
            continue
        order = {ref: n for n, ref in enumerate(record.get("order") or [])}
        wanted = sorted(members.get(id, []), key=lambda m: (order.get(m[0].hex, len(order)), m[2]))
        now = [_as_it_is(m) for m in sorted(before[here[id]], key=lambda m: m.position)]
        others = [m for m in now if m.account_id not in decided]
        joining = [(login, member) for login, place, _ in wanted if (member := _member(round, login, place))]
        if [m for _, m in joining] != [m for m in now if m.account_id in decided]:
            _set_members(round, id, joining, others)


def _as_it_is(member: Any) -> PoolMemberIn:
    return PoolMemberIn.model_validate(member, from_attributes=True)


def _member(round: Round, login: uuid.UUID, place: dict[str, Any]) -> PoolMemberIn | None:
    try:
        return PoolMemberIn.model_validate({**place, "account_id": round.kept.here[login]})
    except ValidationError as exc:
        _refuse(round, login, "place", round.book.records[login], exc)
        return None


def _set_members(
    round: Round, pool: uuid.UUID, joining: list[tuple[uuid.UUID, PoolMemberIn]], others: list[PoolMemberIn]
) -> None:
    """All at once, or else each by itself: one that does not fit must not keep out the rest."""

    def put(members: list[PoolMemberIn]) -> None:
        with round.session.begin_nested():
            pools.set_members(round.session, round.ctx, round.kept.here[pool], [*members, *others])

    try:
        put([m for _, m in joining])
    except AppError:
        taken: list[PoolMemberIn] = []
        for login, member in joining:
            try:
                put([*taken, member])
            except AppError as exc:
                _refuse(round, login, "place", round.book.records[login], exc)
            else:
                taken.append(member)
        put(taken)
    round.changed += 1
