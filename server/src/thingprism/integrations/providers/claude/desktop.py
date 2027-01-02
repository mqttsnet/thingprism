"""The Claude desktop app: chat, and Claude Code in its Code tab.

Built, but switched off until it has been tried with the real app (``unproven``). What is known and
what is assumed:

- Like every Electron app it takes ``--user-data-dir``; the sign-in, the settings and
  ``claude_desktop_config.json`` (its MCP servers) are in there. ``CLAUDE_CONFIG_DIR`` goes along for
  the Code tab, so that it works in the account's own directory.
- Signing in ends with a ``claude://`` link, which the system gives to any open Claude window. A new
  space therefore signs in alone, and is best signed in with the code from the mail, which needs no link.
- The argument is not documented by Anthropic. Two other projects use it every day on macOS, and have tried it
  on Windows 11 and Ubuntu (jackson-cmd/claude-multi-desktop, realiti4/claude-swap). Should a version pass
  over it, the window is closed again (``spaces.took``).
- ``config.json`` notes the id of the account that was signed in last. Only that id is read, to see
  whether the right account came back. Assumed from the app's behaviour, not documented: when it is
  not there, the window counts as not checked.
"""

from pathlib import Path

from thingprism.core.reasons import register_reasons
from thingprism.core.trace import register_hints

from ..base import DesktopProgram, Identity, StoreApp
from ..common.files import fingerprint, read_json

register_reasons(
    {
        "claude_desktop_unproven": "Claude 桌面版多开已经做好，还在等真机实测，测过就会打开",
        "claude_desktop_sign_in": "请在打开的窗口里用邮箱登录，选「用验证码登录」。"
        "不要点邮件里的链接，它可能打开另一个窗口",
    }
)
register_hints({"claude_desktop_unproven": ("现在先用命令行打开", None)})


def window_identity(user_data: Path) -> Identity | None:
    config = read_json(user_data / "config.json")
    account = config.get("lastKnownAccountUuid") if isinstance(config, dict) else None
    return Identity(key=fingerprint(account)) if isinstance(account, str) and account else None


DESKTOP = DesktopProgram(
    macos=("Claude.app",),
    windows=("AnthropicClaude\\claude.exe",),
    windows_store=StoreApp("Claude"),
    default_data={
        "macos": "~/Library/Application Support/Claude",
        "windows": "%APPDATA%\\Claude",
    },
    copyable=("claude_desktop_config.json", "window-state.json", "Claude Extensions"),
    sign_in_in_window_data=True,
    sign_in_alone=True,
    window_identity=window_identity,
    sign_in_hint="claude_desktop_sign_in",
    unproven="claude_desktop_unproven",
)
