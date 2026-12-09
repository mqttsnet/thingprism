"""FastAPI assembly. ``create_app`` is the single entry point (uvicorn factory and tests)."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session, sessionmaker

from thingprism import __version__
from thingprism.core import health, migrate
from thingprism.core.config import Settings
from thingprism.core.crypto import SecretBox
from thingprism.core.db import create_db_engine, create_session_factory
from thingprism.core.errors import install_error_handlers
from thingprism.core.security import CSRFMiddleware, new_token
from thingprism.integrations.mail import SmtpMailer
from thingprism.integrations.oauth import OAuthClient, OAuthProvider
from thingprism.integrations.storage import LocalBlobStore
from thingprism.integrations.web import Outbound
from thingprism.modules.admin import api as admin_api
from thingprism.modules.ai import api as ai_api
from thingprism.modules.ai.runner import Runner
from thingprism.modules.content import api as content_api
from thingprism.modules.identity import api as identity_api
from thingprism.modules.identity import oauth as identity_oauth
from thingprism.modules.identity import service as identity
from thingprism.modules.media import api as media_api
from thingprism.modules.research import api as research_api
from thingprism.modules.workspace import api as workspace_api

log = logging.getLogger("thingprism")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_data_dir()
    engine = create_db_engine(settings.resolved_database_url)
    if settings.auto_migrate:
        migrate.upgrade(engine, backup_dir=settings.data_dir / "backups")
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.ai_runner = Runner(session_factory)
        try:
            yield
        finally:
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
    app.state.oauth_clients = identity_oauth.clients_from_settings(settings)
    app.state.mailer = _mailer(settings)
    _log_sign_in_providers(settings, app.state.oauth_clients)

    install_error_handlers(app)
    app.add_middleware(CSRFMiddleware)
    app.include_router(health.router)
    app.include_router(identity_api.router)
    app.include_router(admin_api.router)
    app.include_router(workspace_api.router)
    app.include_router(media_api.router)
    app.include_router(content_api.router)
    app.include_router(research_api.router)
    app.include_router(ai_api.router)

    if settings.web_dist and (settings.web_dist / "index.html").is_file():
        _mount_spa(app, settings.web_dist)
    return app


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


def _mailer(settings: Settings) -> SmtpMailer | None:
    if not settings.smtp_host:
        return None
    return SmtpMailer(
        host=settings.smtp_host,
        port=settings.smtp_port,
        sender=settings.mail_from or settings.smtp_username or "",
        security=settings.smtp_security,
        username=settings.smtp_username,
        password=settings.smtp_password.get_secret_value() if settings.smtp_password else None,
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
