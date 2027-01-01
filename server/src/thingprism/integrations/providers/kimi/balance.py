"""What is left at Kimi's open platform (https://platform.kimi.com/docs/api/balance, and the same on
platform.kimi.ai). The two are apart: each has its own keys and its own currency."""

from datetime import datetime

from ..base import AskService, QuotaReading
from ..common.money import number, reading

CURRENCIES = {"api.moonshot.cn": "CNY", "api.moonshot.ai": "USD"}


class KimiBalance:
    hosts = tuple(CURRENCIES)

    def read(self, host: str, ask: AskService, now: datetime) -> QuotaReading:
        data = ask("/v1/users/me/balance")["data"]
        return reading(number(data["available_balance"]), CURRENCIES[host], now)
