"""DeepSeek Harness desktop app metadata (not yet verified for multi-account desktop isolation)."""

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram

register_reasons(
    {
        "deepseek_dsh_desktop_unproven": (
            "DeepSeek Harness 桌面版的多账号隔离还没有真机实测，暂未开放多开",
            "Multi-account isolation for the DeepSeek Harness desktop app has not been verified yet",
        )
    }
)
register_hints({"deepseek_dsh_desktop_unproven": ("现在先用命令行打开", None)})

DESKTOP = DesktopProgram(
    macos=("DeepSeek Harness.app", "DeepSeek.app"),
    windows=("DeepSeek Harness\\DeepSeek Harness.exe", "DeepSeek\\DeepSeek.exe"),
    default_data={
        "macos": "~/.dsh",
        "windows": "%USERPROFILE%\\.dsh",
    },
    sign_in_in_window_data=True,
    unproven="deepseek_dsh_desktop_unproven",
)
