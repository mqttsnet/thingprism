"""What is in a file, what is here already, and what a website would see of the accounts here."""

import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from typing import Literal

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.common import who
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.proxies import ProxyEndpoint, is_local
from thingprism.integrations.proxies.device import CheckResult
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environment
from thingprism.modules.proxies import service as proxies
from thingprism.modules.proxies.schemas import ProxyExit
from thingprism.modules.workspace.service import WorkspaceContext

from .content import Account, Content, Login, Opened, Proxy, Seen
from .reasons import reason
from .schemas import (
    AccountCheck,
    CheckRow,
    TransferAccount,
    TransferCheck,
    TransferLogin,
    TransferPreview,
    TransferProxy,
)

Ask = Callable[[ProxyEndpoint], CheckResult]
"""Looks where a proxy comes out, from here."""
AT_ONCE = 6
PATIENCE = 40.0
"""Seconds somebody waits for the answers of all proxies together."""

# ------------------------------------------------------------------ the same one, here


def accounts_here(
    session: Session, ctx: WorkspaceContext, box: SecretBox, incoming: Sequence[Account]
) -> dict[str, accounts.Account]:
    """Key in the file -> the first login of the same account in this workspace."""
    rows = accounts.every_login(session, ctx)
    first: dict[uuid.UUID, accounts.Account] = {}
    for row in rows:
        first.setdefault(row.identity_id, row)
    keys = {row.id: _key_of(session, box, row) for row in rows if row.secret_sealed is not None}
    crowded = who.crowded(
        [*(r.identity_key for r in rows), *(n.identity_key for a in incoming for n in a.logins)]
    )
    found: dict[str, accounts.Account] = {}
    for account in incoming:
        same = next((r for login in account.logins for r in rows if _same(login, r, keys, crowded)), None)
        if same is not None:
            found[account.key] = first[same.identity_id]
    return found


def _key_of(session: Session, box: SecretBox, row: accounts.Account) -> str | None:
    try:
        return accounts.secret(session, box, row.id)
    except AppError:  # it cannot be opened any more: nobody's double
        return None


def _same(
    login: Login, row: accounts.Account, keys: Mapping[uuid.UUID, str | None], crowded: Collection[str]
) -> bool:
    if login.provider != row.provider:
        return False
    if login.api_key is not None or row.id in keys:
        return login.api_key is not None and login.api_key == keys.get(row.id)
    if login.identity_key and row.identity_key:
        return who.same(login.identity_key, row.identity_key, crowded)
    return bool(login.email and row.email and login.email.lower() == row.email.lower())


def proxies_here(session: Session, ctx: WorkspaceContext, incoming: Sequence[Proxy]) -> dict[str, uuid.UUID]:
    """Key in the file -> the same proxy here, if this member may use it."""
    found = {p.key: proxies.same_as(session, ctx, p.host, p.port, p.username or None) for p in incoming}
    return {key: proxy_id for key, proxy_id in found.items() if proxy_id is not None}


# ------------------------------------------------------------------ what is in the file


def preview(session: Session, ctx: WorkspaceContext, box: SecretBox, opened: Opened) -> TransferPreview:
    content = opened.content
    here = accounts_here(session, ctx, box, content.accounts)
    known = proxies_here(session, ctx, content.proxies)
    by_key = {p.key: p for p in content.proxies}
    return TransferPreview(
        made_at=content.made.at,
        version=content.made.version,
        computer=content.made.computer,
        system=content.made.system,
        accounts=[
            _shown(opened, a, by_key.get(a.proxy or ""), known, here.get(a.key)) for a in content.accounts
        ],
        sign_ins_until=content.made.sign_ins_until,
        pools=[p.name for p in content.pools],
    )


def _shown(
    opened: Opened,
    account: Account,
    proxy: Proxy | None,
    known: Mapping[str, uuid.UUID],
    here: accounts.Account | None,
) -> TransferAccount:
    timezone, locale = _region(account, proxy.exit if proxy else None, account.seen)
    supported = [login for login in account.logins if registry.get(login.provider) is not None]
    first = supported[0] if supported else account.logins[0]
    return TransferAccount(
        key=account.key,
        name=account.name,
        color=account.color,
        vendor_id=accounts.vendor_of(first.provider),
        provider=first.provider,
        logins=[_login(opened, login) for login in account.logins],
        proxy=TransferProxy(key=proxy.key, name=proxy.name, exit=proxy.exit, here=known.get(proxy.key))
        if proxy
        else None,
        timezone=timezone,
        locale=locale,
        here=here.id if here else None,
        here_name=here.name if here else None,
        problem=None if supported else reason("provider_missing"),
    )


def _login(opened: Opened, login: Login) -> TransferLogin:
    found = registry.get(login.provider)
    return TransferLogin(
        provider=login.provider,
        use=found.descriptor.use if found else None,
        email=login.email,
        plan=login.plan,
        sign_in=_sign_in(opened, login),
    )


def _sign_in(opened: Opened, login: Login) -> Literal["carried", "key", "needed", "used"]:
    now = utcnow()
    if opened.carried(login, now):
        return "carried"
    if login.api_key:
        return "key"
    return "used" if opened.used(login, now) else "needed"


def _region(account: Account, exit: ProxyExit | None, seen: Seen) -> tuple[str | None, str | None]:
    """What a website is told: the chosen one; ``None``: that of the exit; ``device``: the computer's."""

    def pick(name: Literal["timezone", "locale"]) -> str | None:
        chosen = account.environment.get(name)
        if isinstance(chosen, str) and chosen != "device":
            return chosen[:64]
        return getattr(exit, name) if chosen is None and exit is not None else getattr(seen, name)

    return pick("timezone"), pick("locale")


# ------------------------------------------------------------------ before and here


@dataclass(frozen=True, slots=True)
class Way:
    """How the accounts with this proxy would go out from here."""

    endpoint: ProxyEndpoint | None
    """To be asked; ``None``: ``exit`` or ``problem`` says all there is."""
    exit: ProxyExit | None = None
    latency_ms: int | None = None
    problem: Reason | None = None


@dataclass(frozen=True, slots=True)
class Plan:
    """All that is needed from the database, so that no session is open while proxies are asked."""

    accounts: list[Account]
    ways: dict[str | None, Way]
    """By the proxy's key in the file; ``None``: the direct way."""
    chosen: Way | None
    """One way for all accounts."""
    proxies: dict[str, Proxy]
    seen: Seen


def plan(
    session: Session, ctx: WorkspaceContext, box: SecretBox, content: Content, data: TransferCheck
) -> Plan:
    wanted = set(data.accounts)
    chosen = [a for a in content.accounts if a.key in wanted]
    by_key = {p.key: p for p in content.proxies}
    ways: dict[str | None, Way] = {None: Way(None)}
    way: Way | None = None
    if data.proxy == "own":
        for key in {a.proxy for a in chosen if a.proxy}:
            ways[key] = _own(by_key[key])
    else:
        way = _here(session, ctx, box, data.proxy)
    usual = devices.usual(session, ctx) if data.device_id is None else None
    device_id = usual.id if usual is not None else data.device_id
    seen = environment.seen(session, ctx.workspace_id, device_id, None)
    return Plan(chosen, ways, way, by_key, Seen.model_validate(seen))


def _own(proxy: Proxy) -> Way:
    if is_local(proxy.host):
        # A proxy program of the other computer. Whether this one has the same is seen when it is added.
        return Way(None, problem=reason("transfer_proxy_local"))
    return Way(ProxyEndpoint(proxy.kind, proxy.host, proxy.port, proxy.username, proxy.password))


def _here(session: Session, ctx: WorkspaceContext, box: SecretBox, proxy_id: uuid.UUID) -> Way:
    """A proxy of this workspace: what its last check found, or a new one."""
    row = proxies.visible(session, ctx, proxy_id)
    [out] = proxies.show(session, ctx.workspace_id, [row])
    if out.state == "ok" and out.exit is not None:
        return Way(None, out.exit, out.latency_ms)
    if out.device_id is not None:  # only that computer can ask it, and the proxies page tells the answer
        return Way(None, out.exit, out.latency_ms, out.error)
    return Way(proxies.endpoint_of(row, box))


def compare(plan: Plan, ask: Ask) -> list[AccountCheck]:
    """Ask the proxies (at the same time) and put the answers next to what the file says."""
    ways: dict[str | None, Way] = {"": plan.chosen} if plan.chosen else dict(plan.ways)
    pool = ThreadPoolExecutor(AT_ONCE, thread_name_prefix="transfer-check")
    asked = {key: pool.submit(_asked, way, ask) for key, way in ways.items()}
    wait(asked.values(), timeout=PATIENCE)
    pool.shutdown(wait=False, cancel_futures=True)
    known = {
        key: answer.result()
        if answer.done() and not answer.cancelled()
        else Way(None, problem=reason("proxy_timeout"))
        for key, answer in asked.items()
    }
    return [_check(a, plan, known["" if plan.chosen else a.proxy]) for a in plan.accounts]


def _asked(way: Way, ask: Ask) -> Way:
    if way.endpoint is None:
        return way
    with hiding(way.endpoint.password, way.endpoint.username):
        result = ask(way.endpoint)
    if result.error is not None:
        return Way(None, None, None, reason(result.error.code))
    if result.exit is None:
        return Way(None, None, result.latency_ms, reason("exit_unknown"))
    return Way(None, ProxyExit(**asdict(result.exit)), result.latency_ms)


def _check(account: Account, plan: Plan, way: Way) -> AccountCheck:
    proxy = plan.proxies.get(account.proxy or "")
    before, here = proxy.exit if proxy else None, way.exit
    direct = account.proxy is None and plan.chosen is None
    if before is None and account.seen.exit_ip:
        before = ProxyExit(
            ip=account.seen.exit_ip, country=None, city=None, isp=None, timezone=None, locale=None
        )
    zone_before, language_before = _region(account, before, account.seen)
    zone_here, language_here = _region(account, here, plan.seen)
    return AccountCheck(
        key=account.key,
        direct=direct,
        exit_before=before,
        exit_here=here,
        latency_ms=way.latency_ms,
        exit_verdict=_verdict(before.ip if before else None, here.ip if here else None),
        country_changed=bool(
            before and here and before.country and here.country and before.country != here.country
        ),
        problem=way.problem,
        rows=[
            _row("timezone", zone_before, zone_here),
            _row("locale", language_before, language_here),
            *_hardware(account.seen, plan.seen),
        ],
    )


def _verdict(before: str | None, here: str | None) -> Literal["same", "changed", "unknown"]:
    if before is None or here is None:
        return "unknown"
    return "same" if before == here else "changed"


def _row(item: Literal["timezone", "locale"], before: str | None, here: str | None) -> CheckRow:
    return CheckRow(item=item, before=before, here=here, verdict=_verdict(before, here))


def _hardware(before: Seen, here: Seen) -> list[CheckRow]:
    """The computer's own values. They are read on a page of ours and put side by side; nothing makes them
    alike."""
    out: list[CheckRow] = []
    items: tuple[tuple[Literal["system", "browser", "webgl", "canvas"], tuple[str, ...]], ...] = (
        ("system", ("system",)),
        ("browser", ("browser",)),
        ("webgl", ("webgl_renderer", "webgl_hash")),
        ("canvas", ("canvas_hash",)),
    )
    for item, names in items:
        old = " · ".join(v for n in names if (v := getattr(before, n)))
        new = " · ".join(v for n in names if (v := getattr(here, n)))
        verdict = "unknown" if not old or not new else "same" if old == new else "different"
        out.append(CheckRow(item=item, before=old or None, here=new or None, verdict=verdict))
    return out
