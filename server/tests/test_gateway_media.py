"""Gateway non-chat endpoints: embeddings, image generations, audio speech and transcriptions."""

from collections.abc import Iterator

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.modules.accounts import service as accounts
from thingprism.modules.gateway.worker import ModelLists
from thingprism.modules.usage.models import UsageRecord

from .hub import Hub

OPENAI = "api.openai.com"
KEY_1 = "sk-canary-media-0001"
KEY_2 = "sk-canary-media-0002"
MODELS = ["text-embedding-3-small", "gpt-image-1", "gpt-4o-mini-tts", "whisper-1"]


class MediaUpstream:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, bytes]] = []
        self.fail_first_embedding = False

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        auth = request.headers.get("authorization", "")
        if path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": m} for m in MODELS]})
        self.calls.append((path, auth, request.content))
        if path.endswith("/embeddings"):
            if self.fail_first_embedding and KEY_1 in auth:
                return httpx2.Response(
                    429,
                    json={"error": {"message": "Rate limit reached", "type": "rate_limit_error"}},
                    headers={"retry-after": "3"},
                )
            return httpx2.Response(
                200,
                json={
                    "object": "list",
                    "model": "text-embedding-3-small",
                    "data": [{"object": "embedding", "index": 0, "embedding": [0.1, 0.2]}],
                    "usage": {"prompt_tokens": 12, "total_tokens": 12},
                },
            )
        if path.endswith("/images/generations"):
            return httpx2.Response(
                200,
                json={
                    "created": 1767000000,
                    "data": [{"b64_json": "iVBORw0KGgo="}],
                    "usage": {"input_tokens": 20, "output_tokens": 100, "total_tokens": 120},
                },
            )
        if path.endswith("/audio/speech"):
            return httpx2.Response(200, content=b"ID3-fake-mp3-bytes", headers={"content-type": "audio/mpeg"})
        if path.endswith("/audio/transcriptions"):
            return httpx2.Response(200, json={"text": "hello world"})
        return httpx2.Response(404, json={"error": {"message": "not found"}})


@pytest.fixture
def upstream(app: FastAPI) -> Iterator[MediaUpstream]:
    service = MediaUpstream()
    gateway = app.state.gateway
    gateway.transport = httpx2.MockTransport(service.handle)
    gateway._clients.clear()
    gateway.requests.reset()
    gateway.wrong_keys.reset()
    yield service
    gateway.transport = None


def _add_key(hub: Hub, name: str, api_key: str) -> str:
    account_id = hub.account(name, provider="openai")
    with hub.session() as session:
        row = accounts.get(session, hub.ws, account_id)
        accounts.keep_key(hub.app.state.secret_box, row, api_key)
    return str(account_id)


def _setup_app(hub: Hub) -> str:
    _add_key(hub, "OpenAI 1", KEY_1)
    _add_key(hub, "OpenAI 2", KEY_2)
    lists: ModelLists = hub.app.state.gateway_models
    lists.refresh(hub.ws)
    created = hub.call("POST", "/gateway/apps", status=201, json={"name": "Media App"})
    return str(created["key"])


def test_embeddings_failover_and_token_usage(hub: Hub, upstream: MediaUpstream) -> None:
    key = _setup_app(hub)
    upstream.fail_first_embedding = True
    client = TestClient(hub.app)
    response = client.post(
        "/v1/embeddings",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "text-embedding-3-small", "input": "hello"},
    )
    assert response.status_code == 200
    assert response.json()["data"][0]["embedding"] == [0.1, 0.2]
    assert len(upstream.calls) == 2
    assert KEY_1 in upstream.calls[0][1] and KEY_2 in upstream.calls[1][1]
    with hub.session() as session:
        records = list(session.scalars(select(UsageRecord)))
    assert any(r.input == 12 and r.model == "text-embedding-3-small" for r in records)


def test_images_and_audio_endpoints(hub: Hub, upstream: MediaUpstream) -> None:
    key = _setup_app(hub)
    client = TestClient(hub.app)
    headers = {"Authorization": f"Bearer {key}"}

    img = client.post(
        "/v1/images/generations",
        headers=headers,
        json={"model": "gpt-image-1", "prompt": "a prism"},
    )
    assert img.status_code == 200
    assert img.json()["data"][0]["b64_json"] == "iVBORw0KGgo="

    tts = client.post(
        "/v1/audio/speech",
        headers=headers,
        json={"model": "gpt-4o-mini-tts", "voice": "alloy", "input": "hi"},
    )
    assert tts.status_code == 200
    assert tts.headers["content-type"].startswith("audio/mpeg")
    assert tts.content == b"ID3-fake-mp3-bytes"

    stt = client.post(
        "/v1/audio/transcriptions",
        headers=headers,
        data={"model": "whisper-1"},
        files={"file": ("clip.wav", b"RIFF-fake", "audio/wav")},
    )
    assert stt.status_code == 200
    assert stt.json() == {"text": "hello world"}
    assert upstream.calls[-1][0].endswith("/audio/transcriptions")
