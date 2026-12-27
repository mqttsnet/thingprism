"""Tools the user adds by a command: any AI that runs in a terminal, without a folder of its own here.

All of them are this one provider with other words in it. It can open windows, with a proxy and, when the
tool can be told by a variable where to keep its things, with a directory per account. What it cannot
know it does not claim: no quota, no conversations, no tokens, and nobody can say who is signed in.

The command is a program and fixed arguments. It is taken apart once, here, and started as a list. It
never passes through a shell, so nothing in it can start a second program.
"""

import re
import shlex
import uuid
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath, PureWindowsPath

from pydantic import BaseModel, Field, field_validator

from ..base import (
    CliProgram,
    Descriptor,
    Homes,
    Identity,
    LaunchPlan,
    LaunchRequest,
    LoginMethod,
    Machine,
    Provider,
    ProviderKind,
    Shared,
    System,
    ToolCall,
    Use,
)

PREFIX = "custom:"
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
NOT_FOR_HOMES = (
    # Where programs and libraries are found, and what runs before them.
    "PATH", "PATHEXT", "LD_*", "DYLD_*", "SHELL", "COMSPEC", "ENV", "BASH_*", "ZDOTDIR", "IFS", "PS4",
    "PROMPT_COMMAND", "NODE_*", "NPM_*", "BUN_*", "DENO_*", "ELECTRON_*", "PYTHON*", "VIRTUAL_ENV",
    "RUBYOPT", "RUBYLIB", "RUBYPATH", "GEM_*", "BUNDLE_*", "PERL5*", "PERL_*", "JAVA_*", "_JAVA_*", "JDK_*",
    "CLASSPATH", "GOPATH", "GOROOT", "GOBIN", "GOENV", "GOFLAGS", "CARGO_*", "RUSTC*",
    "RUSTFLAGS", "RUSTUP_*", "PSMODULEPATH", "GIT_*", "SSH_*", "EDITOR", "VISUAL", "PAGER", "BROWSER",
    "TERM", "TERM_*", "TERMINFO*",
    # Where everything else of the user and of the system is.
    "HOME", "HOMEDRIVE", "HOMEPATH", "USER", "USERNAME", "USERPROFILE", "LOGNAME", "PWD", "OLDPWD",
    "APPDATA", "LOCALAPPDATA", "PROGRAMFILES*", "PROGRAMDATA", "PROGRAMW6432", "ALLUSERSPROFILE", "PUBLIC",
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG", "LANGUAGE", "LC_*", "TZ",
    # What this program sets itself.
    "*_PROXY", "THINGPRISM_*",
)  # fmt: skip
"""A directory as the value of one of these would break the tool, or let it run something else."""


class CommandUnclear(ValueError):
    """``code`` is the code of a reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def provider_id(tool_id: uuid.UUID) -> str:
    """39 characters: every table that holds a provider has room for 40."""
    return f"{PREFIX}{tool_id.hex}"


class CustomTool(BaseModel):
    """One tool as the user described it. Goes to the computer with every command that needs it."""

    id: uuid.UUID
    name: str = Field(min_length=1, max_length=40)
    command: str = Field(min_length=1, max_length=1000)
    home_variable: str | None = Field(default=None, max_length=80)

    @field_validator("home_variable")
    @classmethod
    def _variable(cls, value: str | None) -> str | None:
        return check_variable(value)

    @property
    def provider_id(self) -> str:
        return provider_id(self.id)


def check_variable(name: str | None) -> str | None:
    """Raises ``CommandUnclear`` for a name that is none, or that means something to other programs."""
    if name is None or not name.strip():
        return None
    name = name.strip()
    if VARIABLE.fullmatch(name) is None:
        raise CommandUnclear("custom_bad_variable")
    if any(fnmatch(name.upper(), pattern) for pattern in NOT_FOR_HOMES):
        raise CommandUnclear("custom_variable_taken")
    return name


def words(command: str, system: System) -> tuple[str, tuple[str, ...]]:
    """The program and its fixed arguments. The program is a name to look for or a whole path; a path
    from somewhere else would mean another program in another folder."""
    windows = system == "windows"  # where a backslash belongs to a path
    if "\n" in command or "\0" in command:
        raise CommandUnclear("custom_command_unclear")
    try:
        parts = shlex.split(command, posix=not windows)
    except ValueError:
        raise CommandUnclear("custom_command_unclear") from None
    if windows:
        parts = [p[1:-1] if len(p) > 1 and p[0] == p[-1] == '"' else p for p in parts]
    if not parts or not parts[0]:
        raise CommandUnclear("custom_command_unclear")
    program, *rest = parts
    if program.startswith("~/"):
        return program, tuple(rest)
    path = PureWindowsPath(program) if windows else PurePosixPath(program)
    # Looked for in the text: as a path, ``./agent`` is the same as ``agent``.
    if any(sign in program for sign in ("/\\:" if windows else "/")) and not path.is_absolute():
        raise CommandUnclear("custom_not_absolute")
    return program, tuple(rest)


class _Isolation:
    private: tuple[str, ...] = ("*",)
    """Nothing is known about what is in there, so nothing of it is ever linked or copied."""
    shared: tuple[Shared, ...] = ()
    scrub: tuple[str, ...] = ()

    def __init__(self, variable: str | None) -> None:
        self._variable = variable

    def original(self, machine: Machine) -> Path:
        return machine.home

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if self._variable is None or homes.account is None:
            return {}
        return {self._variable: str(homes.account)}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        pass

    def identity(self, call: ToolCall) -> Identity | None:
        return None  # nobody can tell, see ``tells_identity``


class _Launch:
    def __init__(self, command: str) -> None:
        self._command = command

    def plan(self, request: LaunchRequest) -> LaunchPlan:
        _program, fixed = words(self._command, request.machine.system)
        return LaunchPlan(args=(*fixed, *request.args))


def build(tool: CustomTool, system: System) -> Provider:
    """``system``: of the computer it runs on, which decides how the command is read."""
    program, _fixed = words(tool.command, system)
    return Provider(
        descriptor=Descriptor(
            id=tool.provider_id,
            name=tool.name,
            vendor_id="custom",
            kind=ProviderKind.TOOL,
            use=Use.WORK,
            # The user signs in inside the tool. Without a variable all windows share what it keeps, so
            # there is one account: the sign-in that is there.
            login_methods=(LoginMethod.APP if tool.home_variable else LoginMethod.EXISTING,),
        ),
        cli=CliProgram(command=program),
        isolation=_Isolation(tool.home_variable),
        tells_identity=False,
        launch=_Launch(tool.command),
    )
