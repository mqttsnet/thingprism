"""Starting ``gemini`` in a terminal inside the chosen project directory."""

from ..base import LaunchPlan, LaunchRequest


class GeminiLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        return LaunchPlan(args=tuple(request.args))
