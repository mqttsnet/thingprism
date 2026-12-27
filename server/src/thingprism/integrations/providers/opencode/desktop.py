"""The desktop app (beta). How its sign-ins could be kept apart is not documented, so it is not offered."""

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram

register_reasons(
    {
        "opencode_desktop_unproven": (
            "官方没有说明 OpenCode 桌面版怎么按账号分开，还没有测过",
            "How to keep accounts apart in the OpenCode app is not documented and has not been tried yet",
        )
    }
)
register_hints({"opencode_desktop_unproven": ("现在先用命令行打开", None)})

DESKTOP = DesktopProgram(unproven="opencode_desktop_unproven")
