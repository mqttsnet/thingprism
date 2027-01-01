"""What is left of an API key, for the services that say it (``providers.base.Balance``).

The server asks by itself, since there is no program on a computer that would. It asks the vendor's own
address only, through the account's proxy or not at all, and seldom: a balance changes slowly, and some
services let nobody ask often. What comes back is kept like any other quota (``quota``): a failure leaves the
numbers that were there, with their time.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError
from thingprism.core.redact import hiding
from thingprism.integrations.llm import balances
from thingprism.integrations.providers.base import Balance, ProviderKind, QuotaReading
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.web import Outbound
from thingprism.modules.proxies import service as proxies

from . import quota, service
from .models import Account, QuotaState
from .schemas import AccountStatus

AGAIN = timedelta(minutes=3)
"""When one is asked once more that nothing has come back for."""


@dataclass(frozen=True, slots=True)
class Question:
    """All there is to know for asking, without the database."""

    account_id: uuid.UUID
    sealed: str
    """Which key it is about: by the time of the answer it may be another."""
    balance: Balance
    host: str
    key: str = field(repr=False)
    proxy: ProxyEndpoint | None


def host_of(row: Account) -> str | None:
    """Where this account can be asked; ``None``: nowhere."""
    found = registry.get(row.provider) if row.kind == ProviderKind.API else None
    return balances.host_of(found.balance, row.base_url) if found is not None else None


def due(session: Session, now: datetime, limit: int) -> list[uuid.UUID]:
    """Keys that work and have not been asked about for a while, those in use first."""
    told = [p.id for p in registry.all() if p.balance is not None]
    rows = session.scalars(
        select(Account)
        .outerjoin(QuotaState, QuotaState.account_id == Account.id)
        .where(
            Account.kind == ProviderKind.API.value,
            Account.provider.in_(told),
            Account.draft.is_(False),
            Account.paused.is_(False),
            Account.secret_sealed.is_not(None),
            Account.status == AccountStatus.OK.value,
            or_(QuotaState.account_id.is_(None), QuotaState.next_at.is_(None), QuotaState.next_at <= now),
        )
        .order_by(Account.last_used_at.desc().nulls_last(), Account.id)
        .limit(200)
    )
    return [row.id for row in rows if host_of(row) is not None][:limit]


def question(session: Session, row: Account, box: SecretBox, now: datetime) -> Question | None:
    """``None``: it cannot be asked now. An account with a proxy is never asked without it."""
    found, host = registry.get(row.provider), host_of(row)
    if found is None or found.balance is None or host is None or row.secret_sealed is None:
        return None
    quota.asked(session, row.workspace_id, row.id, now, now + AGAIN)
    if service.proxy_problems(session, [row]).get(row.id) is not None:
        return None
    try:
        key = service.secret(session, box, row.id)
        proxy = proxies.endpoint(session, box, row.proxy_id) if row.proxy_id is not None else None
    except AppError:
        return None
    return Question(row.id, row.secret_sealed, found.balance, host, key, proxy)


def ask(asked: Question, outbound: Outbound, now: datetime) -> QuotaReading:
    with hiding(asked.key):
        return balances.read(
            asked.balance,
            asked.host,
            asked.key,
            asked.proxy,
            now,
            addresses=outbound.addresses,
            transport=outbound.transport,
        )


def keep(session: Session, asked: Question, reading: QuotaReading, now: datetime) -> None:
    row = session.get(Account, asked.account_id, populate_existing=True)
    if row is not None and row.secret_sealed == asked.sealed and host_of(row) == asked.host:
        service.record_quota(session, row.id, reading, now)


def read_now(session: Session, row: Account, box: SecretBox, outbound: Outbound, now: datetime) -> None:
    """For somebody who has pressed 刷新."""
    asked = question(session, row, box, now)
    session.commit()  # the service may take its time: nobody waits for the database meanwhile
    if asked is not None:
        keep(session, asked, ask(asked, outbound, now), now)


def round_of(
    factory: sessionmaker[Session], box: SecretBox, outbound: Outbound, now: datetime, limit: int
) -> int:
    """One round of the keeper. Nothing of the database is held while a service takes its time."""
    with factory() as session:
        waiting = due(session, now, limit)
    for account_id in waiting:
        with factory.begin() as session:
            row = session.get(Account, account_id)
            asked = question(session, row, box, now) if row is not None else None
        if asked is None:
            continue
        reading = ask(asked, outbound, now)
        with factory.begin() as session:
            keep(session, asked, reading, now)
    return len(waiting)
