"""Starting Gemini CLI in a terminal inside the chosen project directory."""

from ..base import LaunchPlan, LaunchRequest


class GeminiLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        env: dict[str, str] = {}
        if request.api_key:
            env["GEMINI_API_KEY"] = request.api_key
            if request.base_url:
                env["GOOGLE_GEMINI_BASE_URL"] = request.base_url
        return LaunchPlan(args=tuple(request.args), env=env)
