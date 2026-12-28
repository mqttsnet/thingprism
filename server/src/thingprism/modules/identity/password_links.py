"""A link to choose a new password, for somebody who cannot sign in any more or never had one.

It goes to the address the user already has, and to nobody else: whoever asks for it on their behalf gets to
know that it was sent, not what it is. Only its digest is kept, for a day. It works once, and a password that
was changed in another way ends it too. The rows are those of the codes sent by mail."""

import math
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import TooManyRequests
from thingprism.core.security import new_token, token_digest

from .models import EmailCode

PURPOSE = "password"
VALID = timedelta(days=1)
RESEND = timedelta(seconds=60)
PER_HOUR = 5


def new(session: Session, email: str) -> tuple[str, datetime]:
    """The secret of a new link, and until when it works. The links before it end."""
    now = utcnow()
    lately = _lately(session, email, now - timedelta(hours=1))
    if lately and lately[0].created_at > now - RESEND:
        wait = math.ceil((lately[0].created_at + RESEND - now).total_seconds())
        raise TooManyRequests(
            f"刚发过一次，请 {wait} 秒后再发",
            code="link_cooldown",
            details={"retry_after": wait},
            params={"seconds": wait},
        )
    if len(lately) >= PER_HOUR:
        raise TooManyRequests("一小时内已经发了很多次，请过一会儿再发", code="link_limit")
    session.execute(delete(EmailCode).where(EmailCode.created_at < now - timedelta(days=1)))
    forget(session, email)
    token, until = new_token(), now + VALID
    session.add(EmailCode(email=email, purpose=PURPOSE, code_digest=token_digest(token), expires_at=until))
    session.flush()
    return token, until


def find(session: Session, token: str) -> EmailCode | None:
    return session.scalar(
        select(EmailCode).where(
            EmailCode.code_digest == token_digest(token),
            EmailCode.purpose == PURPOSE,
            EmailCode.expires_at > utcnow(),
        )
    )


def forget(session: Session, email: str) -> None:
    """The user has another password now. The links end; they still count for how often one is sent."""
    now = utcnow()
    for row in _lately(session, email, now - VALID):
        row.expires_at = min(row.expires_at, now)
    session.flush()


def _lately(session: Session, email: str, since: datetime) -> list[EmailCode]:
    """Newest first."""
    query = select(EmailCode).where(
        EmailCode.email == email, EmailCode.purpose == PURPOSE, EmailCode.created_at > since
    )
    return list(session.scalars(query.order_by(EmailCode.created_at.desc())))
