"""What open pages hear about accounts, without reloading. It is said where the rows are written
(``core.live_rows``), so every way an account changes is covered.

A sign-in is its person's, so nobody else hears of it: not that there is one, nor when it is used."""

from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.live_rows import follow, follow_with

from .models import Account, Cooldown, QuotaState, ResetUse, SignIn
from .schemas import AccountQuota

READ = "accounts.read"

follow(
    Account,
    "accounts",
    permission=READ,
    id=lambda row: row.identity_id,
    user_id=lambda row: row.owner_id,
    quiet={"last_used_at"},  # once a minute for every open window
    when=lambda row: not row.draft,
)
follow(SignIn, "sign_ins", permission="accounts.use", user_id=lambda row: row.started_by)


def _resting(session: Session, row: Cooldown | ResetUse) -> None:
    account = session.get(Account, row.account_id)
    if account is not None:  # else it is being deleted, which is told above
        live.changed(
            session, row.workspace_id, "accounts", row.account_id, permission=READ, user_id=account.owner_id
        )


def _quota(session: Session, row: QuotaState) -> None:
    account = session.get(Account, row.account_id)
    if account is not None:
        told = AccountQuota(account_id=row.account_id)
        live.tell(session, row.workspace_id, told, permission=READ, user_id=account.owner_id)


follow_with(Cooldown, _resting, quiet={"streak", "kind"})
follow_with(ResetUse, _resting)
follow_with(QuotaState, _quota, quiet={"asked_at", "next_at", "attempts", "confirm"})
