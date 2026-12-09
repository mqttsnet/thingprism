"""Background generation. Each reply runs on a worker thread; requests never wait for a model.

A conversation has at most one running reply (``service.send_message`` checks under a row lock);
different conversations and every other request proceed in parallel. The worker streams the reply
into the database every few hundred milliseconds, so any API process can serve progress. Updates
are conditional on the reply still running: a reply the user stopped, or one marked interrupted
after its worker vanished, is never overwritten.
"""

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import CursorResult, update
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations import llm
from thingprism.integrations.web import Outbound
from thingprism.modules.content import service as content

from . import markup
from .models import Conversation, Message, Suggestion
from .schemas import DOCUMENT_TASKS, EDIT_TASKS, MessageStatus, SuggestionKind, SuggestionStatus, Task

log = logging.getLogger("thingprism.ai")
FLUSH_SECONDS = 0.3
STALE_SECONDS = 150
"""A running reply without progress for this long lost its worker (process restart, crash)."""


@dataclass(frozen=True, slots=True)
class Job:
    reply_id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    task: Task
    endpoint: llm.Endpoint
    messages: list[dict[str, str]]
    temperature: float
    outbound: Outbound
    document_id: uuid.UUID | None = None
    draft_version: int | None = None
    base_revision_id: uuid.UUID | None = None
    selection: dict[str, Any] | None = None


class Runner:
    def __init__(self, session_factory: sessionmaker[Session], workers: int = 4) -> None:
        self._factory = session_factory
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="ai")
        self._stopping = threading.Event()

    def start(self, job: Job) -> None:
        self._executor.submit(self._run, job)

    def shutdown(self) -> None:
        """Stop taking work. Replies still streaming end as interrupted at their next piece."""
        self._stopping.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _run(self, job: Job) -> None:
        text = ""
        last = time.monotonic()
        try:
            for piece in llm.stream_chat(
                job.endpoint, job.messages, temperature=job.temperature, transport=job.outbound.transport
            ):
                text += piece
                if self._stopping.is_set():
                    self._finish(
                        job, MessageStatus.FAILED, text, "interrupted", "服务正在重启，生成已中断，请重试"
                    )
                    return
                if time.monotonic() - last >= FLUSH_SECONDS:
                    last = time.monotonic()
                    if not self._progress(job, text):
                        return  # stopped by the user or marked interrupted
        except llm.LLMError as exc:
            if exc.detail:
                log.info("model request failed (%s, %s): %s", exc.kind, exc.status, exc.detail)
            self._finish(job, MessageStatus.FAILED, text, f"model_{exc.kind}", exc.message)
            return
        except Exception:
            log.exception("generation failed")
            self._finish(job, MessageStatus.FAILED, text, "internal", "生成时出现意外错误，请重试")
            return
        self._finish(job, MessageStatus.DONE, text)

    def _progress(self, job: Job, text: str) -> bool:
        with self._factory.begin() as session:
            result = cast(
                CursorResult[Any],
                session.execute(
                    update(Message)
                    .where(Message.id == job.reply_id, Message.status == MessageStatus.RUNNING.value)
                    .values(content=text, heartbeat_at=utcnow())
                ),
            )
            return result.rowcount == 1

    def _finish(
        self, job: Job, status: MessageStatus, text: str, code: str | None = None, message: str | None = None
    ) -> None:
        now = utcnow()
        with self._factory.begin() as session:
            suggestion = None
            if status == MessageStatus.DONE:
                try:
                    suggestion = _suggestion(job, text)
                except AppError as exc:  # pragma: no cover - markup only builds valid nodes
                    status, code, message = (
                        MessageStatus.FAILED,
                        "invalid_reply",
                        f"回复无法转换为文稿内容：{exc.message}",
                    )
                except ValueError as exc:
                    status, code, message = MessageStatus.FAILED, "empty_reply", str(exc)
            result = cast(
                CursorResult[Any],
                session.execute(
                    update(Message)
                    .where(Message.id == job.reply_id, Message.status == MessageStatus.RUNNING.value)
                    .values(
                        content=text,
                        status=status.value,
                        error_code=code,
                        error_message=message,
                        heartbeat_at=now,
                        finished_at=now,
                    )
                ),
            )
            if result.rowcount != 1:
                return
            if suggestion is not None and status == MessageStatus.DONE:
                session.add(suggestion)
            session.execute(
                update(Conversation).where(Conversation.id == job.conversation_id).values(updated_at=now)
            )


def _suggestion(job: Job, text: str) -> Suggestion | None:
    if job.task not in DOCUMENT_TASKS:
        return None
    if job.document_id is None or job.draft_version is None:
        return None
    if job.task == Task.ADAPT:
        return _adapted(job, text)
    replacement = markup.clean_reply(text)
    if not replacement:
        raise ValueError("模型没有返回可用的文字，请重试")
    inline = bool(job.task in EDIT_TASKS and job.selection and job.selection.get("inline"))
    if inline:
        nodes = markup.inline_nodes(replacement)
        paragraph = content.normalize_fragment([{"type": "paragraph", "content": nodes}])[0]
        fragment = paragraph.get("content", [])
    else:
        fragment = content.normalize_fragment(markup.block_nodes(replacement))
    if not fragment:
        raise ValueError("模型没有返回可用的文字，请重试")
    edit = job.task in EDIT_TASKS
    return Suggestion(
        workspace_id=job.workspace_id,
        message_id=job.reply_id,
        document_id=job.document_id,
        kind=(SuggestionKind.REPLACE if edit else SuggestionKind.INSERT).value,
        base_draft_version=job.draft_version,
        base_revision_id=job.base_revision_id,
        selection=job.selection if edit else None,
        original=(job.selection or {}).get("text", "") if edit else "",
        replacement=replacement,
        fragment=fragment,
        inline=inline,
        status=SuggestionStatus.PENDING.value,
    )


def _adapted(job: Job, text: str) -> Suggestion:
    """A platform version rewritten by the model: new title, text and topics; pictures stay."""
    if job.document_id is None or job.draft_version is None:  # pragma: no cover - checked by the caller
        raise ValueError("缺少文稿")
    title, body, tags = markup.parse_adapted(text)
    if not body.strip():
        raise ValueError("模型没有返回可用的正文，请重试")
    lines = body.split("\n")
    fragment = content.normalize_fragment(
        [
            {"type": "paragraph", "content": [{"type": "text", "text": line}]}
            if line
            else {"type": "paragraph"}
            for line in lines
        ]
    )
    return Suggestion(
        workspace_id=job.workspace_id,
        message_id=job.reply_id,
        document_id=job.document_id,
        kind=SuggestionKind.ADAPT.value,
        base_draft_version=job.draft_version,
        base_revision_id=job.base_revision_id,
        selection=None,
        original="",
        replacement=body,
        fragment=fragment,
        inline=False,
        fields={"title": (title or "")[:200], "tags": tags} if title else {"tags": tags},
        status=SuggestionStatus.PENDING.value,
    )
