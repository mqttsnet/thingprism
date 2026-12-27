"""What open pages hear about environments: that of a sign-in only its person does, who alone has it in
their list. The ID by itself would already tell the others that there is one, and when it is used."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.live_rows import follow_with
from thingprism.modules.accounts.service import Account

from .models import AccountEnvironment, EnvironmentPlace

WHAT, READ = "environments", "accounts.read"


def _changed(session: Session, row: AccountEnvironment | EnvironmentPlace) -> None:
    device_id = getattr(row, "device_id", None)
    if row.identity_id is None:  # the computer itself
        live.changed(session, row.workspace_id, WHAT, device_id, permission=READ, device_id=device_id)
        return
    owners = select(Account.owner_id).where(Account.identity_id == row.identity_id).limit(1)
    for person in session.scalars(owners).all():  # none: it goes with its account, which says so itself
        live.changed(
            session, row.workspace_id, WHAT, row.identity_id,
            permission=READ, user_id=person, device_id=device_id,
        )  # fmt: skip


follow_with(AccountEnvironment, _changed)
follow_with(EnvironmentPlace, _changed, quiet={"opened_at"})
