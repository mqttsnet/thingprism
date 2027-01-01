"""Starting OpenCode in a terminal. It works in the folder it is started in."""

import json

from ..base import LaunchPlan, LaunchRequest, ToolFailed
from ..reasons import reason
from .config_switch import OURS, entry

SETTINGS = "OPENCODE_CONFIG_CONTENT"
"""Settings for one start. They are read after those of the user and of the project and win over them; only
what an organisation has set for its computers comes later (https://opencode.ai/docs/config, and in 2.7.0
``packages/core/src/config.ts``)."""

SINCE = (2,)
"""Version 1 comes from another package, ``opencode-ai``, which still gets versions of its own."""


class OpenCodeLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        """An account gets a server of its own: the shared one in the background has other sign-ins. Without
        an account it is the user's own OpenCode and starts the way they are used to."""
        here = request.version()
        if here and here < SINCE:  # it knows nothing of what follows, and would show its help and end
            shown = ".".join(map(str, here))
            raise ToolFailed(reason("tool_needs_newer", tool="OpenCode", here=shown, needed="2"))
        alone = ("--standalone",) if request.homes.account is not None else ()
        env, service = {}, request.service
        if service is not None:
            ours = entry(service.protocol, service.base_url, service.api_key, service.model)
            env[SETTINGS] = json.dumps({"provider": {OURS: ours}, "model": f"{OURS}/{service.model}"})
        return LaunchPlan(args=(*alone, *request.args), env=env)
