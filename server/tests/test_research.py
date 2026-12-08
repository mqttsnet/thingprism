from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from thingprism.core.crypto import SecretBox

from .conftest import add_member, login_as
from .fakes import FakeModel, FakeWeb, outbound
from .test_integrations import _docx, _pdf


@pytest.fixture
def web(app: FastAPI) -> Iterator[FakeWeb]:
    fake = FakeWeb()
    previous = app.state.outbound
    app.state.outbound = outbound(FakeModel(), fake)
    yield fake
    app.state.outbound = previous


def _base(workspace_id: str) -> str:
    return f"/api/workspaces/{workspace_id}"


def _upload(client: TestClient, workspace_id: str, name: str, data: bytes) -> Any:
    return client.post(
        f"{_base(workspace_id)}/sources/files",
        params={"filename": name},
        content=data,
        headers={"content-type": "application/octet-stream"},
    )


def test_notes_and_files_become_sources(client: TestClient, workspace_id: str) -> None:
    base = _base(workspace_id)
    note = client.post(
        f"{base}/sources/notes", json={"title": " 采访 笔记 ", "text": "受访者说：\n\n\n釉色偏青。"}
    )
    assert note.status_code == 201, note.text
    assert note.json()["title"] == "采访 笔记"
    assert note.json()["content"] == "受访者说：\n\n釉色偏青。"
    assert note.json()["kind"] == "note"

    md = _upload(client, workspace_id, "提纲.md", "# 烧制\n\n温度 1280℃".encode())
    assert md.status_code == 201, md.text
    assert (md.json()["title"], md.json()["filename"], md.json()["kind"]) == ("提纲", "提纲.md", "file")

    docx = _upload(client, workspace_id, "资料.docx", _docx("窑变的原理"))
    assert docx.status_code == 201
    assert docx.json()["title"] == "样例文档"
    assert "窑变的原理" in docx.json()["content"]

    pdf = _upload(client, workspace_id, "report.pdf", _pdf("Kiln report"))
    assert "Kiln report" in pdf.json()["content"]

    bad = _upload(client, workspace_id, "virus.exe", b"MZ\x90\x00")
    assert bad.status_code == 415
    broken = _upload(client, workspace_id, "broken.pdf", b"%PDF-1.4 nothing")
    assert broken.status_code == 422
    assert broken.json()["error"]["code"] == "file_unreadable"

    listing = client.get(f"{base}/sources").json()
    assert listing["total"] == 4
    assert client.get(f"{base}/sources", params={"q": "提纲"}).json()["total"] == 1
    assert client.get(f"{base}/sources", params={"kind": "note"}).json()["items"][0]["title"] == "采访 笔记"


def test_links_are_read_from_public_pages(client: TestClient, workspace_id: str, web: FakeWeb) -> None:
    base = _base(workspace_id)
    web.pages["https://example.com/glaze"] = (
        200,
        "text/html; charset=utf-8",
        "<title>釉的种类</title><p>青瓷的釉色来自铁。</p>".encode(),
    )
    created = client.post(f"{base}/sources/links", json={"url": "https://example.com/glaze"})
    assert created.status_code == 201, created.text
    source = created.json()
    assert (source["title"], source["site"], source["fetch_status"]) == ("釉的种类", "example.com", "ok")
    assert source["content"] == "青瓷的釉色来自铁。"
    assert source["fetched_at"] is not None

    again = client.post(f"{base}/sources/links", json={"url": "https://example.com/glaze"})
    assert again.json()["id"] == source["id"]  # the same address is saved once


def test_an_unreadable_page_is_saved_with_its_reason(
    client: TestClient, workspace_id: str, web: FakeWeb
) -> None:
    base = _base(workspace_id)
    created = client.post(
        f"{base}/sources/links",
        json={"url": "https://example.com/gone", "title": "搜索结果标题", "snippet": "搜索摘要里的一句话"},
    ).json()
    assert created["fetch_status"] == "failed"
    assert "不存在" in created["fetch_error"]
    assert created["content"] == "搜索摘要里的一句话"
    assert created["title"] == "搜索结果标题"

    # Reopening: the page is back, then gone again; the last good copy stays.
    web.pages["https://example.com/gone"] = (200, "text/plain", "恢复后的正文".encode())
    refreshed = client.post(f"{base}/sources/{created['id']}/refresh").json()
    assert (refreshed["fetch_status"], refreshed["content"]) == ("ok", "恢复后的正文")
    del web.pages["https://example.com/gone"]
    failed = client.post(f"{base}/sources/{created['id']}/refresh").json()
    assert failed["fetch_status"] == "failed"
    assert failed["content"] == "恢复后的正文"
    assert failed["fetch_error"]


def test_private_addresses_are_refused(client: TestClient, workspace_id: str, web: FakeWeb) -> None:
    web.private["intranet.example"] = "10.0.0.8"
    for url in ("http://intranet.example/", "http://127.0.0.1:8736/api/health", "http://[::1]/"):
        response = client.post(f"{_base(workspace_id)}/sources/links", json={"url": url})
        assert response.status_code == 422, url
        assert response.json()["error"]["code"] == "url_not_public"
    response = client.post(f"{_base(workspace_id)}/sources/links", json={"url": "file:///etc/passwd"})
    assert response.json()["error"]["code"] == "invalid_url"
    assert client.get(f"{_base(workspace_id)}/sources").json()["total"] == 0
    assert web.seen == []


def test_excerpts_cite_a_range_of_the_source(client: TestClient, workspace_id: str) -> None:
    base = _base(workspace_id)
    source = client.post(
        f"{base}/sources/notes", json={"title": "笔记", "text": "第一句。第二句很重要。第三句。"}
    ).json()
    created = client.post(
        f"{base}/sources/{source['id']}/excerpts", json={"start": 4, "end": 11, "note": "要点"}
    )
    assert created.status_code == 201
    assert created.json()["text"] == "第二句很重要。"
    for bad in ({"start": 5, "end": 5}, {"start": 0, "end": 999}, {"start": 3, "end": 2}):
        assert client.post(f"{base}/sources/{source['id']}/excerpts", json=bad).status_code == 422
    detail = client.get(f"{base}/sources/{source['id']}").json()
    assert [e["text"] for e in detail["excerpts"]] == ["第二句很重要。"]
    assert client.get(f"{base}/sources").json()["items"][0]["excerpt_count"] == 1
    excerpt_id = created.json()["id"]
    assert client.delete(f"{base}/sources/{source['id']}/excerpts/{excerpt_id}").status_code == 204
    assert (
        client.patch(f"{base}/sources/{source['id']}", json={"title": "新标题"}).json()["title"] == "新标题"
    )
    assert client.delete(f"{base}/sources/{source['id']}").status_code == 204
    assert client.get(f"{base}/sources/{source['id']}").status_code == 404


def test_search_needs_a_provider_and_reports_failures(
    app: FastAPI, client: TestClient, workspace_id: str, web: FakeWeb
) -> None:
    base = _base(workspace_id)
    response = client.post(f"{base}/research/search", json={"query": "青瓷"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "search_not_configured"

    configured = client.put(
        f"{base}/research/settings", json={"provider": "searxng", "base_url": "http://search/"}
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["base_url"] == "http://search"

    web.search_results = [
        {"title": "青瓷入门", "url": "https://example.com/a", "content": "简介"},
        {"title": "釉色", "url": "https://example.com/b", "content": ""},
    ]
    saved = client.post(
        f"{base}/sources/links", json={"url": "https://example.com/b", "title": "釉色"}
    ).json()
    results = client.post(f"{base}/research/search", json={"query": "青瓷"}).json()
    assert [(r["title"], r["saved_source_id"]) for r in results["results"]] == [
        ("青瓷入门", None),
        ("釉色", saved["id"]),
    ]

    web.search_status = 503
    failed = client.post(f"{base}/research/search", json={"query": "青瓷"})
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "search_failed"
    assert "直接粘贴网页链接" in failed.json()["error"]["message"]


def test_search_settings_are_for_admins_and_keys_are_sealed(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    base = _base(workspace_id)
    assert client.put(f"{base}/research/settings", json={"provider": "brave"}).status_code == 422
    saved = client.put(
        f"{base}/research/settings", json={"provider": "brave", "api_key": "brave-secret-9876"}
    ).json()
    assert (saved["key_hint"], saved["key_status"]) == ("…9876", "ok")
    with app.state.engine.connect() as conn:
        stored = conn.execute(text("SELECT api_key_sealed FROM search_settings")).scalar_one()
    assert "brave-secret" not in stored
    kept = client.put(f"{base}/research/settings", json={"provider": "brave"}).json()
    assert kept["key_hint"] == "…9876"  # unset api_key keeps the stored key

    original = app.state.secret_box
    try:
        app.state.secret_box = SecretBox(b"a different secret key entirely")
        assert client.get(f"{base}/research/settings").json()["key_status"] == "unreadable"
        response = client.post(f"{base}/research/search", json={"query": "x"})
        assert response.json()["error"]["code"] == "search_key_unreadable"
    finally:
        app.state.secret_box = original

    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")
    assert client.get(f"{base}/research/settings").status_code == 403
    assert client.post(f"{base}/sources/notes", json={"title": "t", "text": "x"}).status_code == 201

    add_member(app, workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    assert client.get(f"{base}/sources").status_code == 200
    assert client.post(f"{base}/sources/notes", json={"title": "t", "text": "x"}).status_code == 403
