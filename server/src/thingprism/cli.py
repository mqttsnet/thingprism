"""Command line: ``thingprism api | all | migrate | openapi``.

``worker`` (scheduler) arrives with scheduled jobs, ``runner`` with browser publishing (M4),
``import-legacy`` with the legacy importer (M5). ``all`` will then run them in one process.
"""

import argparse
import contextlib
import json
import logging
import sys
import threading
from pathlib import Path

import uvicorn

from thingprism import __version__
from thingprism.core import migrate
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

    commands.add_parser("migrate", help="apply database migrations")

    openapi = commands.add_parser("openapi", help="write the OpenAPI document")
    openapi.add_argument("--output", type=Path, default=None)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.command in ("api", "all"):
        _serve(args)
    elif args.command == "migrate":
        settings = Settings()
        settings.ensure_data_dir()
        backup = migrate.upgrade(
            create_db_engine(settings.resolved_database_url), settings.data_dir / "backups"
        )
        if backup:
            print(f"backup: {backup}")
        print("schema is up to date")
    elif args.command == "openapi":
        _write_openapi(args.output)


APP = "thingprism.app:create_app"
STARTUP_FAILURE = 3


def _serve(args: argparse.Namespace) -> None:
    settings = Settings()
    host = args.host or settings.host
    port = args.port or settings.port
    if args.reload:
        uvicorn.run(APP, factory=True, host=host, port=port, reload=True, proxy_headers=True)
        return
    server = uvicorn.Server(uvicorn.Config(APP, factory=True, host=host, port=port, proxy_headers=True))
    if args.exit_on_stdin_close:
        _stop_when_stdin_closes(server)
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(STARTUP_FAILURE)


def _stop_when_stdin_closes(server: uvicorn.Server) -> None:
    """The parent keeps our stdin open for as long as it lives; end-of-file means it is gone."""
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
