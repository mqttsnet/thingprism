"""Command line: ``thingprism api | all | runner | connect | open | attach | update | uninstall | migrate |
users | backup | restore | openapi``.

``api`` and ``all`` serve the API; with ``THINGPRISM_EMBEDDED_RUNNER`` (default on) the same
process also runs a runner for this machine. ``runner --join <link>`` connects a computer to a server
somewhere else, ``runner`` alone works for all it was connected to. ``connect`` does both for a computer
without a screen and stays in the background; ``open`` and ``attach`` show its windows in a terminal there,
``update`` and ``uninstall`` look after the program that ``connect.sh`` has put there.
``users`` lists users and gets an administrator back in (a new password, a platform role, two-step
sign-in turned off) from the server's own shell, e.g.
``docker exec -it thingprism thingprism users reset-password me@example.com``. ``backup`` writes
the whole installation into one archive while the server runs; ``restore`` puts one back into an
installation without data, with the server stopped (``thingprism.backup``).
"""

import argparse
import contextlib
import faulthandler
import json
import logging
import os
import signal
import sys
import threading
import time
from pathlib import Path

import uvicorn

from thingprism import __version__, restarting
from thingprism.core import datalock, memory, migrate, requestlog
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine

KEPT_IN = "where the runner keeps its things (default: ~/.thingprism)"


def main(argv: list[str] | None = None) -> None:
    from thingprism.runner import installed

    if installed.without_page():
        from thingprism.runner import command_line

        if (done := command_line.helped(sys.argv[1:] if argv is None else argv)) is not None:
            sys.exit(done)
    parser = argparse.ArgumentParser(prog="thingprism", description="ThingPrism server")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("api", "run the HTTP API"),
        ("all", "run every role in one process (personal mode)"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("--host", default=None)
        cmd.add_argument("--port", type=int, default=None)
        cmd.add_argument("--reload", action="store_true", help="reload on source changes (development)")
        cmd.add_argument(
            "--exit-on-stdin-close",
            action="store_true",
            help="shut down when standard input closes (lets a parent process, such as the desktop app, "
            "stop the server even if it crashes)",
        )

    runner = commands.add_parser("runner", help="run a remote runner that connects to a server")
    runner.add_argument("--server", default=os.environ.get("THINGPRISM_RUNNER_SERVER"), help="server URL")
    runner.add_argument(
        "--token",
        default=os.environ.get("THINGPRISM_RUNNER_TOKEN"),
        help="runner token (or THINGPRISM_RUNNER_TOKEN)",
    )
    runner.add_argument("--dir", type=Path, default=None, help="where accounts and windows are kept")
    runner.add_argument("--join", metavar="LINK", help="connect this computer to the server of the link")
    runner.add_argument("--yes", action="store_true", help="with --join: do not ask")
    runner.add_argument("--list", action="store_true", help="the servers this computer works for")
    runner.add_argument("--leave", metavar="ID", help="work for this server no more")
    runner.add_argument("--forget", action="store_true", help="with --leave: also delete its sign-ins")
    runner.add_argument("--connection", metavar="ID", help="work for one of them (internal)")
    runner.add_argument("--exit-on-stdin-close", action="store_true", help="(internal)")

    relay = commands.add_parser("relay", help="run the local proxy relays a runner started (internal)")
    relay.add_argument("--config", type=Path, required=True)
    screen = commands.add_parser("screen", help="hold the terminal of one window (internal)")
    screen.add_argument("--config", type=Path, required=True)
    for name, help_text in (
        ("attach", "show a window that is open in ThingPrism in this terminal"),
        ("open", "open a window of this computer in this terminal, or show it when it is open"),
    ):
        window = commands.add_parser(name, help=help_text)
        window.add_argument(
            "window", nargs="?", help="its name, or a part of its number. Without it: those there are"
        )
        window.add_argument("--folder", type=Path, help=KEPT_IN)
    connect = commands.add_parser(
        "connect", help="connect this computer to the server of a link, and work for it in the background"
    )
    connect.add_argument(
        "link", nargs="?", help="from Computers on the server. Without it: only the background"
    )
    connect.add_argument("--yes", action="store_true", help="do not ask")
    connect.add_argument("--folder", type=Path, help=KEPT_IN)
    update = commands.add_parser("update", help="update the program on a computer without a screen")
    update.add_argument("--folder", type=Path, help=KEPT_IN)
    update.add_argument("--done", action="store_true", help="(internal) the new version is there")
    uninstall = commands.add_parser("uninstall", help="remove what connect.sh has installed")
    uninstall.add_argument("--yes", action="store_true", help="do not ask")
    uninstall.add_argument("--forget", action="store_true", help="also delete the sign-ins of the accounts")
    uninstall.add_argument("--folder", type=Path, help=KEPT_IN)

    commands.add_parser("migrate", help="apply database migrations")

    users = commands.add_parser(
        "users", help="list users, reset a password or two-step sign-in, set a platform role"
    )
    user_commands = users.add_subparsers(dest="action", required=True)
    user_commands.add_parser("list", help="every user with platform role and status")
    reset = user_commands.add_parser(
        "reset-password",
        help="set a new password (generated unless --stdin), sign the user out, make the account active",
    )
    reset.add_argument("email")
    reset.add_argument("--stdin", action="store_true", help="read the new password from standard input")
    reset_mfa = user_commands.add_parser(
        "reset-mfa",
        help="turn off a user's two-step sign-in and sign them out (lost authenticator and recovery codes)",
    )
    reset_mfa.add_argument("email", help="the user's sign-in address")
    role = user_commands.add_parser("set-role", help="give a user a platform role")
    role.add_argument("email")
    role.add_argument("role", choices=["superadmin", "admin", "user"])

    backup = commands.add_parser(
        "backup",
        help="write the database and the secret key into one archive (the server can keep running)",
    )
    backup.add_argument(
        "--output",
        "-o",
        default=None,
        help="file or folder to write to (default: <data folder>/backups/); - writes to standard output",
    )
    backup.add_argument(
        "--without-secret-key",
        action="store_true",
        help="leave out the generated secret key (restoring then needs THINGPRISM_SECRET_KEY set to it)",
    )
    restore = commands.add_parser(
        "restore", help="restore a backup into an installation without data (stop the server first)"
    )
    restore.add_argument("archive", help="the backup file; - reads standard input")
    restore.add_argument(
        "--replace",
        action="store_true",
        help="put the data already here into <data folder>/backups/before-restore-<time> first",
    )
    restore.add_argument(
        "--no-upgrade",
        action="store_true",
        help="leave the database as the version that made it left it, to go back to that version",
    )
    restore.add_argument(
        "--ignore-secret-key",
        action="store_true",
        help="restore even though the secret key differs from the backup's (stored credentials must then be "
        "entered again)",
    )

    openapi = commands.add_parser("openapi", help="write the contract: the OpenAPI document and all codes")
    openapi.add_argument("--output", type=Path, default=None, help="default: standard output")
    openapi.add_argument("--reasons", type=Path, default=None, help="also write every code with its text")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    requestlog.install()  # for the runner; the server does it again when it has set up its own log

    try:
        _run(args)
    except (migrate.SchemaMismatch, migrate.MigrationFailed) as exc:
        # The database belongs to another build, or could not be upgraded: say so plainly and stop,
        # without a traceback.
        logging.getLogger("thingprism").error("%s", exc)
        sys.exit(STARTUP_FAILURE)


def _run(args: argparse.Namespace) -> None:
    if args.command in ("api", "all"):
        _serve(args)
    elif args.command == "runner":
        _runner(args)
    elif args.command == "relay":
        from thingprism.integrations.proxies import relay_process

        sys.exit(relay_process.main(["--config", str(args.config)]))
    elif args.command == "screen":
        from thingprism.runner.screens import process as screen_process

        screen_process.main(["--config", str(args.config)])
    elif args.command in ("attach", "open", "connect", "update", "uninstall"):
        from thingprism.runner import command_line

        logging.getLogger().setLevel(logging.WARNING)  # somebody reads this, and not a log
        sys.exit(command_line.run(args, args.folder or Path.home() / ".thingprism"))
    elif args.command == "migrate":
        from thingprism import backup

        settings = Settings()
        settings.ensure_data_dir()
        if copy := backup.upgrade(settings, create_db_engine(settings.resolved_database_url)):
            print(f"backup: {copy}")
        print("schema is up to date")
    elif args.command == "openapi":
        _write_openapi(args.output, args.reasons)
    elif args.command == "users":
        _users(args)
    elif args.command == "backup":
        _backup(args)
    elif args.command == "restore":
        _restore(args)


APP = "thingprism.app:create_app"
STARTUP_FAILURE = 3
# Once the parent is gone nobody else can stop the server: a shutdown that hangs would leave it
# running, holding the database. It gets this long, then the process exits anyway.
LIFELINE_GRACE = 15.0
# Written to the data folder when that happens, with every thread's stack.
LIFELINE_REPORT = "shutdown-timeout.txt"


def _serve(args: argparse.Namespace) -> None:
    memory.few_arenas()
    settings = Settings()
    restarting.restore_if_wanted(settings)
    host = args.host or settings.host
    port = args.port or settings.port
    # The app reads its settings by itself: it has to know where it really listens, for the gateway's address.
    os.environ.update(THINGPRISM_HOST=host, THINGPRISM_PORT=str(port))
    # Held until the process ends: ``thingprism restore`` refuses to run under a live server.
    _lock = datalock.hold_shared(settings.data_dir)
    if args.reload:
        uvicorn.run(
            APP,
            factory=True,
            host=host,
            port=port,
            reload=True,
            proxy_headers=True,
            forwarded_allow_ips=settings.forwarded_allow_ips,
        )
        return
    config = uvicorn.Config(
        APP,
        factory=True,
        host=host,
        port=port,
        proxy_headers=True,
        forwarded_allow_ips=settings.forwarded_allow_ips,
        # The log page keeps a stream open: do not wait for it when the server has to stop.
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    restarting.on_restart(lambda: setattr(server, "should_exit", True))
    if args.exit_on_stdin_close:
        _stop_when_stdin_closes(server, settings.data_dir / LIFELINE_REPORT)
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(STARTUP_FAILURE)
    if restarting.asked():
        sys.exit(restarting.RESTART)


def _runner(args: argparse.Namespace) -> None:
    from thingprism.runner import remote
    from thingprism.runner.joining import JoinRefused
    from thingprism.runner.words import said

    if args.server and args.token:
        sys.exit(remote.run(args.server, args.token, args.dir))
    try:
        sys.exit(_connected(args))
    except JoinRefused as exc:
        raise SystemExit(said(exc.reason)) from None


def _connected(args: argparse.Namespace) -> int:
    """This computer and the servers it was connected to with a link."""
    from thingprism.runner import background, command_line, remote
    from thingprism.runner.connections import Connections
    from thingprism.runner.instances.locks import Busy
    from thingprism.runner.words import say
    from thingprism.runner.workers import Workers

    connections = Connections(args.dir or Path.home() / ".thingprism")
    stop = threading.Event()
    if args.exit_on_stdin_close:
        threading.Thread(target=_when_stdin_closes, args=(stop,), name="lifeline", daemon=True).start()
    wanted = args.connection or args.leave
    chosen = connections.get(wanted) if wanted else None
    if wanted and chosen is None:
        raise SystemExit(say("no_connection"))
    if args.connection and chosen is not None:
        return remote.run_connection(connections, chosen, stop)
    if args.leave and chosen is not None:
        command_line.leave(connections, chosen, forget=args.forget)
        return 0
    if args.list:
        for one in connections.all():
            print(f"{one.id}  {connections.state(one.id).state:12}  {one.server}  {one.workspace}")
        return 0
    if args.join:
        chosen = command_line.join(connections, args.join, ask=not args.yes)
        if chosen is None:
            return 1
        print(say("connected"), say("keep_open"))
        return remote.run_connection(connections, chosen, stop)
    if not connections.all():
        print(say("not_connected"), file=sys.stderr)
        return background.NOT_CONNECTED
    for name in ("SIGTERM", "SIGINT"):
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    try:
        with background.working(connections.root):
            workers = Workers(connections)
            workers.start()
            stop.wait()
            workers.stop()
    except Busy:
        print(say("runs_already"), file=sys.stderr)
    return 0


def _when_stdin_closes(stop: threading.Event) -> None:
    """The app that started us holds it open for as long as it lives."""
    if sys.stdin is not None:
        with contextlib.suppress(OSError, ValueError):
            while sys.stdin.buffer.read(4096):
                pass
    stop.set()


def _users(args: argparse.Namespace) -> None:
    import secrets

    from thingprism import backup
    from thingprism.core.db import create_session_factory
    from thingprism.core.errors import AppError
    from thingprism.modules.identity import service as identity
    from thingprism.modules.identity.schemas import PLATFORM_ROLE_LABELS, PlatformRole

    settings = Settings()
    settings.ensure_data_dir()
    engine = create_db_engine(settings.resolved_database_url)
    backup.upgrade(settings, engine)
    with create_session_factory(engine)() as session:
        try:
            if args.action == "list":
                for u in identity.all_users(session):
                    print(
                        f"{u.email}\t{u.display_name}\t{PLATFORM_ROLE_LABELS[u.platform_role]}\t{u.status.value}"
                    )
                return
            if args.action == "reset-password":
                generated = not args.stdin
                password = secrets.token_urlsafe(12) if generated else sys.stdin.readline().rstrip("\n")
                if len(password) < 10:
                    raise SystemExit("密码至少 10 个字符")
                user = identity.reset_password(session, args.email, password)
                session.commit()
                print(f"已重置 {user.email} 的密码，原有登录已全部退出，账号可以登录。")
                if generated:
                    print(f"新密码：{password}")
                return
            if args.action == "reset-mfa":
                if not identity.reset_mfa_by_email(session, args.email):
                    raise SystemExit(f"没有这个用户：{args.email}")
                session.commit()
                print(
                    f"已关闭 {args.email} 的两步验证，并让此人在所有设备上退出登录。"
                    "请让此人用密码登录后重新开启。"
                )
                return
            user = identity.set_platform_role(session, args.email, PlatformRole(args.role))
            session.commit()
            print(f"{user.email} 现在是{PLATFORM_ROLE_LABELS[user.platform_role]}。")
        except AppError as exc:
            session.rollback()
            raise SystemExit(exc.message) from None


def _backup(args: argparse.Namespace) -> None:
    from thingprism import backup

    settings = Settings()
    to_stdout = args.output == "-"
    out = sys.stderr if to_stdout else sys.stdout
    if to_stdout and sys.stdout.isatty():
        raise SystemExit("备份是二进制文件，不能直接输出到终端。用 -o 文件名，或把输出重定向到文件。")
    try:
        report = backup.create(
            settings,
            None if to_stdout or args.output is None else Path(args.output),
            stream=sys.stdout.buffer if to_stdout else None,
            secret_key=not args.without_secret_key,
        )
    except backup.BackupError as exc:
        raise SystemExit(str(exc)) from None
    if report.path is not None:
        size = (
            f"{report.size / (1 << 20):.1f} MB" if report.size >= 1 << 20 else f"{report.size / 1024:.0f} KB"
        )
        print(f"备份已写到 {report.path}（{size}）", file=out)
    print(f"数据库：{report.tables} 张表，{report.rows} 行（结构版本 {report.revision}）", file=out)
    if report.unknown_tables:
        names = ", ".join(report.unknown_tables)
        print(f"注意：数据库里这些表不是 ThingPrism 的，没有备份：{names}", file=out)
    if report.secret_key:
        print("服务密钥：已包含。这个文件能解开保存的密码和登录状态，请妥善保管。", file=out)
    else:
        print("服务密钥：未包含。恢复时要把 THINGPRISM_SECRET_KEY 设成同一个密钥。", file=out)


def _restore(args: argparse.Namespace) -> None:
    from thingprism import backup

    settings = Settings()
    source = sys.stdin.buffer if args.archive == "-" else Path(args.archive)
    try:
        report = backup.restore(
            settings,
            source,
            replace=args.replace,
            ignore_secret_key=args.ignore_secret_key,
            no_upgrade=args.no_upgrade,
        )
    except backup.BackupError as exc:
        raise SystemExit(str(exc)) from None
    print(f"已恢复 ThingPrism {report.version} 在 {report.created_at} 做的备份。")
    print(f"数据库：{report.tables} 张表，{report.rows} 行")
    if report.migrated_to:
        print(f"数据库结构已从 {report.revision} 升级到 {report.migrated_to}。")
        if report.revision < backup.CLEARED_BY:
            print("更早版本里的一部分内容这个版本不再使用，已经清除。")
            print("要按原样恢复，加 --replace --no-upgrade 再恢复一次。")
    if report.key is backup.KeyOutcome.RESTORED:
        print(f"服务密钥：已从备份恢复到 {settings.data_dir / 'secret-key'}。")
    elif report.key is backup.KeyOutcome.IGNORED:
        print("注意：服务密钥和备份时不同。保存的 API Key、代理和邮件密码要重新填写，两步验证要重新开启。")
    if report.moved_aside is not None:
        print(f"原来的数据已挪到 {report.moved_aside}。")
    print("订阅账号的登录不在备份里：换了电脑的话，在账号页重新登录一次。")
    if args.no_upgrade:
        version = f"ThingPrism {report.belongs_to.split(',')[0]}" if report.belongs_to else "原来那个版本"
        print(f"数据库保持在 {report.revision}。请用 {version} 启动。")
        print("用这个版本启动的话会再次升级。")
    else:
        print("现在可以启动 ThingPrism。所有人要重新登录一次。")


def _stop_when_stdin_closes(server: uvicorn.Server, report: Path, grace: float = LIFELINE_GRACE) -> None:
    """The parent keeps our stdin open for as long as it lives; end-of-file means it is gone.

    The server then shuts down as usual. If that has not finished after ``grace`` seconds, every
    thread's stack is written to ``report`` and the process exits without waiting any longer.
    """
    stdin = sys.stdin
    if stdin is None:
        raise SystemExit("--exit-on-stdin-close needs a standard input")

    def watch() -> None:
        try:
            while stdin.buffer.read(4096):
                pass
        except (OSError, ValueError):
            pass
        logging.getLogger("thingprism").info("Standard input closed; shutting down")
        server.should_exit = True
        # A daemon thread: it ends with the process when the shutdown finishes in time.
        time.sleep(grace)
        with contextlib.suppress(OSError), report.open("w", encoding="utf-8") as out:
            out.write(
                f"The server had not shut down {grace:g} s after its parent was gone; it exited anyway.\n\n"
            )
            out.flush()
            faulthandler.dump_traceback(out, all_threads=True)
        os._exit(1)

    threading.Thread(target=watch, name="stdin-lifeline", daemon=True).start()


def _write_openapi(output: Path | None, reasons: Path | None) -> None:
    import tempfile

    from thingprism import contract
    from thingprism.app import create_app

    with tempfile.TemporaryDirectory() as tmp:
        throwaway = Settings(
            data_dir=Path(tmp),
            database_url=f"sqlite:///{tmp}/openapi.db",
            setup_token="openapi-export",  # noqa: S106 - temporary app, never served
        )
        app = create_app(throwaway)
        document = app.openapi()
    if reasons is not None:
        reasons.write_text(
            json.dumps(contract.codes(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output is None:
        sys.stdout.write(text)
    else:
        output.write_text(text)


if __name__ == "__main__":  # pragma: no cover
    main()
