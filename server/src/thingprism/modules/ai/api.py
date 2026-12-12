import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.integrations.web import Outbound
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .runner import Job, Runner
from .schemas import (
    AcceptIn,
    AIStatus,
    ConversationCreate,
    ConversationOut,
    ConversationSummary,
    ConversationUpdate,
    MessageCreate,
    MessageOut,
    ModelCatalogOut,
    ModelListIn,
    ModelListOut,
    ProviderCreate,
    ProviderOut,
    ProviderUpdate,
    RetryIn,
    RevertIn,
    RevertResult,
    SendResult,
    SuggestionOut,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.AI))],
    prefix="/api/workspaces/{workspace_id}/ai",
    tags=["ai"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Editor = Annotated[WorkspaceContext, Depends(require_role(Role.EDITOR))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


def secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def outbound(request: Request) -> Outbound:
    return request.app.state.outbound


def runner(request: Request) -> Runner:
    return request.app.state.ai_runner


Box = Annotated[SecretBox, Depends(secret_box)]
Net = Annotated[Outbound, Depends(outbound)]
Run = Annotated[Runner, Depends(runner)]


def _start(session: Session, run: Runner, job: Job | None) -> None:
    """The worker reads the reply row, so it starts only after the request's transaction commits."""
    session.commit()
    if job is not None:
        run.start(job)


@router.get("/status", operation_id="getAIStatus")
def get_status(ctx: Viewer, session: DB, box: Box) -> AIStatus:
    """Whether the assistant can be used, and why not. Manual editing never depends on it."""
    return service.get_status(session, ctx, box)


# ---------------------------------------------------------------- providers (admin)


@router.get("/providers", operation_id="listAIProviders")
def list_providers(ctx: Admin, session: DB, box: Box) -> list[ProviderOut]:
    return service.list_providers(session, ctx, box)


@router.post("/providers", status_code=201, operation_id="createAIProvider")
def create_provider(body: ProviderCreate, ctx: Admin, session: DB, box: Box) -> ProviderOut:
    """Add a model service (OpenAI or Anthropic protocol). The API key is encrypted and never returned."""
    return service.create_provider(session, ctx, body, box)


@router.patch("/providers/{provider_id}", operation_id="updateAIProvider")
def update_provider(
    provider_id: uuid.UUID, body: ProviderUpdate, ctx: Admin, session: DB, box: Box
) -> ProviderOut:
    return service.update_provider(session, ctx, provider_id, body, box)


@router.delete("/providers/{provider_id}", status_code=204, operation_id="deleteAIProvider")
def delete_provider(provider_id: uuid.UUID, ctx: Admin, session: DB) -> None:
    service.delete_provider(session, ctx, provider_id)


@router.post("/providers/{provider_id}/check", operation_id="checkAIProvider")
def check_provider(provider_id: uuid.UUID, ctx: Admin, session: DB, box: Box, net: Net) -> ProviderOut:
    """Send a tiny request to the model and record the outcome on the provider."""
    return service.check_provider(session, ctx, provider_id, box, net)


@router.get("/providers/{provider_id}/models", operation_id="getAIProviderModels")
def get_provider_models(provider_id: uuid.UUID, ctx: Admin, session: DB) -> ModelCatalogOut:
    """The models the saved service listed when last asked. ``stale`` means it should be refreshed."""
    return service.get_catalog(session, ctx, provider_id)


@router.post("/providers/{provider_id}/models/refresh", operation_id="refreshAIProviderModels")
def refresh_provider_models(
    provider_id: uuid.UUID, ctx: Admin, session: DB, box: Box, net: Net
) -> ModelCatalogOut:
    """Ask the saved service again which models it offers, with its saved key. A failure is returned in
    ``error`` and the previous list is kept."""
    return service.refresh_catalog(session, ctx, provider_id, box, net)


@router.post("/models", operation_id="listAIModels")
def list_models(body: ModelListIn, ctx: Admin, session: DB, box: Box, net: Net) -> ModelListOut:
    """Ask a model service which models it offers (``GET /models``), to choose from in the form."""
    return service.list_models(session, ctx, body, box, net)


# ---------------------------------------------------------------- conversations


@router.get("/conversations", operation_id="listConversations")
def list_conversations(
    ctx: Editor, session: DB, work_id: uuid.UUID | None = None
) -> list[ConversationSummary]:
    """The current member's conversations, newest first; with ``work_id``, those about that work."""
    return service.list_conversations(session, ctx, work_id)


@router.post("/conversations", status_code=201, operation_id="createConversation")
def create_conversation(body: ConversationCreate, ctx: Editor, session: DB) -> ConversationOut:
    return service.create_conversation(session, ctx, body)


@router.get("/conversations/{conversation_id}", operation_id="getConversation")
def get_conversation(conversation_id: uuid.UUID, ctx: Editor, session: DB) -> ConversationOut:
    return service.get_conversation(session, ctx, conversation_id)


@router.patch("/conversations/{conversation_id}", operation_id="updateConversation")
def update_conversation(
    conversation_id: uuid.UUID, body: ConversationUpdate, ctx: Editor, session: DB
) -> ConversationOut:
    return service.update_conversation(session, ctx, conversation_id, body)


@router.delete("/conversations/{conversation_id}", status_code=204, operation_id="deleteConversation")
def delete_conversation(conversation_id: uuid.UUID, ctx: Editor, session: DB) -> None:
    service.delete_conversation(session, ctx, conversation_id)


@router.post("/conversations/{conversation_id}/messages", status_code=201, operation_id="sendMessage")
def send_message(
    conversation_id: uuid.UUID, body: MessageCreate, ctx: Editor, session: DB, box: Box, net: Net, run: Run
) -> SendResult:
    """Ask the assistant. Returns at once with the reply ``running``; poll ``getMessage`` for progress.

    One reply runs per conversation at a time (409 ``generation_running``). Repeating a
    ``request_id`` returns the first result instead of generating again.
    """
    result, job = service.send_message(session, ctx, conversation_id, body, box, net)
    _start(session, run, job)
    return result


@router.get("/messages/{message_id}", operation_id="getMessage")
def get_message(message_id: uuid.UUID, ctx: Editor, session: DB) -> MessageOut:
    return service.get_message(session, ctx, message_id)


@router.post("/messages/{message_id}/cancel", operation_id="cancelMessage")
def cancel_message(message_id: uuid.UUID, ctx: Editor, session: DB) -> MessageOut:
    return service.cancel_message(session, ctx, message_id)


@router.post("/messages/{message_id}/retry", status_code=201, operation_id="retryMessage")
def retry_message(
    message_id: uuid.UUID, body: RetryIn, ctx: Editor, session: DB, box: Box, net: Net, run: Run
) -> SendResult:
    """Generate a new reply to the same question with the current model settings."""
    result, job = service.retry_message(session, ctx, message_id, body, box, net)
    _start(session, run, job)
    return result


# ---------------------------------------------------------------- suggestions


@router.post("/suggestions/{suggestion_id}/accept", operation_id="acceptSuggestion")
def accept_suggestion(suggestion_id: uuid.UUID, body: AcceptIn, ctx: Editor, session: DB) -> SuggestionOut:
    """Record that the editor applied the suggestion, with the revisions before and after."""
    return service.accept_suggestion(session, ctx, suggestion_id, body)


@router.post("/suggestions/{suggestion_id}/discard", operation_id="discardSuggestion")
def discard_suggestion(suggestion_id: uuid.UUID, ctx: Editor, session: DB) -> SuggestionOut:
    return service.discard_suggestion(session, ctx, suggestion_id)


@router.post("/suggestions/{suggestion_id}/revert", operation_id="revertSuggestion")
def revert_suggestion(suggestion_id: uuid.UUID, body: RevertIn, ctx: Editor, session: DB) -> RevertResult:
    """Undo an accepted suggestion: restore the revision from before it (recorded as a new revision)."""
    return service.revert_suggestion(session, ctx, suggestion_id, body)
