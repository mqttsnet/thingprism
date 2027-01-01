"""What is left of a plan at MiniMax (https://platform.minimax.cn/docs/m-plan/usage-rules, and the same on
platform.minimax.io). A key that is paid by use has no plan: then the service refuses, which is no error."""

from datetime import UTC, datetime
from typing import Any, Literal

from ..base import AskService, QuotaReading, QuotaWindow
from ..common.money import SOURCE, number

NO_LIMIT = 3
NO_PLAN = 1003
"""This key is not one of a plan."""


class MiniMaxPlan:
    hosts = ("api.minimax.cn", "api.minimax.io")

    def read(self, host: str, ask: AskService, now: datetime) -> QuotaReading:
        answer = ask("/backend/account/token_plan/remains_percent")
        code = answer["base_resp"]["status_code"]
        if code == NO_PLAN:
            return QuotaReading(source=SOURCE, observed_at=now)
        if code != 0:
            raise ValueError(f"status {code}")
        plan = next(entry for entry in answer["model_remains"] if entry["model_name"] == "general")
        windows = [
            _window(plan, "five_hour", "current_interval", "end_time"),
            _window(plan, "week", "current_weekly", "weekly_end_time"),
        ]
        return QuotaReading(windows=[w for w in windows if w is not None], source=SOURCE, observed_at=now)


def _window(
    plan: dict[str, Any], kind: Literal["five_hour", "week"], name: str, ends: str
) -> QuotaWindow | None:
    if plan[f"{name}_status"] == NO_LIMIT:
        return None
    total, used = (number(str(plan[f"{name}_{what}_percent"]).rstrip("%")) for what in ("total", "used"))
    left = round((total - used) / total * 100) if total else 0
    resets_at = datetime.fromtimestamp(plan[ends] / 1000, UTC)
    return QuotaWindow(kind=kind, remaining=min(max(left, 0), 100), resets_at=resets_at)
