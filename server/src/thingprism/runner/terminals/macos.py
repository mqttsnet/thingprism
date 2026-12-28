"""Terminals on macOS.

Terminal.app is handed the script to open, which needs no permission. iTerm2 and Ghostty can only be
told to run something in a new window by AppleScript; macOS asks once whether that is allowed. The
scripts and the switches are adapted from CC Switch (MIT, farion1231/cc-switch,
``commands/terminal_launch.rs``).
"""

from pathlib import Path

from thingprism.integrations.providers.base import Machine

from .base import Command, Terminal, single_quoted

ITERM = """set runner to {command}
tell application "iTerm"
    activate
    set opened to (create window with default profile)
    tell current session of opened to write text runner
end tell"""
GHOSTTY = """set runner to {command}
if application "Ghostty" is running then
    tell application "Ghostty"
        activate
        new window with configuration {{command:runner}}
    end tell
else
    do shell script "open -na Ghostty --args --quit-after-last-window-closed=true " & ¬
        quoted form of ("--initial-command=" & runner)
end if"""


def apple_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _app(name: str, machine: Machine) -> bool:
    return any((folder / f"{name}.app").is_dir() for folder in machine.app_dirs)


def _apple_script(template: str, prefix: str = "") -> Command:
    def command(script: Path, _machine: Machine) -> list[str]:
        line = f"{prefix}sh {single_quoted(str(script))}"
        return ["/usr/bin/osascript", "-e", template.format(command=apple_text(line))]

    return command


def _open_app(app: str, *switches: str) -> Command:
    def command(script: Path, _machine: Machine) -> list[str]:
        # The path inside ``sh -c``: as a word of its own ``open`` might open it as a document.
        run = ["sh", "-c", f"exec sh {single_quoted(str(script))}"]
        return ["/usr/bin/open", "-na", app, "--args", *switches, *run]

    return command


TERMINALS = (
    Terminal(
        "terminal",
        "终端",
        lambda _machine: True,
        lambda script, _machine: ["/usr/bin/open", "-a", "Terminal", str(script)],
    ),
    Terminal("iterm2", "iTerm2", lambda m: _app("iTerm", m), _apple_script(ITERM, "exec ")),
    Terminal("ghostty", "Ghostty", lambda m: _app("Ghostty", m), _apple_script(GHOSTTY)),
    Terminal("kitty", "kitty", lambda m: _app("kitty", m), _open_app("kitty")),
    Terminal("wezterm", "WezTerm", lambda m: _app("WezTerm", m), _open_app("WezTerm", "start", "--")),
    Terminal("alacritty", "Alacritty", lambda m: _app("Alacritty", m), _open_app("Alacritty", "-e")),
)
