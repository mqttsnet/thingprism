"""What a program we started has open. Only ever asked about our own processes: looking into other
people's programs makes macOS ask the user for permission."""

import sys
from pathlib import Path

import psutil


def family(pid: int) -> list[psutil.Process]:
    """The process and everything below it; the tool may be a child of its own wrapper."""
    try:
        process = psutil.Process(pid)
        return [process, *process.children(recursive=True)]
    except psutil.Error:
        return []


def open_files(pid: int, below: Path, suffix: str) -> list[Path]:
    """Files with this ending the program has open below a directory. Empty on Windows, where asking
    can hang; callers fall back to what they can tell from the files themselves."""
    if sys.platform == "win32":
        return []
    root = below.resolve()
    found: list[Path] = []
    for process in family(pid):
        try:
            paths = [Path(f.path) for f in process.open_files()]
        except (psutil.Error, OSError):
            continue
        found += [p for p in paths if p.name.endswith(suffix) and p.resolve().is_relative_to(root)]
    return found
