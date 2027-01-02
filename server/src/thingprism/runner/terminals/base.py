"""What a terminal is to us: a name, whether it is there, and how to make it run one script.

Every module of a system only lists its terminals. Commands are built as lists, never as text for
a shell to take apart again; where a terminal insists on text (AppleScript, ``sh -c``) the only
thing in it is the path of our own script, which holds everything else.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from thingprism.integrations.providers.base import Machine

Command = Callable[[Path, Machine], list[str]]
"""``(script, machine) -> command`` that opens a new window and runs the script in it."""


@dataclass(frozen=True, slots=True)
class Terminal:
    id: str
    name: str
    installed: Callable[[Machine], bool]
    command: Command


def powershell_quoted(text: str) -> str:
    """One word for PowerShell, whatever is in it."""
    return "'" + text.replace("'", "''") + "'"


def single_quoted(text: str) -> str:
    """One word for a POSIX shell, whatever is in it."""
    return "'" + text.replace("'", "'\\''") + "'"
