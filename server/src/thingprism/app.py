"""FastAPI assembly. ``create_app`` is the single entry point (uvicorn factory and tests)."""

import logging
import os
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from email.utils import parseaddr
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session, sessionmaker

from thingprism import __version__, backup
from thingprism.core import health, live, logbuffer
from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import create_db_engine, create_session_factory
from thingprism.core.errors import install_error_handlers
from thingprism.core.lease import Leadership
from thingprism.core.ratelimit import RateLimit
from thingprism.core.security import ClientMiddleware, CSRFMiddleware, SecurityHeadersMiddleware, new_token
from thingprism.core.shell import EntryCodes
from thingprism.housekeeping import Housekeeper
from thingprism.integrations.mail import Server, SmtpMailer
from thingprism.integrations.oauth import OAuthClient, OAuthProvider
from thingprism.integrations.web import AddressRule, Outbound
from thingprism.modules.accounts import api as accounts_api
from thingprism.modules.accounts.keeper import AccountKeeper
from thingprism.modules.activity import api as activity_api
from thingprism.modules.admin import api as admin_api
from thingprism.modules.audit import api as audit_api
from thingprism.modules.backups import api as backups_api
from thingprism.modules.backups.worker import DailyBackup
from thingprism.modules.computer import api as computer_api
from thingprism.modules.devices import api as devices_api
from thingprism.modules.devices import pairing_api, runner_api
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.embedded import EmbeddedRunners, runner_folder
from thingprism.modules.devices.newest import NewestTools
from thingprism.modules.devices.sealed_requests import SealedRequests
from thingprism.modules.diagnostics import api as diagnostics_api
from thingprism.modules.environments import api as environments_api
from thingprism.modules.folders import api as folders_api
from thingprism.modules.forwarding import api as forwarding_api
from thingprism.modules.forwarding.worker import Forwarder
from thingprism.modules.gateway import api as gateway_api
from thingprism.modules.gateway.listener import GatewayListener
from thingprism.modules.gateway.serving import Gateway
from thingprism.modules.gateway.worker import ModelLists
from thingprism.modules.identity import api as identity_api
from thingprism.modules.identity import oauth as identity_oauth
from thingprism.modules.identity import service as identity
from thingprism.modules.instances import api as instances_api
from thingprism.modules.instances import service as instances
from thingprism.modules.instances.keeper import InstanceKeeper
from thingprism.modules.live import api as live_api
from thingprism.modules.logs import api as logs_api
from thingprism.modules.logs import files as log_files
from thingprism.modules.logs.keeper import LogKeeper
from thingprism.modules.mcp import api as mcp_api
from thingprism.modules.mcp.public import PublicServers
from thingprism.modules.notifications import api as notifications_api
from thingprism.modules.notifications.mailer import Mailer
from thingprism.modules.pools import api as pools_api
from thingprism.modules.proxies import api as proxies_api
from thingprism.modules.proxies.worker import ProxyMonitor
from thingprism.modules.sync import api as sync_api
from thingprism.modules.sync import service as sync
from thingprism.modules.sync.exchanging import Tools
from thingprism.modules.sync.syncer import Syncer
from thingprism.modules.team import api as team_api
from thingprism.modules.todo import api as todo_api
from thingprism.modules.toolkit import api as toolkit_api
from thingprism.modules.toolkit import service as toolkit
from thingprism.modules.toolkit.worker import SkillUpdates
from thingprism.modules.transfer import api as transfer_api
from thingprism.modules.updates import api as updates_api
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.checker import UpdateChecker
from thingprism.modules.usage import api as usage_api
from thingprism.modules.vault import api as vault_api
from thingprism.modules.vault import service as vault
from thingprism.modules.webviews import api as webviews_api
from thingprism.modules.webviews import service as webviews
from thingprism.modules.webviews import shell_api as webviews_shell
from thingprism.modules.webviews.exits import exits as page_exits
from thingprism.modules.workspace import api as workspace_api
from thingprism.modules.workspace import shell_api as workspace_shell_api
from thingprism.runner import keeping
from thingprism.runner.connections import Connections
from thingprism.runner.workers import Workers

log = logging.getLogger("thingprism")


class Worker(Protocol):
    """A background thread of the server."""

    def start(self) -> None: ...

    def stop(self) -> None: ...


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_data_dir()
    logbuffer.install()
    engine = create_db_engine(settings.resolved_database_url)
    if settings.auto_migrate:
        backup.upgrade(settings, engine)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        box: SecretBox = app.state.secret_box
        technical = log_files.install(settings.data_dir, "server")
        mailer = Mailer(
            session_factory,
            box,
            delay=timedelta(seconds=settings.notify_delay_seconds),
            rule=lambda: app.state.outbound.addresses,
        )
        app.state.mailer = mailer
        local_workers: list[Worker] = [
            # The log comes first and goes last: it hears about all the others.
            app.state.log_keeper,
            app.state.gateway_listener,
        ]
        if app.state.workers is not None:
            local_workers.append(app.state.workers)

        def start_scheduled() -> Callable[[], None]:
            scheduled: list[Worker] = [
                mailer,
                Forwarder(session_factory, box, lambda: app.state.outbound),
                UpdateChecker(session_factory, app.state.update_context),
                app.state.newest_tools,
                app.state.proxy_monitor,
                AccountKeeper(session_factory, box=box, outbound=app.state.outbound),
                InstanceKeeper(session_factory, box=box),
                Housekeeper(session_factory),
                DailyBackup(session_factory, settings, engine),
                app.state.gateway_models,
                SkillUpdates(
                    session_factory, enabled=settings.update_check, transport=app.state.outbound.transport
                ),
            ]
            if settings.embedded_runner:
                scheduled.append(EmbeddedRunners(session_factory, settings=settings))
            if app.state.syncer is not None:
                scheduled.append(app.state.syncer)
            with session_factory.begin() as session:
                webviews.after_a_start(session)
            for worker in scheduled:
                worker.start()

            def stop_scheduled() -> None:
                for worker in reversed(scheduled):
                    worker.stop()

            return stop_scheduled

        app.state.leadership = leadership = Leadership(
            session_factory,
            start_scheduled,
            shared=not settings.is_sqlite,
            ttl=settings.scheduler_lease_seconds,
        )
        for worker in local_workers:
            worker.start()
        leadership.start()
        try:
            yield
        finally:
            leadership.stop()
            for worker in reversed(local_workers):
                worker.stop()
            page_exits.close_all()
            await app.state.gateway.close()
            app.state.public_mcp.close()
            log_files.remove(technical)

    app = FastAPI(
        title="ThingPrism",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.setup_token = _setup_token(settings, session_factory)
    app.state.secret_box = SecretBox(settings.load_secret_key())
    devices.configure(box=app.state.secret_box, container=settings.deployment == "docker")
    instances.configure(box=app.state.secret_box)
    addresses = AddressRule(own_network=settings.allow_private_addresses)
    toolkit.configure(box=app.state.secret_box, data_dir=settings.data_dir, addresses=addresses)
    sync.configure(box=app.state.secret_box)
    with session_factory() as session:
        devices.learn_custom_tools(session)
    # The other servers this computer works for. A server in a container is nobody's computer.
    here = settings.embedded_runner and settings.deployment != "docker"
    app.state.workers = Workers(Connections(runner_folder(settings))) if here else None
    app.state.join_limit = RateLimit(10, 600)  # per address: wrong codes for connecting a computer
    app.state.vault_writes = RateLimit(10, 60)  # per computer: new boxes
    app.state.vault_tries = RateLimit(40, 60)  # and all tries, also when somebody else was faster
    app.state.log_keeper = LogKeeper(session_factory, settings.data_dir)
    app.state.proxy_monitor = ProxyMonitor(
        session_factory, app.state.secret_box, settings.proxy_check_url, addresses=addresses
    )
    app.state.syncer = (
        None
        if settings.deployment == "docker"  # nobody's computer: it keeps the boxes of others
        else Syncer(
            Tools(session_factory, app.state.secret_box, settings.data_dir, app.state.proxy_monitor.check)
        )
    )
    app.state.gateway = Gateway(session_factory, app.state.secret_box, addresses=addresses)
    app.state.gateway_models = ModelLists(session_factory, app.state.secret_box, app.state.gateway)
    app.state.public_mcp = PublicServers.on_this_computer(addresses)
    app.state.gateway_listener = GatewayListener(app, settings.port + 1, [gateway_api.protocol, mcp_api.door])
    app.state.outbound = Outbound(addresses=addresses)
    app.state.update_context = updates.Context(
        version=__version__,
        deployment=settings.deployment,
        database=engine.dialect.name,
        enabled=settings.update_check,
        url=settings.update_url,
        transport=app.state.outbound.transport,
        count_remote=devices.count_remote,
    )
    app.state.newest_tools = NewestTools(session_factory, app.state.update_context, settings.npm_registry_url)
    app.state.entry_codes = EntryCodes()
    app.state.oauth_clients = identity_oauth.clients_from_settings(settings)
    # The deployer's mail server (THINGPRISM_SMTP_*) sends sign-up codes and super admin test mail;
    # ``app.state.mailer`` sends invitations and notifications through each workspace's own server.
    app.state.system_mailer = _system_mailer(settings)
    # Per user: messages to a place notifications are forwarded to, sent to try it.
    app.state.forward_limit = RateLimit(20, 3600)
    # Per client address: sign-ups and emailed codes (each code request also counts per address).
    app.state.signup_limits = {"register": RateLimit(10, 3600), "code": RateLimit(20, 3600)}
    _log_sign_in_providers(settings, app.state.oauth_clients)

    install_error_handlers(app)
    app.add_middleware(SealedRequests, key_of=_channel_keys(session_factory))
    app.add_middleware(
        SealedRequests, key_of=_vault_keys(session_factory, app.state.secret_box), place=keeping.PLACE
    )
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(health.VersionHeaderMiddleware)
    app.add_middleware(live.PositionHeader)
    # Added last, so they wrap everything: the client is known before any route or dependency runs,
    # and every response, errors included, carries the headers.
    app.add_middleware(ClientMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, in_the_app=settings.deployment == "desktop")
    app.include_router(health.router)
    app.include_router(identity_api.router)
    app.include_router(admin_api.router)
    app.include_router(workspace_api.router)
    app.include_router(workspace_shell_api.router)
    app.include_router(audit_api.router)
    app.include_router(audit_api.security)
    app.include_router(accounts_api.router)
    app.include_router(transfer_api.router)
    app.include_router(sync_api.router)
    app.include_router(environments_api.router)
    app.include_router(pools_api.router)
    app.include_router(usage_api.router)
    app.include_router(activity_api.router)
    app.include_router(team_api.router)
    app.include_router(proxies_api.router)
    app.include_router(pairing_api.router)  # before the one that reads what follows /devices/ as an id
    app.include_router(pairing_api.computers)
    app.include_router(computer_api.router)
    app.include_router(vault_api.router)
    app.include_router(vault_api.computers)
    app.include_router(devices_api.router)
    app.include_router(runner_api.router)
    app.include_router(folders_api.router)  # before /instances/{instance_id}
    app.include_router(instances_api.router)
    app.include_router(webviews_api.router)
    app.include_router(webviews_shell.router)
    app.include_router(gateway_api.router)
    app.include_router(gateway_api.keys)
    app.include_router(gateway_api.protocol)
    app.include_router(toolkit_api.router)
    app.include_router(toolkit_api.returning)
    app.include_router(live_api.router())
    app.include_router(logs_api.router)
    app.include_router(diagnostics_api.router)
    app.include_router(notifications_api.router)
    app.include_router(notifications_api.admin)
    app.include_router(forwarding_api.router)
    app.include_router(todo_api.router)
    app.include_router(mcp_api.door)
    app.include_router(updates_api.router)
    app.include_router(backups_api.router)

    if settings.web_dist and (settings.web_dist / "index.html").is_file():
        _mount_spa(app, settings.web_dist)
    return app


def _channel_keys(session_factory: sessionmaker[Session]) -> Callable[[uuid.UUID], bytes | None]:
    def key_of(device_id: uuid.UUID) -> bytes | None:
        with session_factory() as session:
            return devices.channel_key(session, device_id)

    return key_of


def _vault_keys(factory: sessionmaker[Session], box: SecretBox) -> Callable[[uuid.UUID], bytes | None]:
    """Apart from those of ``_channel_keys``: these computers choose their numbers themselves, and must not be
    taken for one that starts windows because they chose its number."""

    def key_of(computer_id: uuid.UUID) -> bytes | None:
        with factory() as session:
            return vault.channel_key(session, box, computer_id)

    return key_of


def _setup_token(settings: Settings, session_factory: sessionmaker[Session]) -> str | None:
    """While no user exists, the first admin must present this token (printed in the log, saved to a file)."""
    with session_factory() as session:
        if identity.has_users(session):
            return None
    token = settings.setup_token or new_token()
    path = settings.data_dir / "setup-token"
    path.write_text(token + "\n")
    os.chmod(path, 0o600)
    log.warning("First-run setup: open the web UI and enter the setup token from %s", path)
    if not settings.setup_token:
        log.warning("Setup token: %s", token)
    return token


def _system_mailer(settings: Settings) -> SmtpMailer | None:
    if not settings.smtp_host:
        return None
    name, address = parseaddr(settings.mail_from or settings.smtp_username or "")
    return SmtpMailer(
        Server(
            host=settings.smtp_host,
            port=settings.smtp_port,
            security=settings.smtp_security,
            username=settings.smtp_username or "",
            password=settings.smtp_password.get_secret_value() if settings.smtp_password else None,
            from_address=address,
            from_name=name,
        )
    )


def _log_sign_in_providers(settings: Settings, clients: dict[OAuthProvider, OAuthClient]) -> None:
    """Deployers register this callback address with Google or GitHub."""
    base = settings.public_url or "<this server's address>"
    for provider, client in clients.items():
        log.info(
            "Sign-in with %s is on. Callback: %s/api/auth/oauth/%s/callback", client.name, base, provider
        )
    if clients and not settings.public_url:
        log.warning("Set THINGPRISM_PUBLIC_URL so the sign-in callback address is right behind a proxy")


def _mount_spa(app: FastAPI, dist: Path) -> None:
    dist = dist.resolve()
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
    index = dist / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (dist / path).resolve()
        # A page names the scripts of its own build, so an old one must not be kept (index.html, board.html).
        fresh = {"Cache-Control": "no-cache"}
        if path and candidate.is_file() and candidate.is_relative_to(dist):
            return FileResponse(candidate, headers=fresh if candidate.suffix == ".html" else None)
        return FileResponse(index, headers=fresh)
