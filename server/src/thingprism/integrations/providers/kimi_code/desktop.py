"""The desktop app. It uses the same directory as the command line tool, but its documentation does not say
whether it follows ``KIMI_CODE_HOME``. Until that has been tried it could show the wrong account, so it is
not offered."""

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram

register_reasons(
    {
        "kimi_code_desktop_unproven": (
            "官方没有说明 Kimi Code 桌面版怎么按账号分开，还没有测过",
            "How to keep accounts apart in the Kimi Code app is not documented and has not been tried yet",
        )
    }
)
register_hints({"kimi_code_desktop_unproven": ("现在先用命令行打开", None)})

DESKTOP = DesktopProgram(
    default_data={
        "macos": "~/Library/Application Support/kimi-code-app",
        "windows": "%APPDATA%\\kimi-code-app",
    },
    unproven="kimi_code_desktop_unproven",
)
