from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from thingprism import __version__

from .migrate import current_revision, head_revision

router = APIRouter(prefix="/api", tags=["system"])
VERSION_HEADER = "X-ThingPrism-Version"


class VersionHeaderMiddleware:
    """Every response names the version that answered. A page loaded before the server was updated
    sees the new version on its next request and offers to reload (the old page's code may not
    match the new API, and its lazily loaded files are gone)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_version(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append(VERSION_HEADER, __version__)
            await send(message)

        await self.app(scope, receive, send_with_version)


class Health(BaseModel):
    status: str
    version: str
    commit: str
    database: str
    schema_revision: str | None
    schema_head: str | None


@router.get("/health", operation_id="getHealth")
def health(request: Request) -> Health:
    engine = request.app.state.engine
    url = engine.url.render_as_string(hide_password=False)
    revision = current_revision(engine)
    head = head_revision(url)
    return Health(
        status="ok" if revision == head else "migration_pending",
        version=__version__,
        commit=request.app.state.settings.commit,
        database=engine.dialect.name,
        schema_revision=revision,
        schema_head=head,
    )
