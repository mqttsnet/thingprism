"""Amounts as services report them. They are shown and compared, never added up or converted."""

from datetime import datetime
from decimal import ROUND_DOWN, Decimal, InvalidOperation

from ..base import QuotaReading, QuotaWindow

SOURCE = "balance"
SIGNS = {"CNY": "¥", "USD": "$"}


def number(value: object) -> Decimal:
    """Raises ``ValueError`` for anything that is no amount."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ValueError("no amount")
    try:
        found = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("no amount") from None
    if not found.is_finite():
        raise ValueError("no amount")
    return found


def money(amount: Decimal, currency: str) -> str:
    """``¥18.20``. Cut and not rounded: never more than there is."""
    cut = abs(amount).quantize(Decimal("0.01"), ROUND_DOWN)
    return f"{'-' if amount < 0 and cut else ''}{SIGNS.get(currency, currency + ' ')}{cut}"


def reading(amount: Decimal | None, currency: str, now: datetime) -> QuotaReading:
    """``None``: there is no limit to speak of."""
    if amount is None:
        return QuotaReading(source=SOURCE, observed_at=now)
    window = QuotaWindow(kind="credits", amount=money(amount, currency))
    return QuotaReading(windows=[window], balance=float(amount), source=SOURCE, observed_at=now)
