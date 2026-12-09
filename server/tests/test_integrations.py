"""Outbound integrations in isolation: model client, page fetching (SSRF), search, text extraction."""

import io
import json
import socket
from typing import Any

import httpx2
import pytest

from thingprism.integrations import documents, llm
from thingprism.integrations.web import fetch, search

from .fakes import FakeModel, FakeWeb, Reply

ENDPOINT = llm.Endpoint(base_url="https://model.test/v1", model="demo-model", api_key="sk-test-0001")


def _model() -> tuple[FakeModel, httpx2.MockTransport]:
    model = FakeModel()
    return model, httpx2.MockTransport(model.handle)


# ---------------------------------------------------------------- model client


def test_streams_the_reply_and_sends_the_key() -> None:
    model, transport = _model()
    model.queue(Reply(text="你好，世界！"))

    pieces = list(llm.stream_chat(ENDPOINT, [{"role": "user", "content": "hi"}], transport=transport))

    assert "".join(pieces) == "你好，世界！"
    assert len(pieces) > 1
    assert model.requests[0]["model"] == "demo-model"
    assert model.requests[0]["stream"] is True
    assert model.keys == ["Bearer sk-test-0001"]


def test_accepts_a_reply_that_is_not_streamed() -> None:
    body = {"choices": [{"message": {"role": "assistant", "content": "整段回复"}}]}
    transport = httpx2.MockTransport(lambda _r: httpx2.Response(200, json=body))
    assert list(llm.stream_chat(ENDPOINT, [], transport=transport)) == ["整段回复"]


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, "auth"),
        (403, "auth"),
        (404, "not_found"),
        (429, "rate_limited"),
        (400, "refused"),
        (503, "unavailable"),
    ],
)
def test_status_errors_have_a_kind_and_a_chinese_message(status: int, kind: str) -> None:
    model, transport = _model()
    model.queue(Reply(status=status))
    with pytest.raises(llm.LLMError) as error:
        list(llm.stream_chat(ENDPOINT, [], transport=transport))
    assert error.value.kind == kind
    assert error.value.detail == "upstream says no"
    assert any("一" <= c <= "鿿" for c in error.value.message)


def test_connection_failures_and_empty_replies() -> None:
    _, transport = _model()
    down = llm.Endpoint(base_url="https://down.model.test/v1", model="m")
    with pytest.raises(llm.LLMError) as error:
        list(llm.stream_chat(down, [], transport=transport))
    assert error.value.kind == "unavailable"

    empty = httpx2.MockTransport(
        lambda _r: httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=b"data: [DONE]\n\n"
        )
    )
    with pytest.raises(llm.LLMError) as error:
        list(llm.stream_chat(ENDPOINT, [], transport=empty))
    assert error.value.kind == "bad_response"

    mid_stream = (
        b'data: {"choices":[{"delta":{"content":"a"}}]}\n\ndata: {"error":{"message":"overloaded"}}\n\n'
    )
    failing = httpx2.MockTransport(
        lambda _r: httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=mid_stream)
    )
    with pytest.raises(llm.LLMError) as error:
        list(llm.stream_chat(ENDPOINT, [], transport=failing))
    assert error.value.detail == "overloaded"


def test_base_url_rules() -> None:
    assert llm.normalize_base_url(" https://api.example.com/v1/ ") == "https://api.example.com/v1"
    assert (
        llm.normalize_base_url("https://api.example.com/v1/chat/completions") == "https://api.example.com/v1"
    )
    for local in (
        "http://localhost:11434/v1",
        "http://127.0.0.1:1234/v1",
        "http://192.168.1.20:8000/v1",
        "http://ollama:11434/v1",
        "http://host.docker.internal:11434/v1",
    ):
        assert llm.normalize_base_url(local) == local
    for bad in (
        "api.example.com",
        "ftp://x.example/v1",
        "https://user:pw@x.example/v1",
        "https://x.example/v1?a=1",
        "http://api.example.com/v1",
    ):
        with pytest.raises(llm.InvalidBaseURL):
            llm.normalize_base_url(bad)


def test_anthropic_protocol_streams_with_its_own_headers_and_shape() -> None:
    model, transport = _model()
    model.queue(Reply(text="来自 Claude 的回答"))
    endpoint = llm.Endpoint(
        base_url="https://model.test", model="claude-x", api_key="sk-test-0002", protocol="anthropic"
    )
    messages = [
        {"role": "system", "content": "你是写作助手"},
        {"role": "system", "content": "用中文回答"},
        {"role": "assistant", "content": "上一轮"},
        {"role": "user", "content": "第一段"},
        {"role": "user", "content": "第二段"},
    ]

    pieces = list(llm.stream_chat(endpoint, messages, temperature=1.4, transport=transport))

    assert "".join(pieces) == "来自 Claude 的回答"
    assert model.paths == ["POST /v1/messages"]
    assert model.keys == ["sk-test-0002"]
    body = model.requests[0]
    assert body["system"] == "你是写作助手\n\n用中文回答"
    # Turns alternate and start with the user; consecutive user turns are joined.
    assert [t["role"] for t in body["messages"]] == ["user", "assistant", "user"]
    assert body["messages"][2]["content"] == "第一段\n\n第二段"
    assert body["max_tokens"] == llm.ANTHROPIC_MAX_TOKENS
    assert body["temperature"] == 1.0
    assert body["stream"] is True


def test_anthropic_errors_and_plain_replies() -> None:
    endpoint = llm.Endpoint(base_url="https://model.test", model="claude-x", protocol="anthropic")
    plain = httpx2.MockTransport(
        lambda _r: httpx2.Response(200, json={"content": [{"type": "text", "text": "整段"}, {"type": "x"}]})
    )
    assert list(llm.stream_chat(endpoint, [{"role": "user", "content": "hi"}], transport=plain)) == ["整段"]

    def overloaded(_r: httpx2.Request) -> httpx2.Response:
        error = {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
        body = f"event: error\ndata: {json.dumps(error)}\n\n"
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())

    with pytest.raises(llm.LLMError) as error:
        list(llm.stream_chat(endpoint, [], transport=httpx2.MockTransport(overloaded)))
    assert error.value.detail == "busy"


def test_anthropic_base_url_is_the_host_root() -> None:
    for pasted in (
        "https://thingroute.com",
        "https://thingroute.com/v1",
        "https://thingroute.com/v1/messages/",
    ):
        assert llm.normalize_base_url(pasted, "anthropic") == "https://thingroute.com"
    assert llm.normalize_base_url("https://thingroute.com/v1", "openai") == "https://thingroute.com/v1"


def test_lists_models_in_both_protocols() -> None:
    model, transport = _model()
    model.models = ["b-model", "a-model", "a-model"]

    assert llm.list_models("openai", "https://model.test/v1", "sk-test-0001", transport=transport) == [
        "a-model",
        "b-model",
    ]
    assert llm.list_models("anthropic", "https://model.test", "sk-test-0002", transport=transport) == [
        "a-model",
        "b-model",
    ]
    assert model.paths == ["GET /v1/models", "GET /v1/models"]

    with pytest.raises(llm.LLMError) as error:
        llm.list_models("openai", "https://model.test/v1", "sk-wrong-0000", transport=transport)
    assert error.value.kind == "auth"
    missing = httpx2.MockTransport(lambda _r: httpx2.Response(404, text="not here"))
    with pytest.raises(llm.LLMError) as error:
        llm.list_models("openai", "https://model.test/v1", None, transport=missing)
    assert "直接填写模型名称" in error.value.message


# ---------------------------------------------------------------- page fetching


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.5",
        "192.168.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",  # noqa: S104 - an address that must be refused
        "::1",
        "fd00::1",
        "::ffff:127.0.0.1",
        "224.0.0.1",
    ],
)
def test_only_public_addresses_are_read(address: str) -> None:
    web = FakeWeb(private={"internal.example": address})
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page(
            "http://internal.example/admin", resolver=web.resolve, transport=httpx2.MockTransport(web.handle)
        )
    assert error.value.code == "not_public"
    assert web.seen == []


def test_a_redirect_cannot_reach_a_private_address() -> None:
    web = FakeWeb(private={"metadata.internal": "169.254.169.254"})
    web.pages["https://example.com/go"] = (302, "text/html", "http://metadata.internal/latest")
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page(
            "https://example.com/go", resolver=web.resolve, transport=httpx2.MockTransport(web.handle)
        )
    assert error.value.code == "not_public"
    assert len(web.seen) == 1


def test_fetch_connects_to_the_checked_address_and_follows_redirects() -> None:
    web = FakeWeb()
    web.pages["https://example.com/old"] = (301, "text/html", "/new")
    web.pages["https://example.com/new"] = (200, "text/html; charset=utf-8", "<p>正文</p>".encode())

    page = fetch.fetch_page(
        "https://example.com/old#top", resolver=web.resolve, transport=httpx2.MockTransport(web.handle)
    )

    assert page.url == "https://example.com/new"
    assert page.media_type == "text/html"
    assert page.content == "<p>正文</p>".encode()
    assert [r.url.host for r in web.seen] == ["93.184.216.34", "93.184.216.34"]
    assert web.seen[0].headers["host"] == "example.com"
    assert web.seen[0].extensions["sni_hostname"] == "example.com"


def test_fetch_errors() -> None:
    web = FakeWeb()
    transport = httpx2.MockTransport(web.handle)
    web.pages["https://example.com/big"] = (200, "text/html", b"x" * 2048)
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page("https://example.com/big", resolver=web.resolve, transport=transport, max_bytes=1024)
    assert error.value.code == "too_large"
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page("https://example.com/missing", resolver=web.resolve, transport=transport)
    assert "不存在" in error.value.message
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "https://user:pw@example.com/"):
        with pytest.raises(fetch.FetchError) as error:
            fetch.fetch_page(bad, resolver=web.resolve, transport=transport)
        assert error.value.code == "invalid_url"

    def no_such_host(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise socket.gaierror("nope")

    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page("https://nowhere.example/", resolver=no_such_host, transport=transport)
    assert error.value.code == "unresolvable"


# ---------------------------------------------------------------- search


def test_searxng_and_brave_results() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "search":
            assert request.url.params["format"] == "json"
            rows = [
                {"title": "<b>陶瓷</b> 入门", "url": "https://a.example/1", "content": "摘要 &amp; 说明"},
                {"title": "重复", "url": "https://a.example/1", "content": ""},
                {"title": "坏链接", "url": "javascript:alert(1)", "content": ""},
            ]
            return httpx2.Response(200, json={"results": rows})
        assert request.headers["x-subscription-token"] == "brave-key"
        return httpx2.Response(
            200, json={"web": {"results": [{"title": "B", "url": "https://b.example/", "description": "d"}]}}
        )

    transport = httpx2.MockTransport(handle)
    results = search.search("searxng", "陶瓷", base_url="http://search", transport=transport)
    assert [(r.title, r.url, r.snippet) for r in results] == [
        ("陶瓷 入门", "https://a.example/1", "摘要 & 说明")
    ]
    brave = search.search("brave", "x", api_key="brave-key", transport=transport)
    assert brave[0].url == "https://b.example/"


def test_search_failures() -> None:
    def busy(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(429, text="slow down")

    with pytest.raises(search.SearchError) as error:
        search.search("searxng", "x", base_url="http://search", transport=httpx2.MockTransport(busy))
    assert error.value.code == "rate_limited"

    def html(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="<html>captcha</html>")

    with pytest.raises(search.SearchError) as error:
        search.search("searxng", "x", base_url="http://search", transport=httpx2.MockTransport(html))
    assert error.value.code == "bad_response"


# ---------------------------------------------------------------- text extraction


def _docx(*paragraphs: str) -> bytes:
    from docx import Document

    document = Document()
    document.core_properties.title = "样例文档"
    for text in paragraphs:
        document.add_paragraph(text)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "尺寸"
    table.rows[0].cells[1].text = "8cm"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf(text: str) -> bytes:
    """A one-page PDF with ASCII text, written by hand (pypdf reads it back)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_extracts_text_from_supported_files() -> None:
    assert documents.kind_of_file("notes.md", b"# T") == "markdown"
    assert documents.kind_of_file("a.pdf", b"%PDF-1.7") == "pdf"
    assert documents.kind_of_file("a.docx", b"PK\x03\x04") == "docx"
    assert documents.kind_of_file("a.zip", b"PK\x03\x04") is None
    assert documents.kind_of_file("a.exe", b"MZ") is None

    gbk = documents.extract("第一行\r\n\r\n\r\n第二行   有空格".encode("gb18030"), "text")
    assert gbk.text == "第一行\n\n第二行 有空格"

    page = documents.extract(
        "<html><head><title>标题 A</title><style>p{}</style></head><body><nav>菜单</nav>"
        "<h1>大标题</h1><p>段落<b>一</b></p><script>alert(1)</script><p>段落二</p></body></html>".encode(),
        "html",
    )
    assert page.title == "标题 A"
    assert page.text == "大标题\n\n段落一\n\n段落二"

    docx = documents.extract(_docx("第一段", "第二段"), "docx")
    assert docx.title == "样例文档"
    assert docx.text == "第一段\n第二段\n尺寸 | 8cm"

    pdf = documents.extract(_pdf("Hello ThingPrism"), "pdf")
    assert "Hello ThingPrism" in pdf.text


def test_extraction_errors() -> None:
    with pytest.raises(documents.ExtractError) as error:
        documents.extract(b"%PDF-1.4 broken", "pdf")
    assert error.value.code == "unreadable"
    with pytest.raises(documents.ExtractError):
        documents.extract(b"PK\x03\x04 not a docx", "docx")
    with pytest.raises(documents.ExtractError) as error:
        documents.extract(b"\x00\x01binary", "text")
    assert error.value.code == "binary"
    long = documents.extract(("字" * (documents.MAX_CHARS + 10)).encode(), "text")
    assert long.truncated and len(long.text) == documents.MAX_CHARS


def test_sse_lines_ignore_keepalives_and_usage() -> None:
    assert llm._event_text(": keep-alive") == ""
    assert llm._event_text("data: " + json.dumps({"choices": [], "usage": {"total_tokens": 3}})) == ""
    assert llm._event_text("data: [DONE]") is None
