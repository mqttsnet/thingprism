import hashlib
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.integrations.storage import LocalBlobStore

from .conftest import add_member, login_as, png_bytes, upload


def _store(app: FastAPI) -> LocalBlobStore:
    return app.state.blob_store


def _temp_files(app: FastAPI) -> list[Path]:
    return list(_store(app).temp_dir.glob("*.part"))


def test_upload_serves_the_file_with_range_and_safe_headers(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    data = png_bytes(1)
    asset = upload(client, workspace_id, "../../陶杯 01.png", data)

    assert asset["name"] == "陶杯 01.png"
    assert asset["kind"] == "image"
    assert asset["media_type"] == "image/png"
    assert asset["size"] == len(data)
    assert asset["sha256"] == hashlib.sha256(data).hexdigest()
    assert asset["reference_count"] == 0
    assert _store(app).path(asset["sha256"]).read_bytes() == data

    response = client.get(asset["content_url"])
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]
    assert "immutable" in response.headers["cache-control"]

    partial = client.get(asset["content_url"], headers={"range": "bytes=0-3"})
    assert partial.status_code == 206
    assert partial.content == data[:4]


def test_same_bytes_share_one_blob(client: TestClient, workspace_id: str) -> None:
    first = upload(client, workspace_id, "a.png", png_bytes(2))
    second = upload(client, workspace_id, "b.png", png_bytes(2))

    assert first["id"] != second["id"]
    assert first["sha256"] == second["sha256"]


def test_only_known_media_types_are_accepted(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/assets"
    for name, data in [
        ("page.html", b"<html><script>alert(1)</script></html>"),
        ("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'),
        ("notes.txt", "纯文本".encode()),
        # Still images in the MP4 container are refused, not stored as video.
        ("photo.avif", b"\x00\x00\x00\x1cftypavif" + b"\x00" * 32),
        ("photo.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 32),
    ]:
        response = client.post(url, params={"filename": name}, content=data)
        assert response.status_code == 415, name
        assert response.json()["error"]["code"] == "unsupported_media_type"

    empty = client.post(url, params={"filename": "empty.png"}, content=b"")
    assert empty.json()["error"]["code"] == "empty_file"

    video = upload(client, workspace_id, "clip.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
    assert (video["kind"], video["media_type"]) == ("video", "video/mp4")
    assert _temp_files(app) == []


def test_upload_size_limit(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    settings = app.state.settings
    original = settings.max_upload_mb
    settings.max_upload_mb = 0
    try:
        response = client.post(
            f"/api/workspaces/{workspace_id}/assets", params={"filename": "big.png"}, content=png_bytes(3)
        )
    finally:
        settings.max_upload_mb = original
    assert response.status_code == 413
    assert _temp_files(app) == []


def test_list_rename_archive(client: TestClient, workspace_id: str) -> None:
    url = f"/api/workspaces/{workspace_id}/assets"
    cup = upload(client, workspace_id, "陶杯.png", png_bytes(4))
    upload(client, workspace_id, "窑炉.png", png_bytes(5))

    assert client.get(url).json()["total"] == 2
    assert [a["name"] for a in client.get(url, params={"q": "陶"}).json()["items"]] == ["陶杯.png"]

    renamed = client.patch(f"{url}/{cup['id']}", json={"name": "成品 陶杯.png", "archived": True}).json()
    assert (renamed["name"], renamed["archived"]) == ("成品 陶杯.png", True)
    assert [a["name"] for a in client.get(url).json()["items"]] == ["窑炉.png"]
    assert [a["name"] for a in client.get(url, params={"archived": True}).json()["items"]] == [
        "成品 陶杯.png"
    ]
    # Archived assets keep working where they are used.
    assert client.get(renamed["content_url"]).status_code == 200


def test_unreferenced_asset_is_deleted_with_its_blob(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    asset = upload(client, workspace_id, "temp.png", png_bytes(6))
    path = _store(app).path(asset["sha256"])
    assert path.is_file()

    response = client.delete(f"/api/workspaces/{workspace_id}/assets/{asset['id']}")

    assert response.status_code == 204
    assert not path.exists()
    assert client.get(asset["content_url"]).status_code == 404


def test_blob_stays_while_another_asset_uses_it(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    first = upload(client, workspace_id, "a.png", png_bytes(7))
    upload(client, workspace_id, "b.png", png_bytes(7))

    client.delete(f"/api/workspaces/{workspace_id}/assets/{first['id']}")

    assert _store(app).path(first["sha256"]).is_file()


def test_referenced_asset_cannot_be_deleted(client: TestClient, workspace_id: str) -> None:
    asset = upload(client, workspace_id, "cover.png", png_bytes(8))
    work = client.post(f"/api/workspaces/{workspace_id}/works", json={"title": "陶杯"}).json()
    document_id = work["documents"][0]["id"]
    body = {
        "type": "doc",
        "content": [{"type": "figure", "attrs": {"assetId": asset["id"], "caption": "图一"}}],
    }
    saved = client.post(
        f"/api/workspaces/{workspace_id}/documents/{document_id}/revisions",
        json={"title": "陶杯", "body": body, "draft_version": 1},
    )
    assert saved.status_code == 200, saved.text
    # The draft moves on without the image; the revision still uses it.
    client.put(
        f"/api/workspaces/{workspace_id}/documents/{document_id}/draft",
        json={"version": 2, "title": "陶杯", "body": {"type": "doc", "content": [{"type": "paragraph"}]}},
    )

    response = client.delete(f"/api/workspaces/{workspace_id}/assets/{asset['id']}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "asset_in_use"
    assert response.json()["error"]["details"] == {"drafts": 0, "revisions": 1, "snapshots": 0}
    detail = client.get(f"/api/workspaces/{workspace_id}/assets/{asset['id']}").json()
    assert detail["reference_count"] == 1


def test_missing_file_is_reported_and_repaired_by_uploading_again(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    data = png_bytes(9)
    asset = upload(client, workspace_id, "lost.png", data)
    _store(app).path(asset["sha256"]).unlink()

    missing = client.get(asset["content_url"])
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "blob_missing"

    upload(client, workspace_id, "lost-again.png", data)
    assert client.get(asset["content_url"]).content == data


def test_viewer_can_read_but_not_upload(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    asset = upload(client, workspace_id, "shared.png", png_bytes(10))
    add_member(app, workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")

    assert client.get(asset["content_url"]).status_code == 200
    response = client.post(
        f"/api/workspaces/{workspace_id}/assets", params={"filename": "x.png"}, content=png_bytes(11)
    )
    assert response.status_code == 403
    assert client.delete(f"/api/workspaces/{workspace_id}/assets/{asset['id']}").status_code == 403


def test_stale_temp_files_are_removed(app: FastAPI) -> None:
    store = _store(app)
    old = store.new_temp()
    old.write_bytes(b"partial")
    fresh = store.new_temp()
    fresh.write_bytes(b"in flight")
    past = old.stat().st_mtime - 3 * 86400
    os.utime(old, (past, past))

    assert store.remove_stale_temp() == 1
    assert not old.exists()
    assert fresh.exists()
    fresh.unlink()
