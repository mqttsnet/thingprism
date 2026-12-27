"""Starting Grok in a terminal. It works in the folder it is started in."""

from ..base import LaunchPlan, LaunchRequest


class GrokLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        resume = ("--resume", request.resume) if request.resume else ()
        # A key counts only where nobody is signed in, and an account with a key has no sign-in.
        env = {"XAI_API_KEY": request.api_key} if request.api_key else {}
        return LaunchPlan(args=(*resume, *request.args), env=env)
