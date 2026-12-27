"""The desktop app, called Cursor until November 2026. Its official pages name neither a folder for each
account nor a switch for one; a switch is only in the forum, as a workaround. Until that has been tried it
could show the wrong account, so it is not offered."""

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram

register_reasons(
    {
        "grok_desktop_unproven": (
            "官方没有说明 Grok Build 桌面版（原 Cursor）怎么按账号分开，还没有测过",
            "How to keep accounts apart in the Grok Build app (formerly Cursor) is not documented and "
            "has not been tried yet",
        )
    }
)
register_hints({"grok_desktop_unproven": ("现在先用命令行打开", None)})

DESKTOP = DesktopProgram(unproven="grok_desktop_unproven")
