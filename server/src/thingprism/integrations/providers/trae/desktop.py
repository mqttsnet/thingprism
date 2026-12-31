"""TRAE desktop IDE metadata (not yet verified for multi-account desktop isolation)."""

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram

register_reasons(
    {
        "trae_desktop_unproven": (
            "TRAE 桌面版的多账号隔离还没有真机实测，暂未开放多开",
            "Multi-account isolation for the TRAE desktop app has not been verified yet",
        )
    }
)
register_hints({"trae_desktop_unproven": ("现在先用命令行打开", None)})

DESKTOP = DesktopProgram(
    macos=("TRAE.app", "TRAE CN.app"),
    windows=("Trae\\Trae.exe", "TRAE\\TRAE.exe"),
    default_data={
        "macos": "~/Library/Application Support/Trae",
        "windows": "%APPDATA%\\Trae",
    },
    sign_in_in_window_data=True,
    unproven="trae_desktop_unproven",
)
