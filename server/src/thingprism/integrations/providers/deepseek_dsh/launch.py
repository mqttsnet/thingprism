"""Starting DeepSeek Harness CLI in a terminal inside the chosen project directory."""

from ..base import LaunchPlan, LaunchRequest


class DeepSeekDshLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        env: dict[str, str] = {}
        if request.api_key:
            env["DEEPSEEK_API_KEY"] = request.api_key
            if request.base_url:
                env["DEEPSEEK_BASE_URL"] = request.base_url
        return LaunchPlan(args=tuple(request.args), env=env)
