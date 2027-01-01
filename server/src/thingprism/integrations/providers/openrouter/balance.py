"""What is left of a key at OpenRouter (https://openrouter.ai/docs/api-reference/limits).

Only the limit of this key: the balance of the account takes a management key, which nobody should have to
hand over for a number. A key without a limit has nothing to show."""

from datetime import datetime

from ..base import AskService, QuotaReading
from ..common.money import number, reading


class OpenRouterBalance:
    hosts = ("openrouter.ai",)

    def read(self, host: str, ask: AskService, now: datetime) -> QuotaReading:
        data = ask("/api/v1/key")["data"]
        left = data["limit_remaining"]
        return reading(None if left is None else number(left), "USD", now)
