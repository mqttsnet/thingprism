"""How a runner reaches the server: ``ServerLink``. ``HttpLink`` is the remote runner's."""

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Protocol

import httpx2

from .protocol import (
    Ack,
    FrameAck,
    FrameMeta,
    Hello,
    NextIn,
    NextOut,
    Report,
    ReportState,
    SessionEnd,
    Welcome,
)

log = logging.getLogger("thingprism.runner")


class ServerLink(Protocol):
    def hello(self, data: Hello) -> Welcome: ...

    def next(self, data: NextIn) -> NextOut: ...

    def report(self, attempt_id: uuid.UUID, data: Report) -> Ack: ...

    def blob(self, sha256: str, cache_dir: Path) -> Path: ...

    def frame(self, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta) -> FrameAck: ...

    def end_session(self, session_id: uuid.UUID, data: SessionEnd) -> None: ...


class LinkError(Exception):
    """The server could not be reached or refused the request."""


class HttpLink:
    """The runner protocol over HTTP with a bearer token."""

    def __init__(self, server: str, token: str, *, transport: httpx2.BaseTransport | None = None) -> None:
        self._client = httpx2.Client(
            base_url=server.rstrip("/") + "/api/runner",
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx2.Timeout(10.0, read=45.0),
            transport=transport,
            follow_redirects=False,
        )

    def _post(self, path: str, body: str | bytes, headers: dict[str, str] | None = None) -> httpx2.Response:
        try:
            response = self._client.post(
                path, content=body, headers={"Content-Type": "application/json"} | (headers or {})
            )
        except httpx2.HTTPError as exc:
            raise LinkError(f"连接服务端失败：{exc}") from exc
        if response.status_code >= 400:
            try:
                message = response.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                message = response.text[:200]
            raise LinkError(f"服务端拒绝了请求（{response.status_code}）：{message}")
        return response

    def hello(self, data: Hello) -> Welcome:
        return Welcome.model_validate_json(self._post("/hello", data.model_dump_json()).content)

    def next(self, data: NextIn) -> NextOut:
        return NextOut.model_validate_json(self._post("/next", data.model_dump_json()).content)

    def report(self, attempt_id: uuid.UUID, data: Report) -> Ack:
        """Terminal reports are retried for a while; ``submitting`` is tried once (no answer: no click)."""
        tries = 1 if data.state in (ReportState.SUBMITTING, ReportState.CHECKING, ReportState.RUNNING) else 40
        for attempt in range(tries):
            try:
                return Ack.model_validate_json(
                    self._post(f"/attempts/{attempt_id}/report", data.model_dump_json()).content
                )
            except LinkError:
                if attempt == tries - 1:
                    if data.state == ReportState.RUNNING:
                        return Ack(ok=True)
                    return Ack(ok=False, stop=True, message="服务端没有回应")
                time.sleep(min(30, 2 + attempt * 2))
        return Ack(ok=False, stop=True)  # pragma: no cover

    def blob(self, sha256: str, cache_dir: Path) -> Path:
        target = cache_dir / sha256
        if target.is_file():
            return target
        cache_dir.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        try:
            with self._client.stream("GET", f"/blobs/{sha256}") as response:
                if response.status_code != 200:
                    raise LinkError(f"下载素材失败（{response.status_code}）")
                with partial.open("wb") as out:
                    for chunk in response.iter_bytes():
                        out.write(chunk)
        except httpx2.HTTPError as exc:
            raise LinkError(f"下载素材失败：{exc}") from exc
        partial.replace(target)
        return target

    def frame(self, session_id: uuid.UUID, jpeg: bytes, meta: FrameMeta) -> FrameAck:
        response = self._post(
            f"/sessions/{session_id}/frame",
            jpeg,
            {"Content-Type": "image/jpeg", "X-Frame-Meta": json.dumps(meta.model_dump(), ensure_ascii=True)},
        )
        return FrameAck.model_validate_json(response.content)

    def end_session(self, session_id: uuid.UUID, data: SessionEnd) -> None:
        self._post(f"/sessions/{session_id}/end", data.model_dump_json())

    def close(self) -> None:
        self._client.close()
