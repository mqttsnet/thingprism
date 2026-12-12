import enum
import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from thingprism.modules.content.schemas import RevisionResult


class Task(enum.StrEnum):
    CHAT = "chat"
    OUTLINE = "outline"
    DRAFT = "draft"
    POLISH = "polish"
    SHORTEN = "shorten"
    REWRITE = "rewrite"
    ADAPT = "adapt"
    """Rewrite a platform version for its platform: title, text and topics."""


EDIT_TASKS = frozenset({Task.POLISH, Task.SHORTEN, Task.REWRITE})
"""Rewrite a selection: the reply becomes a ``replace`` suggestion."""
WRITE_TASKS = frozenset({Task.OUTLINE, Task.DRAFT})
"""Write new text for a work: the reply becomes an ``insert`` suggestion."""
DOCUMENT_TASKS = EDIT_TASKS | WRITE_TASKS | {Task.ADAPT}
"""Tasks that work on an open document."""


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class MessageStatus(enum.StrEnum):
    DONE = "done"
    RUNNING = "running"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SuggestionKind(enum.StrEnum):
    REPLACE = "replace"
    """Replace the selection it was made for."""
    INSERT = "insert"
    """Add to the document (at the end, or as the whole body of an empty document)."""
    ADAPT = "adapt"
    """Replace a platform version's title, text and topics (``fields``); its pictures stay."""


class SuggestionStatus(enum.StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DISCARDED = "discarded"
    REVERTED = "reverted"
    """Accepted, then undone by restoring the revision from before."""


class Protocol(enum.StrEnum):
    OPENAI = "openai"
    """OpenAI-compatible Chat Completions: ``<base>/chat/completions`` with a Bearer key."""
    ANTHROPIC = "anthropic"
    """Anthropic Messages: ``<base>/v1/messages`` with an ``x-api-key`` header."""


class KeyStatus(enum.StrEnum):
    NONE = "none"
    OK = "ok"
    UNREADABLE = "unreadable"
    """Sealed with another secret key: an administrator must enter it again."""


# ---------------------------------------------------------------- providers


ModelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
MAX_MODELS = 500
"""Most models an administrator can choose one by one."""
MAX_CATALOG = 2000
"""Most models kept from a service's list."""


class ProviderOut(BaseModel):
    id: uuid.UUID
    name: str
    protocol: Protocol
    base_url: str
    model: str
    """The default model."""
    models: list[str]
    """All models members may choose from, the default one first."""
    all_models: bool
    """Members may choose any model the service lists (``catalog_count`` of them), not only chosen ones."""
    selected_models: list[str]
    """The models chosen one by one, without the default one; kept while ``all_models`` is on."""
    catalog_count: int
    catalog_at: datetime | None
    """When the service's model list was last read."""
    catalog_error: str | None
    """Why the last refresh of the list failed; the previous list is kept."""
    key_hint: str
    key_status: KeyStatus
    is_default: bool
    enabled: bool
    checked_at: datetime | None
    check_ok: bool | None
    check_message: str | None
    updated_at: datetime


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    protocol: Protocol = Protocol.OPENAI
    base_url: str = Field(min_length=1, max_length=2048)
    model: ModelName
    models: list[ModelName] = Field(default_factory=list, max_length=MAX_MODELS)
    all_models: bool | None = None
    """Offer every model the service lists. Unset: on when no ``models`` are chosen."""
    catalog: list[ModelName] | None = Field(default=None, max_length=MAX_CATALOG)
    """The list the form read from the service (``listAIModels``), kept as the service's model list."""
    api_key: str | None = Field(default=None, max_length=500)
    is_default: bool = False


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    protocol: Protocol | None = None
    base_url: str | None = Field(default=None, min_length=1, max_length=2048)
    model: ModelName | None = None
    models: list[ModelName] | None = Field(default=None, max_length=MAX_MODELS)
    all_models: bool | None = None
    catalog: list[ModelName] | None = Field(default=None, max_length=MAX_CATALOG)
    """The list the form read from the service. Unset: kept, unless the address, protocol or key changes."""
    api_key: str | None = Field(default=None, max_length=500)
    """Leave unset to keep the stored key; an empty string removes it."""
    is_default: bool | None = None
    enabled: bool | None = None


class ModelListIn(BaseModel):
    """Ask a service which models it offers, before or after saving it."""

    protocol: Protocol = Protocol.OPENAI
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=500)
    provider_id: uuid.UUID | None = None
    """Use this saved configuration's key when ``api_key`` is empty."""


class ModelListOut(BaseModel):
    models: list[str]


class ModelCatalogOut(BaseModel):
    """The models a saved service listed when last asked."""

    models: list[str]
    fetched_at: datetime | None
    error: str | None
    """Why the last refresh failed; ``models`` is then the previous list."""
    stale: bool
    """Never read, or read more than a day ago: refresh it."""


class ModelChoice(BaseModel):
    """A model members can pick in a conversation."""

    provider_id: uuid.UUID
    provider_name: str
    model: str
    is_default: bool
    """The workspace default: the default provider's default model."""


class AIStatus(BaseModel):
    available: bool
    reason: str | None
    """``not_configured`` or ``key_unreadable`` when not available."""
    message: str | None
    provider_name: str | None
    model: str | None
    choices: list[ModelChoice] = Field(default_factory=list)
    """Every model of every enabled provider whose key can be read, the default first."""


# ---------------------------------------------------------------- conversations


class Selection(BaseModel):
    """A range of the editor document (ProseMirror positions) and its text when the request was made."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str = Field(min_length=1, max_length=8000)
    inline: bool = False
    """The range lies within one paragraph or heading."""


class CitedSource(BaseModel):
    n: int
    id: uuid.UUID
    title: str
    url: str | None
    kind: str


class MessageContext(BaseModel):
    document_id: uuid.UUID | None = None
    draft_version: int | None = None
    base_revision_id: uuid.UUID | None = None
    selection: Selection | None = None
    source_ids: list[uuid.UUID] = Field(default_factory=list)
    sources: list[CitedSource] = Field(default_factory=list)
    """On replies: the sources given to the model, numbered as it was asked to cite them."""


class SuggestionOut(BaseModel):
    id: uuid.UUID
    message_id: uuid.UUID
    document_id: uuid.UUID
    kind: SuggestionKind
    base_draft_version: int
    base_revision_id: uuid.UUID | None
    selection: Selection | None
    original: str
    replacement: str
    fragment: list[dict[str, Any]]
    """Document nodes to insert: block nodes, or inline nodes when ``inline``."""
    inline: bool
    fields: dict[str, Any] = Field(default_factory=dict)
    """``adapt``: the proposed ``title`` and ``tags``."""
    status: SuggestionStatus
    decided_at: datetime | None
    decided_by_name: str | None
    before_revision_id: uuid.UUID | None
    after_revision_id: uuid.UUID | None
    reverted_revision_id: uuid.UUID | None
    created_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: MessageRole
    task: Task
    content: str
    status: MessageStatus
    error_code: str | None
    error_message: str | None
    reply_to_id: uuid.UUID | None
    context: MessageContext
    provider_name: str | None
    model: str | None
    created_at: datetime
    finished_at: datetime | None
    suggestion: SuggestionOut | None


class ConversationSummary(BaseModel):
    id: uuid.UUID
    work_id: uuid.UUID | None
    title: str
    running: bool
    created_at: datetime
    updated_at: datetime


class ConversationOut(ConversationSummary):
    messages: list[MessageOut]


class ConversationCreate(BaseModel):
    work_id: uuid.UUID | None = None
    title: str = Field(default="", max_length=200)


class ConversationUpdate(BaseModel):
    title: str = Field(max_length=200)


class MessageCreate(BaseModel):
    request_id: uuid.UUID
    """Chosen by the client. Sending the same request again returns the first result."""
    task: Task = Task.CHAT
    text: str = Field(default="", max_length=4000)
    """The question or instruction. Optional for polish, shorten and rewrite."""
    document_id: uuid.UUID | None = None
    draft_version: int | None = Field(default=None, ge=1)
    selection: Selection | None = None
    source_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    provider_id: uuid.UUID | None = None
    """The model to answer with; the workspace default when unset."""
    model: ModelName | None = None


class RetryIn(BaseModel):
    request_id: uuid.UUID
    provider_id: uuid.UUID | None = None
    """Answer again with another model; the workspace default when unset."""
    model: ModelName | None = None


class SendResult(BaseModel):
    message: MessageOut
    """The user's message."""
    reply: MessageOut
    """The assistant's reply, usually still ``running``. Poll ``getMessage`` until it is not."""


class AcceptIn(BaseModel):
    before_revision_id: uuid.UUID
    """The revision recorded just before applying the suggestion (reason ``ai_before``)."""
    after_revision_id: uuid.UUID
    """The revision recorded with the suggestion applied (reason ``ai_accept``)."""


class RevertIn(BaseModel):
    draft_version: int = Field(ge=1)


class RevertResult(BaseModel):
    suggestion: SuggestionOut
    result: RevisionResult


class AgentModel(BaseModel):
    """The model an agent task talks to, resolved like a conversation's."""

    provider_id: uuid.UUID
    provider_name: str
    model: str


class Proposal(BaseModel):
    """Text an agent wrote for a document, waiting in the editor as a suggestion."""

    conversation_id: uuid.UUID
    suggestion_id: uuid.UUID
    document_id: uuid.UUID
    work_id: uuid.UUID
    variant: bool
