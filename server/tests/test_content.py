import io
import uuid
import zipfile
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.workspace.models import Membership, Workspace
from thingprism.modules.workspace.schemas import Role

from .conftest import add_member, login_as, png_bytes, upload


def doc(*blocks: dict[str, Any]) -> dict[str, Any]:
    return {"type": "doc", "content": list(blocks)}


def para(text: str) -> dict[str, Any]:
    return {"type": "paragraph", "content": [{"type": "text", "text": text}]}


def figure(asset_id: str, caption: str) -> dict[str, Any]:
    return {"type": "figure", "attrs": {"assetId": asset_id, "caption": caption}}


class Editor:
    """Thin client for one document, the way the web editor uses the API."""

    def __init__(self, client: TestClient, workspace_id: str, title: str = "陶杯") -> None:
        self.client = client
        self.base = f"/api/workspaces/{workspace_id}"
        self.work = client.post(f"{self.base}/works", json={"title": title}).json()
        self.document_id = self.work["documents"][0]["id"]
        self.version = 1

    def draft(self) -> dict[str, Any]:
        return self.client.get(f"{self.base}/documents/{self.document_id}/draft").json()

    def autosave(self, title: str, body: dict[str, Any], version: int | None = None, **extra: Any):
        response = self.client.put(
            f"{self.base}/documents/{self.document_id}/draft",
            json={"version": version or self.version, "title": title, "body": body, **extra},
        )
        if response.status_code == 200:
            self.version = response.json()["version"]
        return response

    def save(self, title: str, body: dict[str, Any], reason: str = "save", **extra: Any) -> dict[str, Any]:
        response = self.client.post(
            f"{self.base}/documents/{self.document_id}/revisions",
            json={"title": title, "body": body, "reason": reason, "draft_version": self.version, **extra},
        )
        assert response.status_code == 200, response.text
        result = response.json()
        self.version = result["draft"]["version"]
        return result

    def revisions(self) -> list[dict[str, Any]]:
        return self.client.get(f"{self.base}/documents/{self.document_id}/revisions").json()

    def revision(self, revision_id: str) -> dict[str, Any]:
        return self.client.get(f"{self.base}/revisions/{revision_id}").json()


def test_new_work_has_a_master_document_and_empty_draft(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id, title="  做一只  陶杯 ")

    assert editor.work["title"] == "做一只 陶杯"
    assert [(d["kind"], d["draft_version"], d["head_revision"]) for d in editor.work["documents"]] == [
        ("master", 1, None)
    ]
    draft = editor.draft()
    assert draft["body"] == doc({"type": "paragraph"})
    assert (draft["version"], draft["saved"], draft["schema_version"]) == (1, False, 1)


def test_autosave_moves_the_version_and_rejects_stale_writes(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    first = editor.autosave("陶杯", doc(para("第一段")))
    assert first.status_code == 200
    assert first.json()["version"] == 2

    # A second window still holds version 1.
    stale = editor.autosave("陶杯", doc(para("另一个窗口的改动")), version=1)

    assert stale.status_code == 409
    error = stale.json()["error"]
    assert error["code"] == "draft_conflict"
    assert error["details"]["version"] == 2
    assert error["details"]["body"] == doc(para("第一段"))
    assert editor.draft()["body"] == doc(para("第一段"))


def test_saving_records_immutable_revisions(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    first = editor.save("陶杯", doc(para("拉坯")))
    again = editor.save("陶杯", doc(para("拉坯")), reason="close")
    second = editor.save("陶杯 · 上釉", doc(para("拉坯"), para("上釉")))

    assert (first["created"], first["revision"]["number"], first["revision"]["created_by_name"]) == (
        True,
        1,
        "Owner",
    )
    assert again["created"] is False
    assert again["revision"]["id"] == first["revision"]["id"]
    assert second["revision"]["parent_id"] == first["revision"]["id"]
    assert second["draft"]["saved"] is True
    assert editor.revision(first["revision"]["id"])["body"] == doc(para("拉坯"))
    assert [r["number"] for r in editor.revisions()] == [2, 1]

    editor.autosave("陶杯 · 上釉", doc(para("改了一点")))
    assert editor.draft()["saved"] is False
    work = client.get(f"/api/workspaces/{workspace_id}/works/{editor.work['id']}").json()
    assert work["revision_count"] == 2
    assert work["documents"][0]["saved"] is False


def test_restore_creates_a_new_revision_and_updates_the_draft(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    old = editor.save("初稿", doc(para("旧文字")))["revision"]
    editor.save("二稿", doc(para("新文字")))

    response = client.post(
        f"/api/workspaces/{workspace_id}/revisions/{old['id']}/restore",
        json={"draft_version": editor.version},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["created"] is True
    assert (result["revision"]["number"], result["revision"]["reason"]) == (3, "restore")
    assert result["revision"]["restored_from_id"] == old["id"]
    assert (result["draft"]["title"], result["draft"]["body"]) == ("初稿", doc(para("旧文字")))
    assert result["draft"]["saved"] is True


def test_conflict_copy_keeps_the_losing_text_without_touching_the_draft(
    client: TestClient, workspace_id: str
) -> None:
    editor = Editor(client, workspace_id)
    editor.autosave("陶杯", doc(para("窗口 A 的版本")))

    response = client.post(
        f"/api/workspaces/{workspace_id}/documents/{editor.document_id}/revisions",
        json={"title": "陶杯", "body": doc(para("窗口 B 的版本")), "reason": "conflict"},
    )

    assert response.status_code == 200
    assert response.json()["draft"] is None
    assert response.json()["revision"]["reason"] == "conflict"
    assert editor.draft()["body"] == doc(para("窗口 A 的版本"))
    kept = editor.revision(response.json()["revision"]["id"])
    assert kept["body"] == doc(para("窗口 B 的版本"))


def test_a_conflict_copy_never_becomes_the_current_revision(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    saved = editor.save("陶杯", doc(para("选中的版本")))
    revisions = f"/api/workspaces/{workspace_id}/documents/{editor.document_id}/revisions"
    losing = {"title": "陶杯", "body": doc(para("没选的版本")), "reason": "conflict"}

    first = client.post(revisions, json=losing).json()["revision"]
    retried = client.post(revisions, json=losing).json()

    assert first["number"] == saved["revision"]["number"] + 1
    assert (retried["created"], retried["revision"]["id"]) == (False, first["id"])
    work = client.get(f"/api/workspaces/{workspace_id}/works/{editor.work['id']}").json()
    master = work["documents"][0]
    assert master["head_revision"]["id"] == saved["revision"]["id"]
    assert master["saved"] is True
    assert work["revision_count"] == 2
    assert editor.draft()["head_revision_id"] == saved["revision"]["id"]

    after = editor.save("陶杯", doc(para("又改了一次")))
    assert after["revision"]["number"] == 3
    assert after["revision"]["parent_id"] == saved["revision"]["id"]


def test_documents_are_validated_and_normalized(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    for bad in [
        doc({"type": "codeBlock", "content": [{"type": "text", "text": "x"}]}),
        doc({"type": "heading", "attrs": {"level": 1}, "content": [{"type": "text", "text": "x"}]}),
        doc({"type": "paragraph", "content": [{"type": "text", "text": "x", "marks": [{"type": "code"}]}]}),
        doc(figure("not-a-uuid", "")),
        {"type": "paragraph"},
    ]:
        response = editor.autosave("x", bad)
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "invalid_document"

    messy = doc(
        {
            "type": "paragraph",
            "attrs": {"textAlign": "left", "style": "x"},
            "content": [
                {
                    "type": "text",
                    "text": "坏链接",
                    "marks": [{"type": "link", "attrs": {"href": "javascript:alert(1)"}}],
                },
                {
                    "type": "text",
                    "text": "好链接",
                    "marks": [{"type": "link", "attrs": {"href": "https://example.com", "target": "_blank"}}],
                },
            ],
        },
    )
    saved = editor.autosave("x", messy).json()
    assert saved["body"] == doc(
        {
            "type": "paragraph",
            "content": [
                {"type": "text", "text": "坏链接"},
                {
                    "type": "text",
                    "text": "好链接",
                    "marks": [{"type": "link", "attrs": {"href": "https://example.com"}}],
                },
            ],
        }
    )


def test_figures_must_be_images_of_this_workspace(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    editor = Editor(client, workspace_id)
    video = upload(client, workspace_id, "clip.mp4", b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32)
    assert editor.autosave("x", doc(figure(video["id"], ""))).status_code == 422

    with app.state.session_factory.begin() as session:
        other = Workspace(name="别人的工作区")
        session.add(other)
    foreign = str(uuid.uuid4())
    response = editor.autosave("x", doc(figure(foreign, "")))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_asset"


def test_draft_references_follow_the_content(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    image = upload(client, workspace_id, "a.png", png_bytes(20))
    assets = f"/api/workspaces/{workspace_id}/assets/{image['id']}"

    editor.autosave("x", doc(figure(image["id"], "")))
    assert client.get(assets).json()["reference_count"] == 1
    editor.autosave("x", doc(para("图片删掉了")))
    assert client.get(assets).json()["reference_count"] == 0
    assert client.delete(assets).status_code == 204


def test_library_lists_searches_and_archives(client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}/works"
    cup = Editor(client, workspace_id, title="陶杯")
    image = upload(client, workspace_id, "a.png", png_bytes(21))
    cup.autosave("陶杯", doc(para("记录一次拉坯和上釉"), figure(image["id"], "成品")))
    Editor(client, workspace_id, title="窑炉笔记")

    listing = client.get(base).json()
    assert [w["title"] for w in listing["items"]] == ["窑炉笔记", "陶杯"]
    cup_summary = listing["items"][1]
    assert cup_summary["summary"] == "记录一次拉坯和上釉 成品"
    assert cup_summary["cover_asset_id"] == image["id"]
    assert [w["title"] for w in client.get(base, params={"q": "上釉"}).json()["items"]] == ["陶杯"]

    archived = client.patch(f"{base}/{cup.work['id']}", json={"archived": True}).json()
    assert archived["archived"] is True
    assert [w["title"] for w in client.get(base).json()["items"]] == ["窑炉笔记"]
    assert [w["title"] for w in client.get(base, params={"archived": True}).json()["items"]] == ["陶杯"]


def test_export_keeps_image_order_and_captions(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    first = upload(client, workspace_id, "拉坯.png", png_bytes(30))
    second = upload(client, workspace_id, "上釉.png", png_bytes(31))
    body = doc(
        para("从一块泥开始。"),
        figure(second["id"], "第二步：上釉"),
        {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "细节"}]},
        figure(first["id"], "第一步：拉坯"),
        {"type": "bulletList", "content": [{"type": "listItem", "content": [para("温度 1230℃")]}]},
    )
    revision = editor.save("做一只 陶杯", body, cover_asset_id=first["id"])["revision"]
    url = f"/api/workspaces/{workspace_id}/revisions/{revision['id']}/export"

    html_zip = client.get(url, params={"format": "html"})
    assert html_zip.headers["content-type"] == "application/zip"
    assert "filename*=UTF-8''" in html_zip.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(html_zip.content)) as archive:
        names = archive.namelist()
        page = archive.read("index.html").decode()
        assert archive.read("assets/01-上釉.png") == png_bytes(31)
        assert archive.read("assets/02-拉坯.png") == png_bytes(30)
    assert sorted(names) == ["assets/01-上釉.png", "assets/02-拉坯.png", "index.html"]
    assert page.index("第二步：上釉") < page.index("第一步：拉坯")
    assert '<img src="assets/01-上釉.png" alt="第二步：上釉"><figcaption>第二步：上釉</figcaption>' in page
    assert '<meta property="og:image" content="assets/02-拉坯.png">' in page

    md_zip = client.get(url, params={"format": "markdown"})
    with zipfile.ZipFile(io.BytesIO(md_zip.content)) as archive:
        markdown = archive.read("做一只 陶杯-v1.md").decode()
    assert markdown == (
        "# 做一只 陶杯\n\n从一块泥开始。\n\n![第二步：上釉](assets/01-上釉.png)\n*第二步：上釉*\n\n"
        "## 细节\n\n![第一步：拉坯](assets/02-拉坯.png)\n*第一步：拉坯*\n\n- 温度 1230℃\n"
    )

    text = client.get(url, params={"format": "text"})
    assert text.headers["content-type"].startswith("text/plain")
    assert text.text == (
        "做一只 陶杯\n\n从一块泥开始。\n\n[图片：第二步：上釉]\n\n"
        "细节\n\n[图片：第一步：拉坯]\n\n• 温度 1230℃\n"
    )


def test_other_workspaces_and_roles(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id)
    revision = editor.save("陶杯", doc(para("x")))["revision"]

    with app.state.session_factory.begin() as session:
        other = Workspace(name="另一个工作区")
        session.add(other)
        session.flush()
        owner_id = uuid.UUID(client.get("/api/auth/me").json()["id"])
        session.add(Membership(workspace_id=other.id, user_id=owner_id, role=Role.OWNER))
        other_id = str(other.id)
    # A document is only reachable through its own workspace (rule R6).
    assert client.get(f"/api/workspaces/{other_id}/documents/{editor.document_id}/draft").status_code == 404
    assert client.get(f"/api/workspaces/{other_id}/revisions/{revision['id']}").status_code == 404
    assert client.get(f"/api/workspaces/{other_id}/works").json()["total"] == 0

    add_member(app, workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    assert (
        client.get(f"/api/workspaces/{workspace_id}/documents/{editor.document_id}/draft").status_code == 200
    )
    assert editor.autosave("x", doc(para("viewer edit"))).status_code == 403
    assert client.post(f"/api/workspaces/{workspace_id}/works", json={}).status_code == 403
