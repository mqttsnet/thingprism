"""The list of this workspace, as fields a book can hold.

What belongs to one computer is not in here: whether an account is signed in, its quota, whether it is
paused or the default, how its pages are opened and how large their window is.
"""

import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from thingprism.core.errors import AppError
from thingprism.integrations.environment import EnvironmentSettings
from thingprism.integrations.providers.base import ProviderKind
from thingprism.integrations.sync.book import TAG
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.environments import service as environment
from thingprism.modules.pools import service as pools
from thingprism.modules.pools.schemas import PoolOut
from thingprism.modules.proxies import service as proxies
from thingprism.modules.sharing import service as sharing

from .kept import Round

ENV = "env:"
OWN_WINDOW = frozenset({"engine", "window"})
"""Of the environment: how this computer shows the pages."""
ONCE = {
    "login": frozenset({"account", "provider", "method", "email", "identity", "workspace", "url"}),
    "pool": frozenset({"use", "provider"}),
}
"""What says which one it is. It is written down once and never changed by another computer: whoever signs
in with the wrong account here must not change what it is on the others."""
SECRET = frozenset({"key", "otp"})
USUAL = {
    ENV + name: value
    for name, value in EnvironmentSettings().model_dump(mode="json").items()
    if name not in OWN_WINDOW
} | {"cli_timezone": False}
NEVER_SIGNED_IN = frozenset({"never_signed_in", "sync_key_needed"})


@dataclass(frozen=True, slots=True)
class Ref:
    """Something of this list. The ID alone does not say what: an account has that of its first login."""

    kind: str
    local: uuid.UUID


@dataclass(slots=True)
class Thing:
    ref: Ref
    fields: dict[str, Any]
    """With a ``Ref`` for every other thing it names."""
    usual: frozenset[str] = frozenset()
    """Fields nobody has set. They are left out of a new record: the other computers have the same."""
    signed_in: bool = False
    """Something of it is only on this computer and would be lost with it."""

    @property
    def kind(self) -> str:
        return self.ref.kind


def read(round: Round, *, taken_over: bool = False) -> list[Thing]:
    """Proxies, accounts with their logins, pools: what is named comes before what names it.
    ``taken_over``: this list has just become what the book says."""
    session, ctx = round.session, round.ctx
    their_pools = pools.list_pools(session, ctx)
    places = {m.account_id: _place(p, m) for p in their_pools for m in p.members}
    return [
        *_proxies(round),
        *_accounts(round, places, _typed_before(round, taken_over)),
        *(Thing(Ref("pool", p.id), _pool(p)) for p in their_pools),
    ]


def exists(round: Round, ref: Ref) -> bool:
    """Whether it is only not shown any more, such as an account that became a seat of the team. That must
    not look like a deletion."""
    if ref.kind == "login":
        return round.session.get(accounts.Account, ref.local) is not None
    if ref.kind == "account":
        return bool(accounts.of_identity(round.session, round.ctx.workspace_id, ref.local))
    return False


def _proxies(round: Round) -> Iterator[Thing]:
    for shown in proxies.list_proxies(round.session, round.ctx):
        row = proxies.get(round.session, round.ctx.workspace_id, shown.id)
        fields: dict[str, Any] = {
            "name": None if row.auto_named else row.name,
            "expires_on": _day(row.expires_on),
            "hold": row.hold_on_country_change,
            "down": {"on_down": row.on_down, "backup": _ref("proxy", row.backup_id)},
        }
        try:
            found = proxies.endpoint_of(row, round.box)
        except AppError:  # the password cannot be opened any more: what the others have is better
            pass
        else:
            fields["endpoint"] = {
                "kind": found.kind,
                "host": found.host,
                "port": found.port,
                "username": found.username,
                "password": found.password,
            }
        yield Thing(Ref("proxy", row.id), fields)


def _typed_before(round: Round, taken_over: bool) -> dict[uuid.UUID, list[str]]:
    """Login -> the names of models somebody has typed for it, as they were at the last look. One that its
    service lists since then is not among the typed ones any more, and nobody has taken it away."""
    book, seen = round.book.records, round.kept.seen
    out: dict[uuid.UUID, list[str]] = {}
    for id, local in round.kept.here.items():
        if id in book and book[id].kind == "login":
            said = book[id].get("models") if taken_over else seen.get(id, {}).get("models")
            out[local] = [name for name in said if isinstance(name, str)] if isinstance(said, list) else []
    return out


def _accounts(
    round: Round, places: dict[uuid.UUID, dict[str, Any]], typed: dict[uuid.UUID, list[str]]
) -> Iterator[Thing]:
    seats = {s.account_id for s in sharing.seats(round.session, round.ctx.workspace_id)}
    groups: dict[uuid.UUID, list[accounts.Account]] = {}
    for row in accounts.every_login(round.session, round.ctx):
        groups.setdefault(row.identity_id, []).append(row)
    for identity_id, group in groups.items():
        if any(row.id in seats for row in group):
            continue  # what it is called and until when it is paid is up to the team
        logins = [
            Thing(
                Ref("login", row.id),
                _login(round, row, places.get(row.id), typed.get(row.id, [])),
                signed_in=_is_signed_in(round, row),
            )
            for row in group
        ]
        fields = _account(round, group)
        usual = frozenset(name for name, value in USUAL.items() if fields.get(name) == value)
        yield Thing(Ref("account", identity_id), fields, usual, any(one.signed_in for one in logins))
        yield from logins


def _account(round: Round, group: Sequence[accounts.Account]) -> dict[str, Any]:
    first = group[0]
    chosen = environment.settings_of(round.session, first.identity_id).model_dump(mode="json")
    fields: dict[str, Any] = {
        "name": first.name,
        "color": first.color,
        "note": first.note,
        "cli_timezone": first.cli_timezone,
        "proxy": _ref("proxy", first.proxy_id),
        **{TAG + tag: True for tag in first.tags},
        **{ENV + name: value for name, value in chosen.items() if name not in OWN_WINDOW},
    }
    if round.secrets:
        try:
            found = accounts.otp_secret(round.box, first)
            fields["otp"] = found.address() if found is not None else None
        except AppError:
            pass
    return fields


def _login(
    round: Round, row: accounts.Account, place: dict[str, Any] | None, typed: list[str]
) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "account": Ref("account", row.identity_id),
        "provider": row.provider,
        "method": row.login_method,
        "email": row.email,
        "identity": row.identity_key,
        "workspace": row.vendor_workspace,
        "expires_on": _day(row.expires_on),
        "share": {"skills": row.share_skills, "mcp": row.share_mcp, "history": row.share_history},
        "options": dict(row.options),
        "models": accounts.typed_models(round.session, row, typed),
        "place": place,
    }
    if row.base_url:
        fields["url"] = row.base_url
    if row.secret_sealed is not None:
        try:
            key = accounts.secret(round.session, round.box, row.id)
        except AppError:
            return fields
        fields["digest"] = round.book.digest(row.provider, key)
        if round.secrets:
            fields["key"] = {"url": row.base_url, "api_key": key}
    return fields


def _is_signed_in(round: Round, row: accounts.Account) -> bool:
    if row.kind == ProviderKind.API:  # a key that is only here
        return row.secret_sealed is not None and not round.secrets
    why = row.status_reason.code if row.status_reason is not None else ""
    return row.status != AccountStatus.NEEDS_LOGIN or why not in NEVER_SIGNED_IN


def _place(pool: PoolOut, member: Any) -> dict[str, Any]:
    return {
        "pool": Ref("pool", pool.id),
        "backup": member.backup,
        "paused": member.paused,
        "limit_five_hour": member.limit_five_hour,
        "weight": member.weight,
        "max_concurrency": member.max_concurrency,
    }


def _pool(pool: PoolOut) -> dict[str, Any]:
    return {
        "use": pool.use,
        "provider": pool.provider,
        "name": pool.name,
        "strategy": pool.strategy,
        "limit_five_hour": pool.limit_five_hour,
        "limit_week": pool.limit_week,
        "on_low": pool.on_low,
        "when_empty": pool.when_empty,
        "sticky": pool.sticky,
        "order": [Ref("login", m.account_id) for m in sorted(pool.members, key=lambda m: m.position)],
    }


def _ref(kind: str, local: uuid.UUID | None) -> Ref | None:
    return Ref(kind, local) if local is not None else None


def _day(value: Any) -> str | None:
    return value.isoformat() if value is not None else None
