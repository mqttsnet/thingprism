"""FastAPI assembly. ``create_app`` is the single entry point (uvicorn factory and tests)."""

import json
import logging
import os
import time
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

from thingprism import __version__
from thingprism.core import health, logbuffer, migrate
from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import create_db_engine, create_session_factory
from thingprism.core.errors import install_error_handlers
from thingprism.core.lease import Leadership
from thingprism.core.ratelimit import RateLimit
from thingprism.core.security import ClientMiddleware, CSRFMiddleware, SecurityHeadersMiddleware, new_token
from thingprism.integrations.mail import Server, SmtpMailer
from thingprism.integrations.oauth import OAuthClient, OAuthProvider
from thingprism.integrations.storage import LocalBlobStore
from thingprism.integrations.web import Outbound
from thingprism.modules.accounts import api as accounts_api
from thingprism.modules.accounts import service as accounts
from thingprism.modules.admin import api as admin_api
from thingprism.modules.agent import api as agent_api
from thingprism.modules.agent.runner import AgentRunner
from thingprism.modules.agent.service import Deps as AgentDeps
from thingprism.modules.ai import api as ai_api
from thingprism.modules.ai.runner import Runner
from thingprism.modules.audit import api as audit_api
from thingprism.modules.channels import api as channels_api
from thingprism.modules.channels.service import Deps as ChannelDeps
from thingprism.modules.channels.worker import OfficialPublisher
from thingprism.modules.content import api as content_api
from thingprism.modules.diagnostics import api as diagnostics_api
from thingprism.modules.dispatch import api as dispatch_api
from thingprism.modules.dispatch import embedded
from thingprism.modules.identity import api as identity_api
from thingprism.modules.identity import oauth as identity_oauth
from thingprism.modules.identity import service as identity
from thingprism.modules.insights import api as insights_api
from thingprism.modules.mcp import api as mcp_api
from thingprism.modules.media import api as media_api
from thingprism.modules.metrics import api as metrics_api
from thingprism.modules.notifications import api as notifications_api
from thingprism.modules.notifications.mailer import Mailer
from thingprism.modules.platforms import api as platforms_api
from thingprism.modules.publishing import api as publishing_api
from thingprism.modules.research import api as research_api
from thingprism.modules.updates import api as updates_api
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.checker import UpdateChecker
from thingprism.modules.workspace import api as workspace_api

log = logging.getLogger("thingprism")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_data_dir()
    logbuffer.install()
    engine = create_db_engine(settings.resolved_database_url)
    if settings.auto_migrate:
        migrate.upgrade(engine, backup_dir=settings.data_dir / "backups", build=settings.build)
    session_factory = create_session_factory(engine)

    single_process = engine.dialect.name == "sqlite"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.ai_runner = Runner(session_factory)
        background = _Background(app, settings, session_factory, single_process=single_process)
        leadership = Leadership(
            session_factory,
            background.lead,
            shared=not single_process,
            ttl=settings.scheduler_lease_seconds,
        )
        app.state.leadership = leadership
        leadership.start()
        try:
            yield
        finally:
            leadership.stop()
            app.state.ai_runner.shutdown()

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
    app.state.blob_store = LocalBlobStore(settings.data_dir / "blobs")
    app.state.blob_store.remove_stale_temp()
    app.state.secret_box = SecretBox(settings.load_secret_key())
    app.state.outbound = Outbound()
    app.state.update_context = updates.Context(
        version=__version__,
        deployment=settings.deployment,
        database=engine.dialect.name,
        enabled=settings.update_check,
        url=settings.update_url,
        transport=app.state.outbound.transport,
    )
    # PostgreSQL: the runner's frames and the member's polls may reach different replicas.
    app.state.session_hub = accounts.new_session_hub(shared=not single_process)
    app.state.channel_deps = ChannelDeps(
        box=app.state.secret_box,
        store=app.state.blob_store,
        transport=app.state.outbound.transport,
        origins=_official_origins(settings),
    )
    app.state.oauth_clients = identity_oauth.clients_from_settings(settings)
    # The deployer's mail server (THINGPRISM_SMTP_*) sends sign-up codes and super admin test mail;
    # ``app.state.mailer`` sends invitations and notifications through each workspace's own server.
    app.state.system_mailer = _system_mailer(settings)
    # Per client address: sign-ups and emailed codes (each code request also counts per address).
    # Counted in the database, so the limits hold across replicas.
    app.state.signup_limits = {
        "register": RateLimit(session_factory, "register", 10, 3600),
        "code": RateLimit(session_factory, "code", 20, 3600),
    }
    _log_sign_in_providers(settings, app.state.oauth_clients)

    install_error_handlers(app)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(health.VersionHeaderMiddleware)
    # Added last, so they wrap everything: the client is known before any route or dependency runs,
    # and every response, errors included, carries the headers.
    app.add_middleware(ClientMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.include_router(health.router)
    app.include_router(identity_api.router)
    app.include_router(admin_api.router)
    app.include_router(workspace_api.router)
    app.include_router(media_api.router)
    app.include_router(content_api.router)
    app.include_router(platforms_api.router)
    app.include_router(research_api.router)
    app.include_router(ai_api.router)
    app.include_router(audit_api.router)
    app.include_router(audit_api.security)
    app.include_router(accounts_api.router)
    app.include_router(publishing_api.router)
    app.include_router(insights_api.router)
    app.include_router(metrics_api.router)
    app.include_router(diagnostics_api.router)
    app.include_router(dispatch_api.router)
    app.include_router(notifications_api.router)
    app.include_router(notifications_api.admin)
    app.include_router(agent_api.router)
    app.include_router(channels_api.router)
    app.include_router(channels_api.public)
    app.include_router(mcp_api.router)
    app.include_router(mcp_api.protocol)
    app.include_router(updates_api.router)

    if settings.web_dist and (settings.web_dist / "index.html").is_file():
        _mount_spa(app, settings.web_dist)
    return app


class _Background:
    """The loops one process runs for the whole installation: the sweeper (interrupted jobs,
    abandoned browser sessions, login checks), mail, AI tasks, official publishing and metrics,
    update checks and, with ``THINGPRISM_EMBEDDED_RUNNER``, this server's runner. They run in the
    process holding the scheduler lease (``core/lease.py``): two processes would send the same mail,
    renew the same platform tokens or open the same browser profiles. A fresh set is made for each
    turn this process holds the lease; ``app.state`` keeps the latest, so routes can always reach
    them (a kick to a process that does not hold the lease is harmless: the holder looks every few
    seconds)."""

    def __init__(
        self, app: FastAPI, settings: Settings, factory: sessionmaker[Session], *, single_process: bool
    ) -> None:
        self._app = app
        self._settings = settings
        self._factory = factory
        self._single_process = single_process
        self._loops: list[_Loop] = []
        self._build()
        self._fresh = True

    def _build(self) -> None:
        app, settings, factory = self._app, self._settings, self._factory
        lead = settings.login_check_lead_hours
        sweeper = embedded.Sweeper(
            factory, app.state.session_hub, check_lead=timedelta(hours=lead) if lead > 0 else None
        )
        mailer = Mailer(factory, app.state.secret_box, delay=timedelta(seconds=settings.notify_delay_seconds))
        agents = AgentRunner(
            factory,
            AgentDeps(
                box=app.state.secret_box, outbound=app.state.outbound, embedded=bool(settings.embedded_runner)
            ),
        )
        publisher = OfficialPublisher(factory, app.state.channel_deps)
        update_checker = UpdateChecker(factory, app.state.update_context)
        self._loops = [sweeper, mailer, agents, publisher, update_checker]
        if settings.embedded_runner:
            self._loops.append(
                embedded.EmbeddedRunners(
                    factory,
                    data_dir=settings.data_dir,
                    box=app.state.secret_box,
                    hub=app.state.session_hub,
                    store=app.state.blob_store,
                    check_url=settings.proxy_check_url,
                    max_browsers=settings.runner_max_browsers,
                    origins=_platform_origins(settings),
                )
            )
        app.state.mailer = mailer
        app.state.agent_runner = agents
        app.state.official_publisher = publisher

    def lead(self) -> Callable[[], None]:
        """This process now holds the lease: finish what the previous holder left, then start."""
        if not self._fresh:
            self._build()
        self._fresh = False
        embedded.recover(self._factory, everything=self._single_process)
        started: list[_Loop] = []
        try:
            for loop in self._loops:
                loop.start()
                started.append(loop)
        except Exception:
            for loop in started:
                loop.stop()
            raise
        return self._stop

    def _stop(self) -> None:
        for loop in self._loops:
            loop.stop()


class _Loop(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...


def _platform_origins(settings: Settings) -> dict[str, str] | None:
    if not settings.platform_origins:
        return None
    origins = json.loads(settings.platform_origins)
    log.warning("Platform sites are redirected for testing: %s", origins)
    return {str(k): str(v) for k, v in origins.items()}


def _official_origins(settings: Settings) -> dict[str, str] | None:
    if not settings.official_origins:
        return None
    origins = json.loads(settings.official_origins)
    log.warning("Official platform APIs are redirected for testing: %s", origins)
    return {str(k): str(v) for k, v in origins.items()}


def _setup_token(settings: Settings, session_factory: sessionmaker[Session]) -> str | None:
    """While no user exists, the first admin must present this token (printed in the log, saved to a file)."""
    with session_factory() as session:
        if identity.has_users(session):
            return None
    path = settings.data_dir / "setup-token"
    if settings.setup_token:
        token = settings.setup_token
        path.write_text(token + "\n")
        os.chmod(path, 0o600)
    else:
        token = _shared_token(path)
    log.warning("First-run setup: open the web UI and enter the setup token from %s", path)
    if not settings.setup_token:
        log.warning("Setup token: %s", token)
    return token


def _shared_token(path: Path) -> str:
    """The token in ``path``, written there first if there is none. Replicas sharing the data volume
    all take the first one's token, whichever of them the setup page reaches; a server started again
    before setup keeps it."""
    for _ in range(20):
        try:
            existing = path.read_text().strip()
        except FileNotFoundError:
            existing = ""
        if existing:
            return existing
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            time.sleep(0.1)  # another process is writing it
            continue
        token = new_token()
        with os.fdopen(fd, "w") as out:
            out.write(token + "\n")
        return token
    # An empty file nobody writes to (left by a process that stopped while writing it).
    token = new_token()
    path.write_text(token + "\n")
    os.chmod(path, 0o600)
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
        if path and candidate.is_file() and candidate.is_relative_to(dist):
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
