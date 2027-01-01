"""What is left of a key at ThingRoute.

It runs New API, whose address for this is open to every key (``/api/usage/token/``, read in
QuantumNous/new-api v1.0.0-rc.52, ``controller/token.go``). It answers in units; how the site turns them into
the amounts of its own pages is public (``/api/status``) and asked each time. The account's balance comes
with it only where the owner has allowed that for the key."""

from datetime import datetime
from decimal import Decimal

from ..base import AskService, QuotaReading
from ..common.money import number, reading


class ThingRouteBalance:
    hosts = ("thingroute.com",)

    def read(self, host: str, ask: AskService, now: datetime) -> QuotaReading:
        data = ask("/api/usage/token/")["data"]
        units = [] if data["unlimited_quota"] else [number(data["total_available"])]
        if account := data.get("user_quota"):
            units.append(number(account["total_available"]))
        if not units:
            return reading(None, "", now)
        each, currency = _unit(ask)
        return reading(min(units) * each, currency, now)  # whichever is used up first ends it


def _unit(ask: AskService) -> tuple[Decimal, str]:
    site = ask("/api/status", signed=False)["data"]
    per_unit = number(site["quota_per_unit"])
    if per_unit <= 0:
        raise ValueError("no unit")
    match site["quota_display_type"]:
        case "USD":
            return 1 / per_unit, "USD"
        case "CNY":
            return number(site["usd_exchange_rate"]) / per_unit, "CNY"
        case other:
            raise ValueError(f"shown as {other}")
