"""What somebody types on a computer of their own that is connected to a server: connecting it, its windows,
updating and removing the program. ``cli.py`` leads here."""

import argparse
import getpass
import sys
from pathlib import Path

from thingprism import __version__
from thingprism.integrations.web.releases import ReleaseError

from . import at_terminal, background, installed
from .connections import Connection, Connections
from .joining import JoinRefused
from .screens import attach
from .words import said, say


def run(args: argparse.Namespace, root: Path) -> int:
    try:
        match args.command:
            case "attach":
                return attach.run(at_terminal.run_folders(root), args.window)
            case "open":
                return at_terminal.open_window(root, args.window)
            case "connect":
                return connect(root, args.link, ask=not args.yes)
            case "update":
                return updated(root) if args.done else update(root)
            case _:
                return uninstall(root, ask=not args.yes, forget=args.forget)
    except JoinRefused as exc:
        print(said(exc.reason), file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print(file=sys.stderr)
        return 130


COMMANDS = ("open", "attach", "connect", "update", "uninstall")
"""What somebody types. The rest is for the program itself, or for a server."""


def helped(argv: list[str]) -> int | None:
    """Where the whole program is for a computer without a screen, its help has what can be done there, in
    the language of the terminal. ``None``: go on."""
    asked = not argv or argv[0] in ("-h", "--help", "help")
    if asked or (argv[0] in COMMANDS and {"-h", "--help"} & set(argv[1:])):
        print(say("help", version=__version__))
        return 0
    if argv[0] not in (*COMMANDS, "runner", "--version", *OF_A_SERVER):
        print(say("command_unknown", name=argv[0]), file=sys.stderr)
        print(say("help", version=__version__), file=sys.stderr)
        return 2
    return None


OF_A_SERVER = ("api", "all", "migrate", "users", "backup", "restore", "openapi", "relay", "screen")


def _agreed(question: str) -> bool:
    return input(question).strip().lower() in ("y", "yes", "是")


# ------------------------------------------------------------------ connecting


def join(connections: Connections, link: str, *, ask: bool, stays: bool = False) -> Connection | None:
    """Say what it means, ask, and connect. ``stays``: in the background from then on. Raises
    ``JoinRefused``."""
    found, about = connections.look(link)
    print(say("about", server=found.server, workspace=about.workspace, person=about.person))
    if stays:
        print(say("stays"))
    try:
        if ask and not _agreed(say("connect?")):
            return None
    except EOFError:  # no terminal, and no answer from whatever runs this
        print("\n" + say("nobody_to_ask"), file=sys.stderr)
        return None
    return connections.join(link)


def connect(root: Path, link: str | None, *, ask: bool) -> int:
    connections = Connections(root)
    if link is not None:
        if join(connections, link, ask=ask, stays=True) is None:
            return 1
        print(say("connected"))
    elif not connections.all():
        print(say("not_connected"), file=sys.stderr)
        return background.NOT_CONNECTED
    _work_on(root)
    print(say("open_hint"))
    return 0


def _work_on(root: Path) -> None:
    """In the background, and say how lasting that is."""
    program = _program(root)
    if background.in_a_terminal(root):  # it finds the new server itself
        print(say("runs_already"))
        return
    now = background.start(root, program)
    if now.by == "itself":
        print(say("works_until_restart", log=now.log, command=f"{program} runner"))
    elif now.lasting:
        print(say("works_always"))
    else:
        print(say("works_until_sign_out", user=getpass.getuser()))


def _program(root: Path) -> Path:
    """What is started is the way to the version that is used then: an update needs no more than that."""
    return installed.program(root) or Path(sys.argv[0]).absolute()


# ------------------------------------------------------------------ leaving


def leave(connections: Connections, connection: Connection, *, forget: bool) -> None:
    """Raises ``JoinRefused`` while windows are open."""
    left = connections.leave(connection, forget=forget)
    print(say("left", server=connection.server, workspace=connection.workspace))
    if left.kept:
        print(say("left_kept", count=left.accounts, folder=left.folder))
    if not left.server_told:
        print(say("left_untold"))


def uninstall(root: Path, *, ask: bool, forget: bool) -> int:
    if installed.program(root) is None:
        print(say("update_not_ours"), file=sys.stderr)
        return 1
    connections = Connections(root)
    there = connections.all()
    for connection in there:  # before anybody is asked: it is refused while a window is open
        connections.check_windows(connection)
    kept = say("uninstall_forgets" if forget else "uninstall_keeps")
    if ask and not _agreed(say("uninstall?", count=len(there), kept=kept)):
        return 1
    for connection in there:  # somebody may have thought about it for long
        connections.check_windows(connection)
    lingered = background.unit_file().is_file()
    theirs = background.in_a_terminal(root)
    if not background.stop(root):  # without its program it would go on with nobody able to end it
        print(say("still_runs"), file=sys.stderr)
        return 1
    for connection in there:
        leave(connections, connection, forget=forget)
    at_boot = f"{_program(root)} runner"
    installed.remove(root)
    print(say("uninstalled"))
    if theirs:
        print(say("ended_theirs"))
    if not lingered:
        print(say("boot_line_goes", command=at_boot))
    if (root / "s").is_dir() and any((root / "s").iterdir()):
        print(say("uninstalled_kept", folder=root / "s"))
    if lingered:
        print(say("linger_kept", user=getpass.getuser()))
    return 0


# ------------------------------------------------------------------ updating


def update(root: Path) -> int:
    """Only when somebody asks for it, and only to a newer version."""
    if installed.program(root) is None:
        print(say("update_not_ours"), file=sys.stderr)
        return 1
    try:
        newer = installed.newest()
        if newer is None:
            print(say("update_newest", version=__version__))
            return 0
        return installed.install(newer)
    except ReleaseError as exc:
        print(say("update_unknown", why=exc.message), file=sys.stderr)
        return 1


def updated(root: Path) -> int:
    """``connect.sh --update`` has put the new version in place and runs this with it."""
    theirs = background.in_a_terminal(root)
    if Connections(root).all() and not theirs:
        background.start(root, _program(root))
    installed.tidy(root)
    print(say("updated", version=__version__))
    if theirs:
        print(say("runs_old"))
    return 0
