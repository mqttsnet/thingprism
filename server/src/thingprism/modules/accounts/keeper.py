"""The background thread of the accounts: has quotas read when it is time, and tidies up sign-ins.

A quota is read by the official program on the account's own computer. The keeper only asks; the answer
comes back as a device's result. It asks a few accounts at a time, those in use first, so that a
computer that wakes up is not flooded, and it never asks for an account that is switched off or signed
out: reading would not help, and could renew a sign-in somebody else is using.
"""

import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import ProviderKind, QuotaReading
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web import Outbound
from thingprism.modules.devices import service as devices

from . import balances, expiring, quota, resetting, service, sign_ins, using_resets
from .models import Account, QuotaState
from .schemas import AccountStatus

log = logging.getLogger("thingprism.accounts")

AT_ONCE = 4
"""Readings asked for per round."""
BALANCES_AT_ONCE = 2
"""The server waits for each of them itself."""
ANSWER_WITHIN = timedelta(minutes=3)


class AccountKeeper:
    def __init__(
        self,
        factory: sessionmaker[Session],
        *,
        box: SecretBox,
        outbound: Outbound,
        period: float = 15.0,
    ) -> None:
        self._factory = factory
        self._box = box
        self._outbound = outbound
        self._period = period
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="accounts", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self._period):
            try:
                self.tick(utcnow())
            except Exception:
                log.exception("account round failed")

    def tick(self, now: datetime) -> int:
        """One round. Returns how many readings were asked for."""
        with self._factory.begin() as session:
            sign_ins.sweep(session, now)
            expiring.tell(session, now)
            resetting.tell(session, now)
            due = due_accounts(session, now, AT_ONCE)
            for row in due:
                ask(session, row, self._box, now)
        self._try_keys()
        balances.round_of(self._factory, self._box, self._outbound, now, BALANCES_AT_ONCE)
        return len(due)

    def _try_keys(self) -> None:
        """Imported keys nobody has tried yet. Each in its own transaction, because asking a service
        takes a while."""
        with self._factory() as session:
            waiting = session.scalars(
                select(Account.id)
                .where(
                    Account.kind == ProviderKind.API.value,
                    Account.status == AccountStatus.UNKNOWN.value,
                    Account.status_reason.is_(None),
                    Account.draft.is_(False),
                    Account.paused.is_(False),
                )
                .limit(AT_ONCE)
            ).all()
        for account_id in waiting:
            with self._factory.begin() as session:
                row = session.get(Account, account_id)
                if row is None:
                    continue
                try:
                    sign_ins.recheck_key(session, row, self._box, outbound=self._outbound)
                except AppError as exc:
                    # Not the key's fault: say so and leave it to 刷新 instead of asking for ever.
                    row.status_reason = Reason(code=exc.code, text=exc.message, params=exc.params)


def readable(session: Session, row: Account) -> bool:
    """Whether a reading can be made at all: the provider reports quotas and the computer is there."""
    found = registry.get(row.provider)
    return (
        found is not None
        and "quota" in found.supports
        and row.device_id is not None
        and devices.online(session, row.device_id)
    )


def due_accounts(session: Session, now: datetime, limit: int) -> list[Account]:
    rows = session.scalars(
        select(Account)
        .outerjoin(QuotaState, QuotaState.account_id == Account.id)
        .where(
            Account.draft.is_(False),
            Account.paused.is_(False),
            Account.device_id.is_not(None),
            Account.status != AccountStatus.NEEDS_LOGIN.value,
            or_(QuotaState.account_id.is_(None), QuotaState.next_at.is_(None), QuotaState.next_at <= now),
        )
        .order_by(Account.last_used_at.desc().nulls_last(), Account.id)
        .limit(200)
    )
    due: list[Account] = []
    for row in rows:
        if len(due) == limit:
            break
        if readable(session, row):
            due.append(row)
    return due


def ask(session: Session, row: Account, box: SecretBox, now: datetime, *, by_person: bool = False) -> bool:
    """Have the account read now. False: that is not possible at the moment. ``by_person``: somebody has
    pressed 刷新 for this account; only then does its computer ask in a way the tool does not document."""
    if row.device_id is None or not readable(session, row):
        return False
    quota.asked(session, row.workspace_id, row.id, now, now + ANSWER_WITHIN)
    try:
        spec = service.tool_spec(session, box, row.id)
    except AppError as exc:  # its proxy is down, for example: the numbers stay as they are
        log.info("quota of %s not read: %s", row.id, exc.code)
        return False
    payload = spec.model_dump(mode="json") | {"asked": by_person}
    devices.send(session, row.device_id, "quota", payload, f"{row.id}@{now.timestamp():.3f}")
    return True


@devices.on_result("quota")
def _result(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    if ref is not None and ref.startswith(using_resets.REF):
        using_resets.told(session, ref, result)
        return
    account_id, _, asked = (ref or str(result.get("account_id") or "")).partition("@")
    if not account_id:
        return
    found = uuid.UUID(account_id)
    if asked and sign_ins.signed_in_since(session, found, datetime.fromtimestamp(float(asked), UTC)):
        quota.hurry(session, found, utcnow())  # it may be of whoever was signed in before
        return
    service.record_quota(session, found, QuotaReading.model_validate(result))
