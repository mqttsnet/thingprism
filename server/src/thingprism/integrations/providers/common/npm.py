"""Official tools that are installed with npm: which package it is, and whether a program found on a computer
is the one that ``npm install -g`` puts there.

The same tool may have come another way: with Homebrew, the vendor's own installer, another package manager or
the npm of another Node. npm would then install a second one next to it, and which of the two is started from
then on depends on the order of the folders. So only npm's own copy is upgraded with npm.
"""

import os
from pathlib import Path

from ..base import CliProgram, System

COMMAND = "npm"


def package(cli: CliProgram | None) -> str | None:
    """The package the fixed command of this tool installs. ``None``: it does not come from npm."""
    for argv in (*cli.upgrade.values(), *cli.install.values()) if cli is not None else ():
        if argv[:3] == (COMMAND, "install", "-g") and len(argv) == 4:
            name, at, _version = argv[3].rpartition("@")
            return name if at and name else argv[3]  # the @ in front of a scope is none
    return None


def puts_there(program: Path, name: str, prefix: Path, system: System) -> bool:
    """Whether ``npm install -g <name>`` replaces this very program. ``prefix``: as ``npm prefix -g`` says."""
    modules = prefix / "node_modules" if system == "windows" else prefix / "lib" / "node_modules"
    folder = modules.joinpath(*name.split("/"))
    try:
        if folder.is_symlink() or not (folder / "package.json").is_file():
            return False  # a link leads to somebody's own copy, which npm would throw out
        if not all(os.access(each, os.W_OK) for each in (folder, folder.parent, modules)):
            return False  # installed as root: npm cannot replace it for this person
        if system == "windows":  # beside the packages lies a small script for each program
            return program.resolve(strict=True).parent == prefix.resolve(strict=True)
        return program.resolve(strict=True).is_relative_to(folder.resolve(strict=True))
    except OSError:
        return False
