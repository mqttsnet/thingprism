"""Starting WorkBuddy / CodeBuddy CLI in a terminal inside the chosen project directory."""

from ..base import LaunchPlan, LaunchRequest


class WorkBuddyLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        return LaunchPlan(args=tuple(request.args))
