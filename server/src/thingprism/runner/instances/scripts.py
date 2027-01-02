"""The script a terminal window runs: it sets up the environment and starts the tool.

Writing a file instead of one long command keeps spaces, quotes and Chinese folder names from being
taken apart by the shells and terminals in between. Three details:

- The tool's own process number is what counts, and the terminal does not tell it. So a small shell
  writes down its number and then *becomes* the tool; another one waits and notes how it ended.
- The environment may hold the proxy relay's one-time password or an API key. It is in the second
  file, which only the user can read and which deletes itself before the tool starts.
- The environment is complete: what the terminal's own shell settings add (an old API key, say)
  does not get in. Only what describes the terminal itself is taken over.
"""

import contextlib
import json
import re
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from thingprism.integrations.providers.base import System
from thingprism.integrations.providers.common.files import write_atomic
from thingprism.integrations.providers.common.windows import quote_argument, shim_command

from ..terminals.base import powershell_quoted
from ..terminals.base import single_quoted as q

FROM_TERMINAL = (
    "TERM", "COLORTERM", "TERM_PROGRAM", "TERM_PROGRAM_VERSION", "TERMINFO", "LC_TERMINAL",
    "LC_TERMINAL_VERSION", "ITERM_SESSION_ID", "KITTY_WINDOW_ID", "KITTY_PID", "WEZTERM_PANE",
    "WEZTERM_UNIX_SOCKET", "GHOSTTY_RESOURCES_DIR", "WT_SESSION", "WT_PROFILE_ID", "WINDOWID",
    "DISPLAY", "WAYLAND_DISPLAY",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Files:
    """The files of one start, all in ``run/``."""

    script: Path
    inner: Path
    pid: Path
    exit: Path
    own: Path
    """Of the tool (``LaunchPlan.own_file``). Most starts have none. It stays as long as the window."""

    @classmethod
    def of(cls, folder: Path, run_id: str, system: System) -> "Files":
        if system == "windows":
            return cls(
                folder / f"{run_id}.ps1", folder / f"{run_id}.env", folder / f"{run_id}.pid",
                folder / f"{run_id}.exit", folder / f"{run_id}.own.json",
            )  # fmt: skip
        # ``.command`` is what Terminal.app runs when it is asked to open a file.
        return cls(
            folder / f"{run_id}.command", folder / f"{run_id}.sh", folder / f"{run_id}.pid",
            folder / f"{run_id}.exit", folder / f"{run_id}.own.json",
        )  # fmt: skip

    def remove(self) -> None:
        for path in (self.script, self.inner, self.pid, self.exit, self.own):
            path.unlink(missing_ok=True)


LEFT = re.compile(
    r"\.?([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\.(?:command|sh|ps1|env|pid|exit|(?:screen|own)\.json)(?:\..*)?"
)


def tidy(folder: Path, running: Collection[str], *, older_than: float) -> None:
    """Take away what belongs to no window, files that are half written included. When ThingPrism is killed
    between writing a script and starting it, the script stays, with the environment in it: a proxy's
    password, or a key of the tool. ``older_than`` seconds, so that a start that is going on right now is
    left alone."""
    for path in folder.iterdir() if folder.is_dir() else ():
        match = LEFT.fullmatch(path.name)
        if match is None or match.group(1) in running:
            continue
        with contextlib.suppress(OSError):
            if time.time() - path.stat().st_mtime > older_than:
                path.unlink()


def write(
    files: Files,
    *,
    system: System,
    title: str,
    program: Path,
    args: Sequence[str],
    env: Mapping[str, str],
    working_dir: Path,
    own: str | None = None,
) -> None:
    text = (_windows if system == "windows" else _posix)(files, title, program, args, env, working_dir)
    if own is not None:
        text[files.own] = own, 0o600
    for path, (content, mode) in text.items():
        write_atomic(path, content.encode("utf-8-sig" if path.suffix == ".ps1" else "utf-8"), mode=mode)


NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
"""Shells export functions under names no shell can set again."""
SCREEN = ("DISPLAY", "WAYLAND_DISPLAY")
Written = dict[Path, tuple[str, int]]


def _posix(
    files: Files, title: str, program: Path, args: Sequence[str], env: Mapping[str, str], folder: Path
) -> Written:
    kept = "\n".join(f'[ -n "${{{n}+x}}" ] && set -- "$@" "{n}=${n}"' for n in FROM_TERMINAL)
    outer = f"""#!/bin/sh
# Written by ThingPrism for one window; removed when it is over.
set --
{kept}
exec /usr/bin/env -i "$@" /bin/sh {q(str(files.inner))}
"""
    wanted = {k: v for k, v in env.items() if NAME.fullmatch(k) and (k in SCREEN or k not in FROM_TERMINAL)}
    exports = "\n".join(f"export {name}={q(value)}" for name, value in sorted(wanted.items()))
    clean_title = "".join(c for c in title if c.isprintable())
    words = " ".join(q(word) for word in (str(program), *args))
    inner = f"""rm -f -- "$0"
{exports}
noted={q(str(files.exit))}
finish() {{ printf '%s' "$1" > "$noted.part" && mv -f "$noted.part" "$noted"; }}
printf '\\033]0;%s\\007' {q(clean_title)}
cd -- {q(str(folder))} || {{ finish folder; exit 1; }}
trap ':' INT QUIT
started=$(date +%s)
/bin/sh -c 'printf "%s" "$$" > "$0.part" && mv -f "$0.part" "$0"; exec "$@"' {q(str(files.pid))} {words}
code=$?
finish "$code"
# Ended from outside, a full-screen tool leaves the terminal in its own mode.
stty sane 2>/dev/null; printf '\\033[?1049l\\033[?25h\\033[?2004l'
# A tool that fails right away leaves its message where it can be read.
if [ "$code" -ne 0 ] && [ "$code" -lt 128 ] && [ $(($(date +%s) - started)) -lt 10 ]; then
    printf '\\n[ThingPrism] %s\\n' {q("程序很快就退出了，原因在上面。按回车关闭。")}
    read -r _
fi
"""
    return {files.inner: (inner, 0o600), files.script: (outer, 0o700)}


def _windows(
    files: Files, title: str, program: Path, args: Sequence[str], env: Mapping[str, str], folder: Path
) -> Written:
    """PowerShell. The values come from a JSON file, so nothing in them is ever read as code."""
    if program.suffix.lower() in (".cmd", ".bat"):
        line = shim_command(program, args)
        name, rest = "cmd.exe", line.removeprefix("cmd.exe ")
    else:
        name, rest = str(program), " ".join(quote_argument(a) for a in args)
    plan = {
        "title": title, "program": name, "arguments": rest, "folder": str(folder), "env": dict(env),
        "keep": list(FROM_TERMINAL), "pid": str(files.pid), "exit": str(files.exit),
        "message": "程序很快就退出了，原因在上面。按回车关闭。",
    }  # fmt: skip
    inner = json.dumps(plan, ensure_ascii=False)
    outer = f"""{_read_plan(files)}
$Host.UI.RawUI.WindowTitle = $plan.title
if (-not (Test-Path -LiteralPath $plan.folder -PathType Container)) {{ Note $plan.exit 'folder'; exit 1 }}
$start = New-Object Diagnostics.ProcessStartInfo
$start.FileName = $plan.program
$start.Arguments = $plan.arguments
$start.WorkingDirectory = $plan.folder
$start.UseShellExecute = $false
$kept = @{{}}
foreach ($name in $plan.keep) {{
    $value = [Environment]::GetEnvironmentVariable($name)
    if ($null -ne $value) {{ $kept[$name] = $value }}
}}
$start.EnvironmentVariables.Clear()
foreach ($entry in $plan.env.PSObject.Properties) {{
    $start.EnvironmentVariables[$entry.Name] = $entry.Value
}}
foreach ($name in $kept.Keys) {{ $start.EnvironmentVariables[$name] = $kept[$name] }}
$began = Get-Date
$process = [Diagnostics.Process]::Start($start)
Note $plan.pid ([string]$process.Id)
$process.WaitForExit()
Note $plan.exit ([string]$process.ExitCode)
if ($process.ExitCode -ne 0 -and ((Get-Date) - $began).TotalSeconds -lt 10) {{
    Write-Host ''
    Write-Host "[ThingPrism] $($plan.message)"
    [void](Read-Host)
}}
"""
    return {files.inner: (inner, 0o600), files.script: (outer, 0o700)}


def _read_plan(files: Files) -> str:
    return f"""# Written by ThingPrism for one window; removed when it is over.
$ErrorActionPreference = 'Stop'
$file = {powershell_quoted(str(files.inner))}
$plan = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
Remove-Item -LiteralPath $file -Force
function Note($path, $text) {{
    [IO.File]::WriteAllText("$path.part", $text)
    Move-Item -LiteralPath "$path.part" -Destination $path -Force
}}"""


def write_app(
    files: Files, *, program: Path, args: Sequence[str], env: Mapping[str, str], working_dir: Path
) -> None:
    """For an app on Windows that is started by something of the system (``store``): with this environment
    and no other. Nobody waits for it, and there is no window to say anything in."""
    plan = {
        "program": str(program),
        "arguments": " ".join(quote_argument(a) for a in args),
        "folder": str(working_dir),
        "env": dict(env),
        "pid": str(files.pid),
    }
    outer = f"""{_read_plan(files)}
$start = New-Object Diagnostics.ProcessStartInfo
$start.FileName = $plan.program
$start.Arguments = $plan.arguments
if (Test-Path -LiteralPath $plan.folder -PathType Container) {{ $start.WorkingDirectory = $plan.folder }}
$start.UseShellExecute = $false
$start.EnvironmentVariables.Clear()
foreach ($entry in $plan.env.PSObject.Properties) {{
    $start.EnvironmentVariables[$entry.Name] = $entry.Value
}}
$process = [Diagnostics.Process]::Start($start)
Note $plan.pid ([string]$process.Id)
"""
    write_atomic(files.inner, json.dumps(plan, ensure_ascii=False).encode(), mode=0o600)
    write_atomic(files.script, outer.encode("utf-8-sig"), mode=0o700)


def read_pid(files: Files) -> int | None:
    try:
        return int(files.pid.read_text().strip())
    except (OSError, ValueError):
        return None


def read_exit(files: Files) -> str | None:
    """The exit code as text, or ``folder`` when the working directory was not there."""
    try:
        return files.exit.read_text().strip() or None
    except OSError:
        return None
