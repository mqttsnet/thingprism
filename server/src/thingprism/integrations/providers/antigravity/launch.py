"""Starting ``agy`` in a terminal."""

from ..base import LaunchPlan, LaunchRequest


class AntigravityLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        resume = ("--conversation", request.resume) if request.resume else ()
        return LaunchPlan(args=(*resume, *request.args))
