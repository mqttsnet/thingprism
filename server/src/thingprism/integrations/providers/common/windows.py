"""Quoting for the Windows command processor, the one place where it is unavoidable.

Tools installed with npm are ``.cmd`` files. Windows runs those through ``cmd.exe``, which reads
``&``, ``|``, ``%``, ``^`` and quotes in the arguments as its own syntax: an unescaped folder name
like ``R&D 100%`` would run something else. The rules follow cross-spawn (MIT), which npm uses.
"""

import re
from collections.abc import Sequence
from pathlib import Path

_META = re.compile(r'([()\][%!^"`<>&|;, *?])')


def quote_argument(value: str) -> str:
    """One argument as the C runtime of a Windows program parses it."""
    value = re.sub(r'(\\*)"', r'\1\1\\"', value)
    value = re.sub(r"(\\*)$", r"\1\1", value)
    return f'"{value}"'


def quote_for_shim(value: str) -> str:
    """One argument for a ``.cmd`` file. Escaped twice: the file hands its arguments on with ``%*``,
    and the command processor reads them again there."""
    escaped = _META.sub(r"^\1", quote_argument(value))
    return _META.sub(r"^\1", escaped)


def shim_command(program: Path, args: Sequence[str]) -> str:
    """The whole command line that runs a ``.cmd`` or ``.bat`` file with exactly these arguments."""
    for value in (str(program), *args):
        if "\n" in value or "\r" in value or "\0" in value:
            # The command processor ends the line there: whatever follows would be a new command.
            raise ValueError("line breaks cannot be passed to a .cmd file")
    line = " ".join([_META.sub(r"^\1", str(program)), *(quote_for_shim(a) for a in args)])
    return f'cmd.exe /d /s /c "{line}"'
