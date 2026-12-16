"""Command line: ``thingprism api | all | runner | migrate | users | backup | restore | openapi``.

``api`` and ``all`` serve the API; with ``THINGPRISM_EMBEDDED_RUNNER`` (default on) the same
process also runs a runner for this machine. ``runner`` is a remote runner that connects to a
server with a token. ``import-legacy`` brings in the previous desktop app's data (内容工作台).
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
import uuid
from pathlib import Path

import uvicorn

from thingprism import __version__
from thingprism.core import datalock, migrate
from thingprism.core.config import Settings
from thingprism.core.db import create_db_engine


def main(argv: list[str] | None = None) -> None:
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
    runner.add_argument("--data-dir", type=Path, default=None, help="where browser profiles are kept")

    commands.add_parser("migrate", help="apply database migrations")

    legacy = commands.add_parser(
        "import-legacy",
        help="import materials, accounts, drafts and publish history from the previous desktop app",
    )
    legacy.add_argument(
        "source",
        nargs="?",
        type=Path,
        default=None,
        help="the old app's data folder (default: STUDIO_DATA_DIR, or where the old app kept its data)",
    )
    legacy.add_argument(
        "--workspace", type=uuid.UUID, default=None, help="workspace ID (needed when there are several)"
    )
    legacy.add_argument("--as", dest="email", default=None, help="act as this member (default: an owner)")
    legacy.add_argument("--dry-run", action="store_true", help="only report what would be imported")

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
        help="write the database, files, this machine's browser profiles and the secret key into one archive "
        "(the server can keep running)",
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
    backup.add_argument(
        "--without-environments", action="store_true", help="leave out the browser profiles (account logins)"
    )
    restore = commands.add_parser(
        "restore", help="restore a backup into an installation without data (stop the server first)"
    )
    restore.add_argument("archive", help="the backup file; - reads standard input")
    restore.add_argument(
        "--replace",
        action="store_true",
        help="move the data already here (SQLite database, files, browser profiles) to "
        "<data folder>/backups/before-restore-<time>/ first",
    )
    restore.add_argument(
        "--ignore-secret-key",
        action="store_true",
        help="restore even though the secret key differs from the backup's (stored credentials must then be "
        "entered again)",
    )

    openapi = commands.add_parser("openapi", help="write the OpenAPI document")
    openapi.add_argument("--output", type=Path, default=None)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        _run(args)
    except migrate.SchemaMismatch as exc:
        # The database belongs to another build: say so plainly and stop, without a traceback.
        logging.getLogger("thingprism").error("%s", exc)
        sys.exit(STARTUP_FAILURE)


def _run(args: argparse.Namespace) -> None:
    if args.command in ("api", "all"):
        _serve(args)
    elif args.command == "runner":
        _runner(args)
    elif args.command == "migrate":
        settings = Settings()
        settings.ensure_data_dir()
        backup = migrate.upgrade(
            create_db_engine(settings.resolved_database_url),
            settings.data_dir / "backups",
            build=settings.build,
        )
        if backup:
            print(f"backup: {backup}")
        print("schema is up to date")
    elif args.command == "openapi":
        _write_openapi(args.output)
    elif args.command == "import-legacy":
        _import_legacy(args)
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
    settings = Settings()
    host = args.host or settings.host
    port = args.port or settings.port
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
        # Without a parent, a request still open has nobody to answer: do not wait for it forever.
        timeout_graceful_shutdown=5 if args.exit_on_stdin_close else None,
    )
    server = uvicorn.Server(config)
    if args.exit_on_stdin_close:
        _stop_when_stdin_closes(server, settings.data_dir / LIFELINE_REPORT)
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(STARTUP_FAILURE)


def _runner(args: argparse.Namespace) -> None:
    from thingprism.runner.agent import Agent
    from thingprism.runner.link import HttpLink

    if not args.server or not args.token:
        raise SystemExit(
            "runner needs --server and --token (or THINGPRISM_RUNNER_SERVER / THINGPRISM_RUNNER_TOKEN)"
        )
    settings = Settings()
    data_dir: Path = args.data_dir or settings.data_dir
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    origins = json.loads(settings.platform_origins) if settings.platform_origins else None
    agent = Agent(
        HttpLink(args.server, args.token),
        data_dir,
        version=__version__,
        max_browsers=settings.runner_max_browsers,
        origins=origins,
    )
    if agent.browser is None:
        logging.getLogger("thingprism.runner").error(
            "No browser found. Install it with: playwright install --with-deps --no-shell chromium"
        )
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    with contextlib.suppress(KeyboardInterrupt):
        agent.run(stop)


def _import_legacy(args: argparse.Namespace) -> None:
    from thingprism.core.db import create_session_factory
    from thingprism.core.errors import AppError
    from thingprism.integrations.storage import LocalBlobStore
    from thingprism.modules.legacy import reader
    from thingprism.modules.legacy import service as legacy
    from thingprism.modules.workspace.service import acting_context

    source: Path = args.source or reader.default_dir()
    try:
        data = reader.read(source)
    except AppError as exc:
        raise SystemExit(exc.message) from None
    print(f"旧版数据：{data.root}")
    settings = Settings()
    settings.ensure_data_dir()
    engine = create_db_engine(settings.resolved_database_url)
    migrate.upgrade(engine, settings.data_dir / "backups", build=settings.build)
    if data.running:
        print("注意：旧版工作台还开着。建议先退出旧版再导入（导入只读取旧版数据，不会修改它）。")
    store = LocalBlobStore(settings.data_dir / "blobs")
    with create_session_factory(engine)() as session:
        try:
            ctx = acting_context(session, args.workspace, args.email)
            report = legacy.run(
                session,
                ctx,
                store,
                data,
                embedded=settings.embedded_runner,
                dry_run=args.dry_run,
                commit=session.commit,
            )
        except AppError as exc:
            session.rollback()
            raise SystemExit(exc.message) from None
    print("\n".join(report.lines()))


def _users(args: argparse.Namespace) -> None:
    import secrets

    from thingprism.core.db import create_session_factory
    from thingprism.core.errors import AppError
    from thingprism.modules.identity import service as identity
    from thingprism.modules.identity.schemas import PLATFORM_ROLE_LABELS, PlatformRole

    settings = Settings()
    settings.ensure_data_dir()
    engine = create_db_engine(settings.resolved_database_url)
    migrate.upgrade(engine, settings.data_dir / "backups", build=settings.build)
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
            environments=not args.without_environments,
        )
    except backup.BackupError as exc:
        raise SystemExit(str(exc)) from None
    if report.path is not None:
        size = (
            f"{report.size / (1 << 20):.1f} MB" if report.size >= 1 << 20 else f"{report.size / 1024:.0f} KB"
        )
        print(f"备份已写到 {report.path}（{size}）", file=out)
    print(f"数据库：{report.tables} 张表，{report.rows} 行（结构版本 {report.revision}）", file=out)
    print(f"素材文件：{report.blobs} 个", file=out)
    if report.missing_blobs:
        print(f"注意：{len(report.missing_blobs)} 个素材文件在数据目录里找不到，没有备份。", file=out)
    print(f"浏览器环境：{report.environments} 个", file=out)
    if report.environments_in_use:
        print(
            f"注意：{report.environments_in_use} 个环境的浏览器正开着，它们的副本可能缺少最近几秒的改动。",
            file=out,
        )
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
            settings, source, replace=args.replace, ignore_secret_key=args.ignore_secret_key
        )
    except backup.BackupError as exc:
        raise SystemExit(str(exc)) from None
    print(f"已恢复 ThingPrism {report.version} 在 {report.created_at} 做的备份。")
    print(f"数据库：{report.tables} 张表，{report.rows} 行")
    if report.migrated_to:
        print(f"数据库结构已从 {report.revision} 升级到 {report.migrated_to}。")
    print(f"素材文件：{report.blobs} 个；浏览器环境：{report.environments} 个")
    if report.missing_blobs:
        print(f"注意：备份时就缺少 {len(report.missing_blobs)} 个素材文件，用到它们的图片会打不开。")
    if report.key is backup.KeyOutcome.RESTORED:
        print(f"服务密钥：已从备份恢复到 {settings.data_dir / 'secret-key'}。")
    elif report.key is backup.KeyOutcome.IGNORED:
        print(
            "注意：服务密钥和备份时不同。保存的模型 Key、平台授权、代理和邮件密码要重新填写，"
            "两步验证要重新开启。"
        )
    if report.moved_aside is not None:
        print(f"原来的数据已挪到 {report.moved_aside}。")
    print("现在可以启动 ThingPrism。")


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


def _write_openapi(output: Path | None) -> None:
    import tempfile

    from thingprism.app import create_app

    with tempfile.TemporaryDirectory() as tmp:
        throwaway = Settings(
            data_dir=Path(tmp),
            database_url=f"sqlite:///{tmp}/openapi.db",
            setup_token="openapi-export",  # noqa: S106 - temporary app, never served
        )
        app = create_app(throwaway)
        document = app.openapi()
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output is None:
        sys.stdout.write(text)
    else:
        output.write_text(text)


if __name__ == "__main__":  # pragma: no cover
    main()
