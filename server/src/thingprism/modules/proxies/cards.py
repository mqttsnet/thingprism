"""How a notification or a to-do shows a proxy, and what happens to the accounts behind it."""

from datetime import datetime

from thingprism.core.schemas import Reason
from thingprism.modules.notifications.schemas import Card, CardAction
from thingprism.modules.notifications.service import lines

from .models import Proxy
from .reasons import reason


def card(row: Proxy, line: Reason, action: CardAction) -> Card:
    return Card(kind="proxy", name=row.name, line=line, actions=[action])


def down(row: Proxy, count: int, backup: Proxy | None) -> Card:
    """``count``: how many accounts use it. ``backup``: the one that stands in for it, if one does."""
    if not count:
        line = reason("line_proxy_down_unused")
    elif backup is not None:
        line = reason("line_proxy_stands_in", count=count, backup=backup.name)
    else:
        line = reason("line_proxy_down", count=count)
    return card(row, line, CardAction(do="change_proxy"))


def moved(row: Proxy, count: int, before: str | None) -> Card:
    """``before``: the country it came out in."""
    after = (row.pending_exit or {}).get("country")
    if not count:
        line = reason("line_proxy_moved_unused")
    elif before and after:
        line = reason("line_proxy_moved", from_country=before, to_country=str(after), count=count)
    else:
        line = reason("line_proxy_moved_unknown", count=count)
    return card(row, line, CardAction(do="check_exit"))


def ends(row: Proxy, now: datetime) -> Card:
    days = (row.expires_on - now.date()).days if row.expires_on is not None else 0
    return card(row, lines.ends(days), CardAction(do="look"))
