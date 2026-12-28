"""Starting ``copilot`` in a terminal. It works in the folder it is started in."""

from ..base import LaunchPlan, LaunchRequest


class CopilotLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        # In one word: the value is optional, so behind a space it would be taken for something else.
        resume = (f"--resume={request.resume}",) if request.resume else ()
        return LaunchPlan(args=(*resume, *request.args))
