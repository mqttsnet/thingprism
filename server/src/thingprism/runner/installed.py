"""This program as ``connect.sh`` puts it on a computer without a screen, in the user's own folder:

    ~/.thingprism/app/<version>/thingprism/    the program
    ~/.thingprism/app/current                  which of them is used
    ~/.local/bin/thingprism                    so that it is found by its name

``connect.sh`` of a release knows the checksums of that release. So an update is the newest release's own
script again: there is one place that downloads and checks.
"""

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from thingprism import __version__
from thingprism.core.child_env import child_env
from thingprism.integrations.web import releases

from .screens import known

REPOSITORY = "mqttsnet/thingprism"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases"
SCRIPT = "connect.sh"
LONGEST_SCRIPT = 256 * 1024


ARCHITECTURES = ("x64", "arm64")


def script_address(version: str) -> str:
    """Always from the project itself. Only the file it downloads may come from somewhere else."""
    return _address(version, SCRIPT)


def program_name(version: str, architecture: str) -> str:
    """As the release calls it (``scripts/release/connect-script.mjs``)."""
    return f"ThingPrism_{version}_linux-{architecture}.tar.gz"


def program_address(version: str, architecture: str) -> str:
    return _address(version, program_name(version, architecture))


def _address(version: str, file: str) -> str:
    return f"https://github.com/{REPOSITORY}/releases/download/v{version}/{file}"


def app_folder(root: Path) -> Path:
    return root / "app"


def program(root: Path) -> Path | None:
    """What is to be started from now on. ``None``: this is not a program of ``connect.sh``."""
    current = app_folder(root) / "current" / "thingprism"
    return (
        current
        if getattr(sys, "frozen", False) and current.is_file() and _is_in(sys.executable, root)
        else None
    )


def without_page() -> bool:
    """This is the program for a computer without a screen. It can do what the server does, but has no page,
    so nobody uses it for that (``deploy/headless/Dockerfile``)."""
    bundle = getattr(sys, "_MEIPASS", None)
    return bundle is not None and not (Path(bundle) / "web").is_dir()


def _is_in(path: str, root: Path) -> bool:
    return Path(path).resolve().is_relative_to(app_folder(root).resolve())


def newest() -> releases.Release | None:
    """The newest release that is newer than this one. Raises ``releases.ReleaseError``."""
    there = releases.list_releases(RELEASES, user_agent=f"ThingPrism/{__version__}")
    found = releases.newest([r for r in there if any(a.name == SCRIPT for a in r.assets)], prerelease=False)
    return found if found is not None and releases.is_newer(found.version, __version__) else None


def install(release: releases.Release) -> int:
    """Run the release's own script. It checks what it downloads, and changes nothing when that is wrong."""
    text = releases.read_asset(script_address(release.version), LONGEST_SCRIPT)
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / SCRIPT
        script.write_bytes(text)
        return subprocess.run(["/bin/sh", str(script), "--update"], env=child_env(), check=False).returncode  # noqa: S603


def tidy(root: Path) -> None:
    """Put away the versions nobody uses. A window holds the program it was opened with, so while any is open,
    all stay."""
    folders = [root / "run", *(root / "s").glob("*/run")]
    if any(
        known.find(run, file.name.removesuffix(".screen.json"))
        for run in folders
        for file in run.glob("*.screen.json")
    ):
        return
    current = (app_folder(root) / "current").resolve()
    for version in app_folder(root).iterdir():
        if version.is_dir() and not version.is_symlink() and not current.is_relative_to(version.resolve()):
            shutil.rmtree(version, ignore_errors=True)


def remove(root: Path) -> None:
    """The program and the way to it, and nothing else. Folders go when nothing of anybody is in them."""
    link = Path.home() / ".local" / "bin" / "thingprism"
    if link.is_symlink() and Path(os.readlink(link)).is_relative_to(app_folder(root)):
        link.unlink()
    shutil.rmtree(app_folder(root), ignore_errors=True)
    for lock in (root / "run").glob("*.lock"):
        lock.unlink(missing_ok=True)
    for folder in (root / "run", root / "s", root):
        with contextlib.suppress(OSError):  # there is something in it
            folder.rmdir()
