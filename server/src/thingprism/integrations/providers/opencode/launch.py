"""Starting OpenCode in a terminal. It works in the folder it is started in."""

from ..base import LaunchPlan, LaunchRequest


class OpenCodeLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        """An account gets a server of its own: the shared one in the background has other sign-ins. Without
        an account it is the user's own OpenCode and starts the way they are used to."""
        alone = ("--standalone",) if request.homes.account is not None else ()
        return LaunchPlan(args=(*alone, *request.args))
