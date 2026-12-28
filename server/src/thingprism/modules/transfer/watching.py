"""What open pages hear about sign-ins on their way, without reloading. Only the person whose they are."""

from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.live_rows import follow

from .models import SignInMove

READ = "accounts.read"

follow(SignInMove, "moves", permission=READ, user_id=lambda row: row.started_by)


def answered(session: Session, move: SignInMove) -> None:
    """A computer has done, or not, what it was asked to: nothing is written about that in the move."""
    live.changed(session, move.workspace_id, "moves", move.id, permission=READ, user_id=move.started_by)
