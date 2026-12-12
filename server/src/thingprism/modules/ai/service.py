"""Model providers, conversations with the assistant, and suggestions.

Sending a message records it and a ``running`` reply, then returns at once; ``runner`` generates the
reply in the background. A suggestion changes nothing by itself: the editor applies it and saves
through the same draft and revision endpoints as a manual edit, recording a revision before and
after (``ai_before`` / ``ai_accept``), then reports both here (``accept_suggestion``).
"""

import uuid
from datetime import timedelta

import httpx2
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.integrations import llm
from thingprism.integrations.web import Outbound
from thingprism.modules.content import service as content
from thingprism.modules.content.schemas import DocumentKind, RestoreIn
from thingprism.modules.identity import service as identity
from thingprism.modules.platforms import service as platforms
from thingprism.modules.research import service as research
from thingprism.modules.workspace.service import WorkspaceContext

from . import markup, prompts
from .models import Conversation, Message, Provider, Suggestion
from .runner import STALE_SECONDS, Job
from .schemas import (
    DOCUMENT_TASKS,
    EDIT_TASKS,
    MAX_CATALOG,
    AcceptIn,
    AgentModel,
    AIStatus,
    CitedSource,
    ConversationCreate,
    ConversationOut,
    ConversationSummary,
    ConversationUpdate,
    KeyStatus,
    MessageContext,
    MessageCreate,
    MessageOut,
    MessageRole,
    MessageStatus,
    ModelCatalogOut,
    ModelChoice,
    ModelListIn,
    ModelListOut,
    Proposal,
    Protocol,
    ProviderCreate,
    ProviderOut,
    ProviderUpdate,
    RetryIn,
    RevertIn,
    RevertResult,
    SendResult,
    SuggestionKind,
    SuggestionOut,
    SuggestionStatus,
    Task,
)

HISTORY_MESSAGES = 8
HISTORY_CHARS = 2_000
TEST_TIMEOUT = httpx2.Timeout(connect=10.0, read=30.0, write=10.0, pool=5.0)
CATALOG_MAX_AGE = timedelta(days=1)


class InvalidRequest(AppError):
    status = 422
    code = "invalid_ai_request"


class ModelServiceError(AppError):
    """The model service answered with an error, or could not be reached."""

    status = 502
    code = "model_service_error"


def _key_context(provider_id: uuid.UUID) -> str:
    return f"ai_provider:{provider_id}"


# ---------------------------------------------------------------- providers


def _provider(session: Session, ctx: WorkspaceContext, provider_id: uuid.UUID) -> Provider:
    provider = session.get(Provider, provider_id)
    if provider is None or provider.workspace_id != ctx.workspace_id:
        raise NotFound("模型配置不存在", code="provider_not_found")
    return provider


def _key_status(provider: Provider, box: SecretBox) -> KeyStatus:
    if not provider.api_key_sealed:
        return KeyStatus.NONE
    try:
        box.open(provider.api_key_sealed, context=_key_context(provider.id))
    except SecretUnreadable:
        return KeyStatus.UNREADABLE
    return KeyStatus.OK


def _offered(provider: Provider) -> list[str]:
    """The default model first, then the chosen ones or every listed one, without repeats."""
    others = provider.catalog if provider.all_models else provider.models
    return list(dict.fromkeys([provider.model, *(others or [])]))


def _catalog_stale(provider: Provider) -> bool:
    return provider.catalog_at is None or utcnow() - provider.catalog_at > CATALOG_MAX_AGE


def _store_catalog(provider: Provider, models: list[str]) -> None:
    provider.catalog = list(dict.fromkeys(models))[:MAX_CATALOG]
    provider.catalog_at = utcnow()
    provider.catalog_error = None


def _forget_catalog(provider: Provider) -> None:
    provider.catalog = []
    provider.catalog_at = None
    provider.catalog_error = None


def _provider_out(provider: Provider, box: SecretBox) -> ProviderOut:
    return ProviderOut(
        id=provider.id,
        name=provider.name,
        protocol=Protocol(provider.protocol),
        base_url=provider.base_url,
        model=provider.model,
        models=_offered(provider),
        all_models=provider.all_models,
        selected_models=_others(provider.model, provider.models or []),
        catalog_count=len(provider.catalog or []),
        catalog_at=provider.catalog_at,
        catalog_error=provider.catalog_error,
        key_hint=provider.key_hint,
        key_status=_key_status(provider, box),
        is_default=provider.is_default,
        enabled=provider.enabled,
        checked_at=provider.checked_at,
        check_ok=provider.check_ok,
        check_message=provider.check_message,
        updated_at=provider.updated_at,
    )


def _base_url(value: str, protocol: Protocol) -> str:
    try:
        return llm.normalize_base_url(value, protocol.value)
    except llm.InvalidBaseURL as exc:
        raise InvalidRequest(str(exc), code="invalid_base_url") from None


def _make_default(session: Session, workspace_id: uuid.UUID, provider: Provider) -> None:
    session.execute(
        update(Provider)
        .where(Provider.workspace_id == workspace_id, Provider.id != provider.id)
        .values(is_default=False)
        .execution_options(synchronize_session=False)
    )
    provider.is_default = True


def _providers(session: Session, workspace_id: uuid.UUID) -> list[Provider]:
    return list(
        session.scalars(
            select(Provider).where(Provider.workspace_id == workspace_id).order_by(Provider.created_at)
        ).all()
    )


def list_providers(session: Session, ctx: WorkspaceContext, box: SecretBox) -> list[ProviderOut]:
    return [_provider_out(p, box) for p in _providers(session, ctx.workspace_id)]


def _unique_name(session: Session, ctx: WorkspaceContext, name: str, exclude: uuid.UUID | None = None) -> str:
    name = " ".join(name.split())
    clash = session.scalars(
        select(Provider.id).where(Provider.workspace_id == ctx.workspace_id, Provider.name == name)
    ).first()
    if clash is not None and clash != exclude:
        raise Conflict("已有同名的模型配置", code="provider_name_taken")
    return name


def create_provider(
    session: Session, ctx: WorkspaceContext, data: ProviderCreate, box: SecretBox
) -> ProviderOut:
    provider = Provider(
        workspace_id=ctx.workspace_id,
        name=_unique_name(session, ctx, data.name),
        protocol=data.protocol.value,
        base_url=_base_url(data.base_url, data.protocol),
        model=data.model,
        models=_others(data.model, data.models),
        all_models=data.all_models if data.all_models is not None else not _others(data.model, data.models),
        updated_by=ctx.user.id,
    )
    if data.catalog is not None:
        _store_catalog(provider, data.catalog)
    session.add(provider)
    session.flush()
    _set_key(provider, data.api_key, box)
    if data.is_default or len(_providers(session, ctx.workspace_id)) == 1:
        _make_default(session, ctx.workspace_id, provider)
    session.flush()
    return _provider_out(provider, box)


def _others(default: str, models: list[str]) -> list[str]:
    return [m for m in dict.fromkeys(models) if m != default]


def _set_key(provider: Provider, api_key: str | None, box: SecretBox) -> None:
    if api_key is None:
        return
    key = api_key.strip()
    provider.api_key_sealed = box.seal(key, context=_key_context(provider.id)) if key else None
    provider.key_hint = key_hint(key) if key else ""


def update_provider(
    session: Session, ctx: WorkspaceContext, provider_id: uuid.UUID, data: ProviderUpdate, box: SecretBox
) -> ProviderOut:
    provider = _provider(session, ctx, provider_id)
    previous = [provider.model, *(provider.models or [])]
    changed_endpoint = changed_service = False
    if data.name is not None:
        provider.name = _unique_name(session, ctx, data.name, exclude=provider.id)
    protocol = data.protocol or Protocol(provider.protocol)
    if data.base_url is not None or protocol.value != provider.protocol:
        url = _base_url(data.base_url if data.base_url is not None else provider.base_url, protocol)
        changed_service = url != provider.base_url or protocol.value != provider.protocol
        changed_endpoint |= changed_service
        provider.base_url = url
        provider.protocol = protocol.value
    if data.model is not None:
        changed_endpoint |= data.model != provider.model
        provider.model = data.model
    if data.models is not None or data.model is not None:
        # A new default alone keeps the previous one among the chosen models.
        provider.models = _others(provider.model, data.models if data.models is not None else previous)
    if data.all_models is not None:
        provider.all_models = data.all_models
    if data.api_key is not None:
        changed_endpoint = changed_service = True
        _set_key(provider, data.api_key, box)
    if data.catalog is not None:
        _store_catalog(provider, data.catalog)
    elif changed_service:
        # Another service, or another key that may see other models: the old list no longer applies.
        _forget_catalog(provider)
    if data.enabled is not None:
        provider.enabled = data.enabled
    if data.is_default:
        _make_default(session, ctx.workspace_id, provider)
    if changed_endpoint:
        provider.checked_at = None
        provider.check_ok = None
        provider.check_message = None
    provider.updated_at = utcnow()
    provider.updated_by = ctx.user.id
    session.flush()
    return _provider_out(provider, box)


def delete_provider(session: Session, ctx: WorkspaceContext, provider_id: uuid.UUID) -> None:
    provider = _provider(session, ctx, provider_id)
    was_default = provider.is_default
    session.delete(provider)
    session.flush()
    if was_default:
        remaining = _providers(session, ctx.workspace_id)
        if remaining:
            _make_default(session, ctx.workspace_id, remaining[0])
            session.flush()


def _api_key(provider: Provider, box: SecretBox) -> str | None:
    if provider.api_key_sealed:
        try:
            return box.open(provider.api_key_sealed, context=_key_context(provider.id))
        except SecretUnreadable:
            raise Conflict(
                "模型密钥无法解密（服务密钥可能已更换），请让管理员在「设置 → AI 模型」中重新填写",
                code="ai_key_unreadable",
            ) from None
    return None


def _endpoint(provider: Provider, box: SecretBox, model: str | None = None) -> llm.Endpoint:
    return llm.Endpoint(
        base_url=provider.base_url,
        model=model or provider.model,
        api_key=_api_key(provider, box),
        protocol="anthropic" if provider.protocol == Protocol.ANTHROPIC else "openai",
    )


def _read_models(protocol: Protocol, base_url: str, api_key: str | None, outbound: Outbound) -> list[str]:
    try:
        return llm.list_models(
            "anthropic" if protocol == Protocol.ANTHROPIC else "openai",
            base_url,
            api_key,
            transport=outbound.transport,
            timeout=TEST_TIMEOUT,
        )
    except llm.LLMError as exc:
        text = exc.message
        if exc.kind == "auth":
            missing = "这个服务需要 API Key，请先填写"
            text = missing if api_key is None else "API Key 不正确或已失效，请检查后重试"
        raise ModelServiceError(
            text, code=f"model_{exc.kind}", details={"detail": exc.detail} if exc.detail else None
        ) from None


def list_models(
    session: Session, ctx: WorkspaceContext, data: ModelListIn, box: SecretBox, outbound: Outbound
) -> ModelListOut:
    """Ask the service which models it offers, with the key typed in the form or the saved one."""
    base_url = _base_url(data.base_url, data.protocol)
    api_key = (data.api_key or "").strip() or None
    if api_key is None and data.provider_id is not None:
        api_key = _api_key(_provider(session, ctx, data.provider_id), box)
    return ModelListOut(models=_read_models(data.protocol, base_url, api_key, outbound))


def _catalog_out(provider: Provider) -> ModelCatalogOut:
    return ModelCatalogOut(
        models=list(provider.catalog or []),
        fetched_at=provider.catalog_at,
        error=provider.catalog_error,
        stale=_catalog_stale(provider),
    )


def get_catalog(session: Session, ctx: WorkspaceContext, provider_id: uuid.UUID) -> ModelCatalogOut:
    """The models the saved service listed when last asked, without asking it again."""
    return _catalog_out(_provider(session, ctx, provider_id))


def _refresh_catalog(provider: Provider, box: SecretBox, outbound: Outbound) -> None:
    """Read the service's list with the saved key. A failure is recorded and the previous list kept."""
    try:
        models = _read_models(
            Protocol(provider.protocol), provider.base_url, _api_key(provider, box), outbound
        )
    except AppError as exc:
        provider.catalog_error = exc.message[:500]
        return
    _store_catalog(provider, models)


def refresh_catalog(
    session: Session, ctx: WorkspaceContext, provider_id: uuid.UUID, box: SecretBox, outbound: Outbound
) -> ModelCatalogOut:
    """Ask the saved service again which models it offers, with its saved key."""
    provider = _provider(session, ctx, provider_id)
    _refresh_catalog(provider, box, outbound)
    session.flush()
    return _catalog_out(provider)


def check_provider(
    session: Session, ctx: WorkspaceContext, provider_id: uuid.UUID, box: SecretBox, outbound: Outbound
) -> ProviderOut:
    """Send a tiny request and record whether the model answered."""
    provider = _provider(session, ctx, provider_id)
    endpoint = _endpoint(provider, box)
    ok, message = True, "连接正常"
    try:
        stream = llm.stream_chat(
            endpoint,
            [{"role": "user", "content": "请回复：好"}],
            max_tokens=8,
            transport=outbound.transport,
            timeout=TEST_TIMEOUT,
        )
        next(iter(stream))
        stream.close()
    except llm.LLMError as exc:
        ok, message = False, exc.message + (f"（{exc.detail}）" if exc.detail else "")
    provider.checked_at = utcnow()
    provider.check_ok = ok
    provider.check_message = message[:500]
    if ok and provider.all_models and _catalog_stale(provider):
        # Members choose among the listed models, so a service that answers gets its list too.
        _refresh_catalog(provider, box, outbound)
    session.flush()
    return _provider_out(provider, box)


def _enabled(session: Session, workspace_id: uuid.UUID) -> list[Provider]:
    return [p for p in _providers(session, workspace_id) if p.enabled]


def _active_provider(session: Session, workspace_id: uuid.UUID) -> Provider | None:
    enabled = _enabled(session, workspace_id)
    return next((p for p in enabled if p.is_default), enabled[0] if enabled else None)


def get_status(session: Session, ctx: WorkspaceContext, box: SecretBox) -> AIStatus:
    provider = _active_provider(session, ctx.workspace_id)
    if provider is None:
        return AIStatus(
            available=False,
            reason="not_configured",
            message="还没有配置 AI 模型。管理员可以在「设置 → AI 模型」中添加；手动编辑不受影响。",
            provider_name=None,
            model=None,
        )
    if _key_status(provider, box) == KeyStatus.UNREADABLE:
        return AIStatus(
            available=False,
            reason="key_unreadable",
            message="模型密钥无法解密（服务密钥可能已更换），请让管理员重新填写。",
            provider_name=provider.name,
            model=provider.model,
        )
    choices: list[ModelChoice] = []
    for candidate in sorted(_enabled(session, ctx.workspace_id), key=lambda p: not p.is_default):
        if candidate.id != provider.id and _key_status(candidate, box) == KeyStatus.UNREADABLE:
            continue
        choices += [
            ModelChoice(
                provider_id=candidate.id,
                provider_name=candidate.name,
                model=model,
                is_default=candidate.id == provider.id and model == provider.model,
            )
            for model in _offered(candidate)
        ]
    return AIStatus(
        available=True,
        reason=None,
        message=None,
        provider_name=provider.name,
        model=provider.model,
        choices=choices,
    )


# ---------------------------------------------------------------- conversations


def _conversation(session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID) -> Conversation:
    conversation = session.get(Conversation, conversation_id)
    if (
        conversation is None
        or conversation.workspace_id != ctx.workspace_id
        or conversation.created_by != ctx.user.id
    ):
        raise NotFound("对话不存在", code="conversation_not_found")
    return conversation


def _expire_stale(session: Session, conversation_ids: list[uuid.UUID]) -> None:
    """Replies whose worker stopped reporting are ended, so the conversation can continue."""
    if not conversation_ids:
        return
    cutoff = utcnow() - timedelta(seconds=STALE_SECONDS)
    session.execute(
        update(Message)
        .where(
            Message.conversation_id.in_(conversation_ids),
            Message.status == MessageStatus.RUNNING.value,
            Message.heartbeat_at < cutoff,
        )
        .values(
            status=MessageStatus.FAILED.value,
            error_code="interrupted",
            error_message="生成中断了（服务可能重启过），请重试",
            finished_at=utcnow(),
        )
        .execution_options(synchronize_session=False)
    )


def _running(session: Session, conversation_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not conversation_ids:
        return set()
    return set(
        session.scalars(
            select(Message.conversation_id).where(
                Message.conversation_id.in_(conversation_ids), Message.status == MessageStatus.RUNNING.value
            )
        ).all()
    )


def _summary(conversation: Conversation, running: bool) -> ConversationSummary:
    return ConversationSummary(
        id=conversation.id,
        work_id=conversation.work_id,
        title=conversation.title,
        running=running,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def list_conversations(
    session: Session, ctx: WorkspaceContext, work_id: uuid.UUID | None, limit: int = 50
) -> list[ConversationSummary]:
    query = select(Conversation).where(
        Conversation.workspace_id == ctx.workspace_id, Conversation.created_by == ctx.user.id
    )
    if work_id is not None:
        query = query.where(Conversation.work_id == work_id)
    rows = session.scalars(query.order_by(Conversation.updated_at.desc()).limit(limit)).all()
    ids = [c.id for c in rows]
    _expire_stale(session, ids)
    running = _running(session, ids)
    return [_summary(c, c.id in running) for c in rows]


def create_conversation(session: Session, ctx: WorkspaceContext, data: ConversationCreate) -> ConversationOut:
    if data.work_id is not None:
        content.get_work(session, ctx, data.work_id)
    conversation = Conversation(
        workspace_id=ctx.workspace_id,
        work_id=data.work_id,
        title=" ".join(data.title.split())[:200],
        created_by=ctx.user.id,
    )
    session.add(conversation)
    session.flush()
    return get_conversation(session, ctx, conversation.id)


def get_conversation(session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID) -> ConversationOut:
    conversation = _conversation(session, ctx, conversation_id)
    _expire_stale(session, [conversation.id])
    messages = list(
        session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at, Message.id)
        ).all()
    )
    outs = _message_outs(session, messages)
    running = any(m.status == MessageStatus.RUNNING.value for m in messages)
    return ConversationOut(**_summary(conversation, running).model_dump(), messages=outs)


def update_conversation(
    session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID, data: ConversationUpdate
) -> ConversationOut:
    conversation = _conversation(session, ctx, conversation_id)
    conversation.title = " ".join(data.title.split())[:200]
    session.flush()
    return get_conversation(session, ctx, conversation.id)


def delete_conversation(session: Session, ctx: WorkspaceContext, conversation_id: uuid.UUID) -> None:
    session.delete(_conversation(session, ctx, conversation_id))
    session.flush()


# ---------------------------------------------------------------- messages


def _suggestion_out(suggestion: Suggestion, names: dict[uuid.UUID, str]) -> SuggestionOut:
    return SuggestionOut.model_validate(
        {
            "id": suggestion.id,
            "message_id": suggestion.message_id,
            "document_id": suggestion.document_id,
            "kind": suggestion.kind,
            "base_draft_version": suggestion.base_draft_version,
            "base_revision_id": suggestion.base_revision_id,
            "selection": suggestion.selection,
            "original": suggestion.original,
            "replacement": suggestion.replacement,
            "fragment": suggestion.fragment,
            "inline": suggestion.inline,
            "fields": suggestion.fields or {},
            "status": suggestion.status,
            "decided_at": suggestion.decided_at,
            "decided_by_name": names.get(suggestion.decided_by) if suggestion.decided_by else None,
            "before_revision_id": suggestion.before_revision_id,
            "after_revision_id": suggestion.after_revision_id,
            "reverted_revision_id": suggestion.reverted_revision_id,
            "created_at": suggestion.created_at,
        }
    )


def _message_outs(session: Session, messages: list[Message]) -> list[MessageOut]:
    suggestions = {
        s.message_id: s
        for s in session.scalars(
            select(Suggestion).where(Suggestion.message_id.in_([m.id for m in messages]))
        ).all()
    }
    names = identity.display_names(session, [s.decided_by for s in suggestions.values()])
    out = []
    for message in messages:
        suggestion = suggestions.get(message.id)
        out.append(
            MessageOut(
                id=message.id,
                conversation_id=message.conversation_id,
                role=MessageRole(message.role),
                task=Task(message.kind),
                content=message.content,
                status=MessageStatus(message.status),
                error_code=message.error_code,
                error_message=message.error_message,
                reply_to_id=message.reply_to_id,
                context=MessageContext.model_validate(message.context or {}),
                provider_name=message.provider_name,
                model=message.model,
                created_at=message.created_at,
                finished_at=message.finished_at,
                suggestion=_suggestion_out(suggestion, names) if suggestion else None,
            )
        )
    return out


def _message(session: Session, ctx: WorkspaceContext, message_id: uuid.UUID) -> Message:
    message = session.get(Message, message_id)
    if message is None or message.workspace_id != ctx.workspace_id:
        raise NotFound("消息不存在", code="message_not_found")
    _conversation(session, ctx, message.conversation_id)
    return message


def get_message(session: Session, ctx: WorkspaceContext, message_id: uuid.UUID) -> MessageOut:
    message = _message(session, ctx, message_id)
    if message.status == MessageStatus.RUNNING.value:
        _expire_stale(session, [message.conversation_id])
        session.refresh(message)
    return _message_outs(session, [message])[0]


def _lock(session: Session, conversation: Conversation) -> None:
    """Take the conversation's row lock (a write) before checking for a running reply."""
    session.execute(
        update(Conversation)
        .where(Conversation.id == conversation.id)
        .values(updated_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    session.refresh(conversation)


def _ensure_idle(session: Session, conversation: Conversation) -> None:
    _expire_stale(session, [conversation.id])
    if _running(session, [conversation.id]):
        raise Conflict("这个对话正在生成回复，请等它完成或先停止", code="generation_running")


def _by_request(session: Session, ctx: WorkspaceContext, request_id: uuid.UUID) -> Message | None:
    return session.scalars(
        select(Message).where(Message.workspace_id == ctx.workspace_id, Message.request_id == request_id)
    ).first()


def _replay(
    session: Session, ctx: WorkspaceContext, conversation: Conversation, existing: Message
) -> SendResult:
    if existing.conversation_id != conversation.id or existing.created_by != ctx.user.id:
        raise Conflict("这个请求编号已被使用", code="request_id_reused")
    if existing.role == MessageRole.USER.value:
        user = existing
        reply = session.scalars(
            select(Message).where(Message.reply_to_id == user.id).order_by(Message.created_at.desc())
        ).first()
    else:
        reply = existing
        user = session.get(Message, existing.reply_to_id) if existing.reply_to_id else None
    if user is None or reply is None:  # pragma: no cover - both are written together
        raise NotFound("消息不存在", code="message_not_found")
    outs = _message_outs(session, [user, reply])
    return SendResult(message=outs[0], reply=outs[1])


def _prepare(
    session: Session,
    ctx: WorkspaceContext,
    conversation: Conversation,
    task: Task,
    data: MessageContext,
    text: str,
    question: Message | None = None,
) -> tuple[MessageContext, list[dict[str, str]], MessageContext]:
    """Check the request and build the model input. Returns (user context, prompt, reply context)."""
    if task in EDIT_TASKS and data.selection is None:
        raise InvalidRequest("请先在正文中选中要处理的文字", code="selection_required")
    if task in DOCUMENT_TASKS and data.document_id is None:
        raise InvalidRequest("这个操作需要在作品中使用", code="document_required")
    if task == Task.CHAT and not text.strip():
        raise InvalidRequest("请输入问题", code="text_required")
    if data.selection is not None and data.selection.end <= data.selection.start:
        raise InvalidRequest("选区不正确，请重新选择", code="invalid_selection")

    title = document_text = platform_rules = None
    tags: list[str] = []
    user_context = data.model_copy()
    if data.document_id is not None:
        draft = content.get_draft(session, ctx, data.document_id)
        if conversation.work_id is not None and draft.work_id != conversation.work_id:
            raise InvalidRequest("这个对话属于另一篇作品", code="wrong_work")
        title = draft.title
        variant = draft.kind == DocumentKind.VARIANT and draft.platform
        document_text = content.post_text(draft.body) if variant else content.plain_text(draft.body)
        if task == Task.ADAPT:
            if not variant or draft.platform is None:
                raise InvalidRequest("按平台改写只能在平台稿里使用", code="variant_required")
            platform_rules = platforms.writing_rules(draft.platform, draft.fields)
            tags = list(draft.fields.get("tags") or [])
        user_context.draft_version = data.draft_version or draft.version
        user_context.base_revision_id = draft.head_revision_id

    sources = research.context_for(session, ctx, data.source_ids)
    cited = [
        CitedSource(n=n, id=s.id, title=s.title, url=s.url, kind=s.kind.value)
        for n, s in enumerate(sources, 1)
    ]
    prompt = prompts.user_prompt(
        task,
        instruction=text.strip(),
        title=title,
        document_text=document_text,
        selection=data.selection.text if data.selection else None,
        sources=[(n, s.title, s.url, s.text) for n, s in enumerate(sources, 1)],
        platform_rules=platform_rules,
        tags=tags,
    )
    messages = [
        {
            "role": "system",
            "content": prompts.system_prompt(task, inline=bool(data.selection and data.selection.inline)),
        }
    ]
    if task == Task.CHAT:
        messages.extend(_history(session, conversation, question))
    messages.append({"role": "user", "content": prompt})
    return user_context, messages, MessageContext(sources=cited)


def _history(session: Session, conversation: Conversation, question: Message | None) -> list[dict[str, str]]:
    """Earlier chat turns (before ``question`` when retrying it), oldest first."""
    query = select(Message).where(
        Message.conversation_id == conversation.id,
        Message.status == MessageStatus.DONE.value,
        Message.kind == Task.CHAT.value,
    )
    if question is not None:
        query = query.where(Message.created_at < question.created_at)
    rows = session.scalars(
        query.order_by(Message.created_at.desc(), Message.id.desc()).limit(HISTORY_MESSAGES)
    ).all()
    return [
        {"role": m.role, "content": m.content[:HISTORY_CHARS]} for m in reversed(rows) if m.content.strip()
    ]


def _job(
    reply: Message,
    conversation: Conversation,
    task: Task,
    provider: Provider,
    model: str,
    box: SecretBox,
    outbound: Outbound,
    prompt: list[dict[str, str]],
    user_context: MessageContext,
) -> Job:
    return Job(
        reply_id=reply.id,
        conversation_id=conversation.id,
        workspace_id=conversation.workspace_id,
        task=task,
        endpoint=_endpoint(provider, box, model),
        messages=prompt,
        temperature=prompts.TEMPERATURE[task],
        outbound=outbound,
        document_id=user_context.document_id,
        draft_version=user_context.draft_version,
        base_revision_id=user_context.base_revision_id,
        selection=user_context.selection.model_dump() if user_context.selection else None,
    )


def _available_provider(
    session: Session,
    ctx: WorkspaceContext,
    box: SecretBox,
    provider_id: uuid.UUID | None = None,
    model: str | None = None,
) -> tuple[Provider, str]:
    """The provider and model to answer with: the chosen one, or the workspace default."""
    if provider_id is None:
        status = get_status(session, ctx, box)
        provider = _active_provider(session, ctx.workspace_id)
        if not status.available or provider is None:
            raise Conflict(status.message or "AI 暂不可用", code=f"ai_{status.reason}")
        provider_id = provider.id
    provider = _provider(session, ctx, provider_id)
    if not provider.enabled:
        raise Conflict("所选模型已停用，请换一个模型", code="ai_provider_disabled")
    if _key_status(provider, box) == KeyStatus.UNREADABLE:
        raise Conflict("所选模型的密钥无法解密，请让管理员重新填写", code="ai_key_unreadable")
    chosen = model or provider.model
    if chosen not in _offered(provider):
        raise InvalidRequest("所选模型不在可用列表中，请刷新后重新选择", code="ai_model_not_offered")
    return provider, chosen


def send_message(
    session: Session,
    ctx: WorkspaceContext,
    conversation_id: uuid.UUID,
    data: MessageCreate,
    box: SecretBox,
    outbound: Outbound,
) -> tuple[SendResult, Job | None]:
    """Record the message and a running reply. The caller commits, then starts the returned job.

    The same ``request_id`` returns the first result and no new job.
    """
    conversation = _conversation(session, ctx, conversation_id)
    _lock(session, conversation)
    existing = _by_request(session, ctx, data.request_id)
    if existing is not None:
        return _replay(session, ctx, conversation, existing), None
    _ensure_idle(session, conversation)
    provider, model = _available_provider(session, ctx, box, data.provider_id, data.model)
    request = MessageContext(
        document_id=data.document_id,
        draft_version=data.draft_version,
        selection=data.selection,
        source_ids=data.source_ids,
    )
    user_context, prompt, reply_context = _prepare(session, ctx, conversation, data.task, request, data.text)
    label = data.text.strip() or prompts.LABELS[data.task]
    user = Message(
        workspace_id=ctx.workspace_id,
        conversation_id=conversation.id,
        role=MessageRole.USER.value,
        kind=data.task.value,
        content=label,
        status=MessageStatus.DONE.value,
        request_id=data.request_id,
        context=user_context.model_dump(mode="json"),
        created_by=ctx.user.id,
    )
    try:
        with session.begin_nested():
            session.add(user)
    except IntegrityError:
        # The same request arrived twice at once; the other one won.
        existing = _by_request(session, ctx, data.request_id)
        if existing is None:  # pragma: no cover
            raise
        return _replay(session, ctx, conversation, existing), None
    reply = _new_reply(session, ctx, conversation, user, provider, model, reply_context, None)
    if not conversation.title:
        conversation.title = label[:40]
    session.flush()
    job = _job(reply, conversation, data.task, provider, model, box, outbound, prompt, user_context)
    outs = _message_outs(session, [user, reply])
    return SendResult(message=outs[0], reply=outs[1]), job


def _new_reply(
    session: Session,
    ctx: WorkspaceContext,
    conversation: Conversation,
    user: Message,
    provider: Provider,
    model: str,
    context: MessageContext,
    request_id: uuid.UUID | None,
) -> Message:
    now = utcnow()
    reply = Message(
        workspace_id=ctx.workspace_id,
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT.value,
        kind=user.kind,
        content="",
        status=MessageStatus.RUNNING.value,
        request_id=request_id,
        reply_to_id=user.id,
        context=context.model_dump(mode="json"),
        provider_id=provider.id,
        provider_name=provider.name,
        model=model,
        heartbeat_at=now,
        created_by=ctx.user.id,
    )
    session.add(reply)
    session.flush()
    return reply


def retry_message(
    session: Session,
    ctx: WorkspaceContext,
    message_id: uuid.UUID,
    data: RetryIn,
    box: SecretBox,
    outbound: Outbound,
) -> tuple[SendResult, Job | None]:
    """Generate a new reply to the same question, with the chosen model or the current default."""
    request_id = data.request_id
    target = _message(session, ctx, message_id)
    conversation = _conversation(session, ctx, target.conversation_id)
    _lock(session, conversation)
    existing = _by_request(session, ctx, request_id)
    if existing is not None:
        return _replay(session, ctx, conversation, existing), None
    user = target if target.role == MessageRole.USER.value else session.get(Message, target.reply_to_id)
    if user is None:  # pragma: no cover
        raise NotFound("消息不存在", code="message_not_found")
    _ensure_idle(session, conversation)
    provider, model = _available_provider(session, ctx, box, data.provider_id, data.model)
    stored = MessageContext.model_validate(user.context or {})
    request = stored.model_copy(update={"base_revision_id": None})
    task = Task(user.kind)
    text = "" if user.content == prompts.LABELS[task] and task != Task.CHAT else user.content
    user_context, prompt, reply_context = _prepare(session, ctx, conversation, task, request, text, user)
    # Keep the question's original base: the suggestion still refers to the selection it was made for.
    user_context = user_context.model_copy(
        update={"draft_version": stored.draft_version, "base_revision_id": stored.base_revision_id}
    )
    reply = _new_reply(session, ctx, conversation, user, provider, model, reply_context, request_id)
    job = _job(reply, conversation, task, provider, model, box, outbound, prompt, user_context)
    outs = _message_outs(session, [user, reply])
    return SendResult(message=outs[0], reply=outs[1]), job


def cancel_message(session: Session, ctx: WorkspaceContext, message_id: uuid.UUID) -> MessageOut:
    """Stop a running reply. What was generated so far is kept; no suggestion is made from it."""
    message = _message(session, ctx, message_id)
    if message.status == MessageStatus.RUNNING.value:
        message.status = MessageStatus.CANCELLED.value
        message.finished_at = utcnow()
        message.error_code = "cancelled"
        message.error_message = "已停止生成"
        session.flush()
    return _message_outs(session, [message])[0]


# ---------------------------------------------------------------- suggestions


def _suggestion(session: Session, ctx: WorkspaceContext, suggestion_id: uuid.UUID) -> Suggestion:
    suggestion = session.get(Suggestion, suggestion_id)
    if suggestion is None or suggestion.workspace_id != ctx.workspace_id:
        raise NotFound("建议不存在", code="suggestion_not_found")
    _message(session, ctx, suggestion.message_id)  # only the conversation's owner decides
    return suggestion


def _suggestion_result(session: Session, suggestion: Suggestion) -> SuggestionOut:
    names = identity.display_names(session, [suggestion.decided_by])
    return _suggestion_out(suggestion, names)


def _require(suggestion: Suggestion, status: SuggestionStatus) -> None:
    if suggestion.status != status.value:
        labels = {"pending": "待处理", "accepted": "已采纳", "discarded": "已放弃", "reverted": "已撤销"}
        raise Conflict(f"这条建议{labels[suggestion.status]}，不能再执行这个操作", code="suggestion_decided")


def accept_suggestion(
    session: Session, ctx: WorkspaceContext, suggestion_id: uuid.UUID, data: AcceptIn
) -> SuggestionOut:
    suggestion = _suggestion(session, ctx, suggestion_id)
    _require(suggestion, SuggestionStatus.PENDING)
    for revision_id in (data.before_revision_id, data.after_revision_id):
        revision = content.get_revision(session, ctx, revision_id)
        if revision.document_id != suggestion.document_id:
            raise InvalidRequest("修订不属于这篇文稿", code="wrong_document")
    suggestion.status = SuggestionStatus.ACCEPTED.value
    suggestion.before_revision_id = data.before_revision_id
    suggestion.after_revision_id = data.after_revision_id
    suggestion.decided_by = ctx.user.id
    suggestion.decided_at = utcnow()
    session.flush()
    return _suggestion_result(session, suggestion)


def discard_suggestion(session: Session, ctx: WorkspaceContext, suggestion_id: uuid.UUID) -> SuggestionOut:
    suggestion = _suggestion(session, ctx, suggestion_id)
    _require(suggestion, SuggestionStatus.PENDING)
    suggestion.status = SuggestionStatus.DISCARDED.value
    suggestion.decided_by = ctx.user.id
    suggestion.decided_at = utcnow()
    session.flush()
    return _suggestion_result(session, suggestion)


def revert_suggestion(
    session: Session, ctx: WorkspaceContext, suggestion_id: uuid.UUID, data: RevertIn
) -> RevertResult:
    """Undo an accepted suggestion by restoring the revision from just before it (a new revision)."""
    suggestion = _suggestion(session, ctx, suggestion_id)
    _require(suggestion, SuggestionStatus.ACCEPTED)
    if suggestion.before_revision_id is None:
        raise Conflict("采纳前的修订已不存在，无法撤销", code="revision_missing")
    result = content.restore_revision(
        session, ctx, suggestion.before_revision_id, RestoreIn(draft_version=data.draft_version)
    )
    suggestion.status = SuggestionStatus.REVERTED.value
    suggestion.reverted_revision_id = result.revision.id
    session.flush()
    return RevertResult(suggestion=_suggestion_result(session, suggestion), result=result)


# ---------------------------------------------------------------- agents


def agent_model(
    session: Session,
    ctx: WorkspaceContext,
    box: SecretBox,
    provider_id: uuid.UUID | None = None,
    model: str | None = None,
) -> AgentModel:
    """The model an agent task will use: the chosen one, or the workspace default. Raises like sending
    a message would (no model, disabled, unreadable key, model not offered)."""
    provider, chosen = _available_provider(session, ctx, box, provider_id, model)
    return AgentModel(provider_id=provider.id, provider_name=provider.name, model=chosen)


def agent_endpoint(
    session: Session, ctx: WorkspaceContext, box: SecretBox, provider_id: uuid.UUID, model: str
) -> llm.Endpoint:
    provider, chosen = _available_provider(session, ctx, box, provider_id, model)
    return _endpoint(provider, box, chosen)


def propose(
    session: Session,
    ctx: WorkspaceContext,
    document_id: uuid.UUID,
    *,
    instruction: str,
    text: str,
    title: str | None = None,
    tags: list[str] | None = None,
    author: str = "AI 任务",
) -> Proposal:
    """Offer text written by an agent like any assistant reply: a pending suggestion on the document,
    in a conversation of its own. Nothing changes until the member accepts it in the editor — the
    master gets the text added (``insert``), a platform version gets its title, text and topics
    replaced (``adapt``)."""
    draft = content.get_draft(session, ctx, document_id)
    variant = draft.kind == DocumentKind.VARIANT
    task = Task.ADAPT if variant else Task.DRAFT
    body = markup.clean_reply(text)
    if not body:
        raise InvalidRequest("没有可用的文字", code="proposal_empty")
    if variant:
        lines = body.split("\n")
        fragment = content.normalize_fragment(
            [
                {"type": "paragraph", "content": [{"type": "text", "text": ln}]}
                if ln
                else {"type": "paragraph"}
                for ln in lines
            ]
        )
        clean_tags = [t.strip().lstrip("#") for t in tags or [] if t.strip().lstrip("#")][:30]
        fields: dict[str, object] = {"tags": clean_tags}
        if title and title.strip():
            fields["title"] = title.strip()[:200]
        shown = "\n".join(
            [
                f"标题：{fields['title']}" if "title" in fields else "",
                "正文：",
                body,
                "话题：" + " ".join(f"#{t}" for t in clean_tags),
            ]
        ).strip()
        kind = SuggestionKind.ADAPT
    else:
        fragment = content.normalize_fragment(markup.block_nodes(body))
        fields, shown, kind = {}, body, SuggestionKind.INSERT
    if not fragment:
        raise InvalidRequest("没有可用的文字", code="proposal_empty")
    now = utcnow()
    context = MessageContext(
        document_id=draft.document_id, draft_version=draft.version, base_revision_id=draft.base_revision_id
    ).model_dump(mode="json")
    conversation = Conversation(
        workspace_id=ctx.workspace_id,
        work_id=draft.work_id,
        title=f"{author}：{instruction}"[:40],
        created_by=ctx.user.id,
    )
    session.add(conversation)
    session.flush()
    question = Message(
        workspace_id=ctx.workspace_id,
        conversation_id=conversation.id,
        role=MessageRole.USER.value,
        kind=task.value,
        content=instruction[:2000] or prompts.LABELS[task],
        status=MessageStatus.DONE.value,
        context=context,
        created_by=ctx.user.id,
    )
    session.add(question)
    session.flush()
    reply = Message(
        workspace_id=ctx.workspace_id,
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT.value,
        kind=task.value,
        content=shown,
        status=MessageStatus.DONE.value,
        reply_to_id=question.id,
        context=context,
        provider_name=author,
        heartbeat_at=now,
        finished_at=now,
        created_by=ctx.user.id,
    )
    session.add(reply)
    session.flush()
    suggestion = Suggestion(
        workspace_id=ctx.workspace_id,
        message_id=reply.id,
        document_id=draft.document_id,
        kind=kind.value,
        base_draft_version=draft.version,
        base_revision_id=draft.base_revision_id,
        selection=None,
        original="",
        replacement=body,
        fragment=fragment,
        inline=False,
        fields=fields,
        status=SuggestionStatus.PENDING.value,
    )
    session.add(suggestion)
    session.flush()
    return Proposal(
        conversation_id=conversation.id,
        suggestion_id=suggestion.id,
        document_id=draft.document_id,
        work_id=draft.work_id,
        variant=variant,
    )
