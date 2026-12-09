from fastapi import APIRouter, Request
from pydantic import BaseModel

from thingprism import __version__

from .migrate import current_revision, head_revision

router = APIRouter(prefix="/api", tags=["system"])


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
