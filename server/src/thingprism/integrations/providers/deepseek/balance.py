"""What is left at DeepSeek (https://api-docs.deepseek.com/api/get-user-balance)."""

from datetime import datetime

from ..base import AskService, QuotaReading, QuotaWindow
from ..common.money import SOURCE, money, number, reading


class DeepSeekBalance:
    hosts = ("api.deepseek.com",)

    def read(self, host: str, ask: AskService, now: datetime) -> QuotaReading:
        """One entry for each currency. Somebody with both has two amounts, which are no sum."""
        found = [(e["currency"], number(e["total_balance"])) for e in ask("/user/balance")["balance_infos"]]
        if not found:
            raise ValueError("no amount")
        some = [each for each in found if each[1]] or found[:1]
        if len(some) == 1:
            ((currency, amount),) = some
            return reading(amount, currency, now)
        text = " · ".join(money(amount, currency) for currency, amount in some)
        return QuotaReading(
            windows=[QuotaWindow(kind="credits", amount=text)],
            balance=float(max(amount for _, amount in some)),  # low is when each of them is
            source=SOURCE,
            observed_at=now,
        )
