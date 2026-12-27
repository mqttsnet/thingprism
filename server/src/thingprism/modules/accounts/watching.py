"""What open pages hear about accounts, without reloading. It is said where the rows are written
(``core.live_rows``), so every way an account changes is covered."""

from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.live_rows import follow, follow_with

from .models import Account, Cooldown, QuotaState, SignIn
from .schemas import AccountQuota

READ = "accounts.read"

follow(
    Account,
    "accounts",
    permission=READ,
    id=lambda row: row.identity_id,
    quiet={"last_used_at"},  # once a minute for every open window
    when=lambda row: not row.draft,
)
follow(Cooldown, "accounts", permission=READ, id=lambda row: row.account_id, quiet={"streak", "kind"})
follow(SignIn, "sign_ins", permission="accounts.use", user_id=lambda row: row.started_by)


def _quota(session: Session, row: QuotaState) -> None:
    live.tell(session, row.workspace_id, AccountQuota(account_id=row.account_id), permission=READ)


follow_with(QuotaState, _quota, quiet={"asked_at", "next_at", "attempts", "confirm"})
