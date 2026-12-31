"""Gateway non-chat endpoints: embeddings, image generations, audio speech and transcriptions."""

import json
from collections.abc import Iterator

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.integrations.llm import field_of, read_form
from thingprism.modules.accounts import service as accounts
from thingprism.modules.gateway import reading
from thingprism.modules.gateway.models import GatewayCatalog
from thingprism.modules.gateway.worker import ModelLists
from thingprism.modules.usage.models import UsageRecord

from .hub import Hub

OPENAI = "api.openai.com"
KEY_1 = "sk-canary-media-0001"
KEY_2 = "sk-canary-media-0002"
SPOKEN = {"input_tokens": 14, "output_tokens": 3, "total_tokens": 17}
MODELS = ["text-embedding-3-small", "gpt-image-1", "gpt-4o-mini-tts", "whisper-1", "gpt-5.5", "gpt-hears-1"]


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
            if b'name="stream"' in request.content:
                done = {"type": "transcript.text.done", "text": "hi", "usage": {"type": "tokens"} | SPOKEN}
                events = f'data: {{"type": "transcript.text.delta"}}\n\ndata: {json.dumps(done)}\n\n'
                return httpx2.Response(200, text=events, headers={"content-type": "text/event-stream"})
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


def test_what_does_not_talk_is_no_model_for_a_conversation(hub: Hub, upstream: MediaUpstream) -> None:
    """A real list names both kinds. Those for conversations are what people and applications choose from."""
    key = _setup_app(hub)
    client = TestClient(hub.app)
    headers = {"Authorization": f"Bearer {key}"}
    listed = [m["id"] for m in client.get("/v1/models", headers=headers).json()["data"]]
    assert listed == ["gpt-5.5", "gpt-hears-1"]
    assert client.get("/v1beta/models", headers=headers).json()["models"][0]["name"] == "models/gpt-5.5"
    said = [{"role": "user", "content": "hi"}]
    answer = client.post(
        "/v1/chat/completions", headers=headers, json={"model": "whisper-1", "messages": said}
    )
    assert answer.status_code == 404 and not upstream.calls
    unknown = client.post("/v1/embeddings", headers=headers, json={"model": "nobody-has-it", "input": "x"})
    assert unknown.status_code == 404 and not upstream.calls


def test_who_looks_for_them_finds_them(hub: Hub, upstream: MediaUpstream) -> None:
    key = _setup_app(hub)
    client = TestClient(hub.app, headers={"Authorization": f"Bearer {key}"})

    def named(path: str) -> dict[str, list[str]]:
        listed = client.get(path).json()["data"]
        return {m["id"]: m["architecture"]["output_modalities"] for m in listed}

    others = {
        "gpt-4o-mini-tts": ["speech"],
        "gpt-image-1": ["image"],
        "text-embedding-3-small": ["embeddings"],
        "whisper-1": ["transcription"],
    }
    talking = {"gpt-5.5": ["text"], "gpt-hears-1": ["text"]}
    assert named("/v1/models") == talking == named("/v1/models?output_modalities=text")
    assert named("/v1/models?output_modalities=all") == talking | others
    assert set(named("/v1/models?output_modalities=embeddings,image")) == {
        "gpt-image-1",
        "text-embedding-3-small",
    }
    for path, kind in (
        ("/v1/embeddings/models", "embeddings"),
        ("/v1/images/models", "image"),
        ("/v1/audio/speech/models", "speech"),
        ("/v1/audio/transcriptions/models", "transcription"),
    ):
        assert named(path) == {name: made for name, made in others.items() if made == [kind]}
    assert TestClient(hub.app).get("/v1/embeddings/models").status_code == 401


def test_an_application_finds_only_what_it_may_use(hub: Hub, upstream: MediaUpstream) -> None:
    _setup_app(hub)
    app = hub.call(
        "POST", "/gateway/apps", status=201, json={"name": "RAG", "models": ["text-embedding-3-small"]}
    )
    client = TestClient(hub.app, headers={"Authorization": f"Bearer {app['key']}"})
    listed = client.get("/v1/models?output_modalities=all").json()
    assert [m["id"] for m in listed["data"]] == ["text-embedding-3-small"] and listed["first_id"]
    assert client.get("/v1/models").json()["first_id"] is None


def test_the_page_has_them_in_a_group_of_their_own(hub: Hub, upstream: MediaUpstream) -> None:
    _setup_app(hub)
    models = hub.call("GET", "/gateway/models")
    assert [(m["name"], m["makes"]) for m in models] == [
        ("gpt-5.5", None),
        ("gpt-hears-1", None),
        ("gpt-4o-mini-tts", "speech"),
        ("gpt-image-1", "image"),
        ("text-embedding-3-small", "embeddings"),
        ("whisper-1", "transcription"),
    ]
    assert len(models[2]["order"]) == 2
    alias = {"name": "mine", "alias_of": "whisper-1"}
    assert hub.refused("POST", "/gateway/aliases", json=alias)["code"] == "gateway_model_not_found"
    update = {"fallbacks": ["whisper-1"]}
    assert hub.refused("PATCH", "/gateway/models/gpt-5.5", json=update)["code"] == "gateway_model_not_found"
    assert hub.call("POST", "/gateway/models/refresh")["models"] == 2


def test_lists_that_were_read_earlier_are_understood(hub: Hub, upstream: MediaUpstream) -> None:
    _setup_app(hub)
    with hub.session() as session:
        for row in session.scalars(select(GatewayCatalog)):
            row.models = [{**e, "for": "other"} if "for" in e else e for e in row.models]
    made = {m["name"]: m["makes"] for m in hub.call("GET", "/gateway/models")}
    assert made["whisper-1"] == "transcription" and made["gpt-5.5"] is None


def test_a_service_that_has_no_such_endpoint_is_not_asked(hub: Hub, upstream: MediaUpstream) -> None:
    hub.account("Claude", provider="anthropic")
    key = hub.call("POST", "/gateway/apps", status=201, json={"name": "App"})["key"]
    client = TestClient(hub.app, raise_server_exceptions=False)
    asked = {"model": "text-embedding-3-small", "input": "x"}
    answer = client.post("/v1/embeddings", headers={"Authorization": f"Bearer {key}"}, json=asked)
    assert answer.status_code == 404 and not upstream.calls
    assert answer.json()["error"]["code"] == "upstream_model_not_found"
    assert hub.call("GET", "/gateway/requests")[0]["status"] == 404, "it is kept like any other"


# ------------------------------------------------------------------ speech is sent as a form


def _speech(hub: Hub, key: str, **fields: str) -> httpx2.Response:
    return TestClient(hub.app).post(
        "/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}"},
        data=fields,
        files={"file": ("Aufnahme 1.wav", b"RIFF\r\n--fake\x00\xff", "audio/wav")},
    )


def _sent(upstream: MediaUpstream) -> dict[str, tuple[bytes, str | None]]:
    """The form the service got, read the way it would."""
    raw = upstream.calls[-1][2]
    boundary = raw.split(b"\r\n", 1)[0][2:].decode()
    parts = read_form(raw, f"multipart/form-data; boundary={boundary}")
    assert parts is not None and len({p.name for p in parts}) == len(parts)
    return {p.name: (p.content, p.file_name) for p in parts}


def test_a_form_names_the_model_that_was_chosen(hub: Hub, upstream: MediaUpstream) -> None:
    key = _setup_app(hub)
    hub.call("POST", "/gateway/aliases", status=201, json={"name": "diktat", "alias_of": "gpt-hears-1"})
    answer = _speech(hub, key, model="diktat", language="de")
    assert answer.status_code == 200
    assert _sent(upstream) == {
        "model": (b"gpt-hears-1", None),
        "language": (b"de", None),
        "file": (b"RIFF\r\n--fake\x00\xff", "Aufnahme 1.wav"),
    }


def test_no_form_gets_past_the_models_of_an_application(hub: Hub, upstream: MediaUpstream) -> None:
    """Whatever is read here as the model is what the service is asked for."""
    _setup_app(hub)
    body = {"name": "Only whisper", "models": ["whisper-1"]}
    key = hub.call("POST", "/gateway/apps", status=201, json=body)["key"]
    refused = _speech(hub, key, model="gpt-image-1")
    assert refused.status_code == 403 and not upstream.calls
    hidden = _speech(hub, key, prompt='name="model"\r\n\r\nwhisper-1\r\n--', model="gpt-image-1")
    assert hidden.status_code == 403 and not upstream.calls
    mark = b"--x\r\nContent-Disposition: form-data; "
    twice = b'name="model"\r\n\r\nwhisper-1\r\n%sname="model"\r\n\r\ngpt-image-1\r\n--x--\r\n' % mark
    answer = TestClient(hub.app).post(
        "/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {key}", "content-type": "multipart/form-data; boundary=x"},
        content=mark + twice,
    )
    assert answer.status_code == 400 and not upstream.calls


def test_a_form_is_read_with_the_same_limit(
    hub: Hub, upstream: MediaUpstream, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = _setup_app(hub)
    monkeypatch.setattr(reading._read, "__defaults__", None)
    monkeypatch.setattr(reading.read_a_form, "__defaults__", (100,))
    answer = _speech(hub, key, model="whisper-1")
    assert answer.status_code == 400 and not upstream.calls


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"--x--",
        b"--x\r\n\r\nno name\r\n--x--",
        b'--x\r\nContent-Disposition: attachment; name="model"\r\n\r\na\r\n--x--',
        b'--x\r\nContent-Disposition: form-data; name="model"\r\n\r\na',
        b'--x\nContent-Disposition: form-data; name="model"\n\na\n--x--',
    ],
)
def test_what_is_no_form(raw: bytes) -> None:
    parts = read_form(raw, "multipart/form-data; boundary=x")
    assert parts is None or field_of(parts, "model") is None
    assert read_form(raw, "application/json") is None and read_form(raw, "") is None


def test_tokens_in_the_last_event_are_counted(hub: Hub, upstream: MediaUpstream) -> None:
    key = _setup_app(hub)
    assert _speech(hub, key, model="whisper-1", stream="true").status_code == 200
    with hub.session() as session:
        [record] = session.scalars(select(UsageRecord)).all()
    assert (record.input, record.output) == (14, 3)
