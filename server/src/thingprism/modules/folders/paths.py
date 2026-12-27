"""When two ways of writing a folder mean the same one on a computer.

Only the spelling is looked at: this runs on the server, which cannot see the computer's disk. Two
spellings that only the disk could tell to be one (a link, another case on macOS) count as two folders,
and the worst that follows is that nothing is suggested.
"""

import hashlib
import ntpath
import posixpath


def is_windows(os_name: str) -> bool:
    return os_name.casefold().startswith("windows")


def clean(path: str, *, windows: bool) -> str | None:
    """The folder without detours and trailing separators; ``None`` when it is not a full path."""
    path = path.strip()
    if windows:
        path = ntpath.normpath(path) if path else path
        return path if ntpath.isabs(path) and ntpath.splitdrive(path)[0] else None
    if path == "~" or path.startswith("~/"):
        return posixpath.normpath(path)
    # POSIX leaves two leading slashes to the system; every system we run on reads them as one.
    return "/" + posixpath.normpath(path).lstrip("/") if path.startswith("/") else None


def key(cleaned: str, *, windows: bool) -> str:
    """The same for every spelling of the folder."""
    compared = cleaned.casefold() if windows else cleaned
    return hashlib.sha256(compared.encode()).hexdigest()
