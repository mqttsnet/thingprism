"""Terminals on Linux, and Windows Terminal for a Linux inside Windows (WSL).

The switches differ in small ways that matter: ``-x`` takes the rest as a command where ``-e`` takes
one text. The table follows CC Switch (MIT, farion1231/cc-switch, ``commands/terminal_launch.rs``).
"""

from pathlib import Path

from thingprism.integrations.providers.base import Machine

from .base import Terminal


def _terminal(id: str, name: str, program: str, *switches: str) -> Terminal:
    def command(script: Path, machine: Machine) -> list[str]:
        return [str(machine.find_command(program) or program), *switches, "sh", str(script)]

    return Terminal(id, name, lambda m: m.find_command(program) is not None, command)


def _wsl(script: Path, machine: Machine) -> list[str]:
    distro = machine.environ.get("WSL_DISTRO_NAME", "")
    # ``--cd ~`` because wsl.exe would start in the folder Windows was in.
    return ["wt.exe", "-w", "new", "wsl.exe", "-d", distro, "--cd", "~", "--", "sh", str(script)]


TERMINALS = (
    Terminal(
        "windows-terminal",
        "Windows Terminal",
        lambda m: bool(m.environ.get("WSL_DISTRO_NAME")) and m.find_command("wt.exe") is not None,
        _wsl,
    ),
    # The user's own choice first, where the system knows it.
    _terminal("system", "系统默认终端", "xdg-terminal-exec"),
    _terminal("ptyxis", "Ptyxis", "ptyxis", "--new-window", "--"),
    _terminal("gnome-terminal", "GNOME 终端", "gnome-terminal", "--"),
    _terminal("kgx", "GNOME 控制台", "kgx", "--"),
    _terminal("konsole", "Konsole", "konsole", "-e"),
    _terminal("xfce4-terminal", "Xfce 终端", "xfce4-terminal", "-x"),
    _terminal("mate-terminal", "MATE 终端", "mate-terminal", "--"),
    _terminal("kitty", "kitty", "kitty"),
    _terminal("ghostty", "Ghostty", "ghostty", "-e"),
    _terminal("wezterm", "WezTerm", "wezterm", "start", "--"),
    _terminal("alacritty", "Alacritty", "alacritty", "-e"),
    _terminal("foot", "foot", "foot"),
    _terminal("terminator", "Terminator", "terminator", "-x"),
    _terminal("xterm", "xterm", "xterm", "-e"),
    _terminal("debian", "系统终端", "x-terminal-emulator", "-e"),
)
