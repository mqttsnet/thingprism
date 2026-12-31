"""WorkBuddy desktop app metadata (not yet verified for multi-account desktop isolation)."""

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram

register_reasons(
    {
        "workbuddy_desktop_unproven": (
            "WorkBuddy 桌面版的多账号隔离还没有真机实测，暂未开放多开",
            "Multi-account isolation for the WorkBuddy desktop app has not been verified yet",
        )
    }
)
register_hints({"workbuddy_desktop_unproven": ("现在先用命令行打开", None)})

DESKTOP = DesktopProgram(
    macos=("WorkBuddy.app", "WorkBuddy AI.app"),
    windows=("WorkBuddy\\WorkBuddy.exe", "WorkBuddy AI\\WorkBuddy AI.exe"),
    default_data={
        "macos": "~/.workbuddy/app",
        "windows": "%USERPROFILE%\\.workbuddy\\app",
    },
    sign_in_in_window_data=True,
    unproven="workbuddy_desktop_unproven",
)
