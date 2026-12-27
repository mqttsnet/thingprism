"""Starting Kimi Code in a terminal. It works in the folder it is started in."""

from ..base import LaunchPlan, LaunchRequest


class KimiLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        resume = ("--session", request.resume) if request.resume else ()
        return LaunchPlan(args=(*resume, *request.args))
