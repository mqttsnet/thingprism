"""Terminals on Windows. The script is a PowerShell file; see ``instances/scripts.py``."""

from pathlib import Path

from thingprism.integrations.providers.base import Machine

from .base import Terminal

FLAGS = ("-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File")
"""``Bypass`` counts for this one file, which we wrote; the system's setting is not changed."""


def powershell(machine: Machine) -> str:
    """PowerShell 7 where installed, else the one that comes with Windows."""
    found = machine.find_command("pwsh")
    return str(found) if found else "powershell.exe"


def _in_terminal(script: Path, machine: Machine) -> list[str]:
    # ``;`` separates commands for Windows Terminal, also inside an argument.
    return ["wt.exe", "-w", "new", powershell(machine), *FLAGS, str(script).replace(";", "\\;")]


def _console(script: Path, machine: Machine) -> list[str]:
    return [powershell(machine), *FLAGS, str(script)]


TERMINALS = (
    Terminal(
        "windows-terminal", "Windows Terminal", lambda m: m.find_command("wt") is not None, _in_terminal
    ),
    Terminal("powershell", "PowerShell", lambda _machine: True, _console),
)
