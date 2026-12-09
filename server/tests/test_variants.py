import io
import zipfile
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .conftest import add_member, login_as, png_bytes, upload
from .test_content import Editor, doc, figure, para


class Variant:
    """A platform version, edited the way the web form does: plain lines plus pictures."""

    def __init__(self, client: TestClient, workspace_id: str, document_id: str) -> None:
        self.client = client
        self.base = f"/api/workspaces/{workspace_id}"
        self.document_id = document_id
        self.version = self.draft()["version"]

    def draft(self) -> dict[str, Any]:
        response = self.client.get(f"{self.base}/documents/{self.document_id}/draft")
        assert response.status_code == 200, response.text
        return response.json()

    def edit(self, **changes: Any) -> Any:
        current = self.draft()
        body = {
            "version": self.version,
            "title": current["title"],
            "body": current["body"],
            "cover_asset_id": current["cover_asset_id"],
            "fields": current["fields"],
        }
        fields = changes.pop("fields", None)
        if fields:
            body["fields"] = {**current["fields"], **fields}
        body.update(changes)
        response = self.client.put(f"{self.base}/documents/{self.document_id}/draft", json=body)
        if response.status_code == 200:
            self.version = response.json()["version"]
        return response

    def revisions(self) -> list[dict[str, Any]]:
        return self.client.get(f"{self.base}/documents/{self.document_id}/revisions").json()


def _variants(client: TestClient, workspace_id: str, work_id: str, *platforms: str) -> dict[str, Any]:
    response = client.post(
        f"/api/workspaces/{workspace_id}/works/{work_id}/variants", json={"platforms": list(platforms)}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _by_platform(work: dict[str, Any]) -> dict[str, str]:
    return {d["platform"]: d["id"] for d in work["documents"] if d["kind"] == "variant"}


def _rich_master(client: TestClient, workspace_id: str) -> tuple[Editor, list[str]]:
    images = [upload(client, workspace_id, f"{n}.png", png_bytes(n))["id"] for n in (1, 2)]
    editor = Editor(client, workspace_id, title="春天的陶杯")
    editor.save(
        "春天的陶杯",
        doc(
            {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "釉色"}]},
            para("青色的釉面，"),
            figure(images[0], "正面"),
            {
                "type": "bulletList",
                "content": [
                    {"type": "listItem", "content": [para("容量 300ml")]},
                    {"type": "listItem", "content": [para("可进洗碗机")]},
                ],
            },
            figure(images[1], ""),
        ),
    )
    return editor, images


def test_the_catalog_says_what_each_platform_accepts(client: TestClient, workspace_id: str) -> None:
    platforms = client.get(f"/api/workspaces/{workspace_id}/platforms").json()
    assert [p["id"] for p in platforms] == [
        "xiaohongshu",
        "douyin",
        "kuaishou",
        "xianyu",
        "instagram",
        "facebook",
        "threads",
        "x",
        "linkedin",
        "tiktok",
        "youtube",
        "pinterest",
        "bluesky",
    ]
    assert {p["channel"] for p in platforms[:4]} == {"browser"} and {p["region"] for p in platforms[:4]} == {
        "cn"
    }
    assert {p["channel"] for p in platforms[4:]} == {"official"}
    assert {f["automation"] for p in platforms[4:] for f in p["formats"]} == {"api"}
    xhs = platforms[0]
    limits = (xhs["name"], xhs["title_max"], xhs["text_max"], xhs["cover_ratios"][0])
    assert limits == ("小红书", 20, 1000, "3:4")
    assert [(f["kind"], f["automation"]) for f in xhs["formats"]] == [("gallery", "auto"), ("video", "auto")]
    assert [o["key"] for o in xhs["options"]] == ["visibility", "declaration"]
    xianyu = platforms[3]
    assert xianyu["price"] is True and xianyu["formats"][0]["automation_label"] == "自动填写，由你确认后提交"
    assert platforms[2]["title_max"] is None  # 快手: the title opens the text


def test_two_versions_from_one_master_change_independently(client: TestClient, workspace_id: str) -> None:
    editor, images = _rich_master(client, workspace_id)
    work = _variants(client, workspace_id, editor.work["id"], "xiaohongshu", "douyin")
    assert [(d["kind"], d["platform"]) for d in work["documents"]] == [
        ("master", None),
        ("variant", "xiaohongshu"),
        ("variant", "douyin"),
    ]
    ids = _by_platform(work)
    xhs = Variant(client, workspace_id, ids["xiaohongshu"])
    draft = xhs.draft()
    # Pictures first, in order, then the text as plain lines; blocks separated by an empty line.
    assert draft["body"] == doc(
        figure(images[0], "正面"),
        figure(images[1], ""),
        para("釉色"),
        {"type": "paragraph"},
        para("青色的釉面，"),
        {"type": "paragraph"},
        para("• 容量 300ml"),
        para("• 可进洗碗机"),
    )
    assert draft["kind"] == "variant" and draft["platform"] == "xiaohongshu"
    assert draft["fields"] == {
        "format": "gallery",
        "tags": [],
        "video_asset_id": None,
        "visibility": "default",
        "declaration": "default",
    }
    assert draft["upstream"]["behind"] is False and draft["upstream"]["edited"] is False
    assert [r["reason"] for r in xhs.revisions()] == ["derive"]

    response = xhs.edit(title="春天就用这只陶杯", fields={"tags": ["#陶艺", "手作 ", "陶艺"]})
    assert response.status_code == 200, response.text
    assert response.json()["fields"]["tags"] == ["陶艺", "手作"]
    assert response.json()["upstream"]["edited"] is True

    douyin = Variant(client, workspace_id, ids["douyin"])
    assert douyin.draft()["title"] == "春天的陶杯"
    assert editor.draft()["title"] == "春天的陶杯"

    # Asking again skips platforms that already have a version.
    again = _variants(client, workspace_id, editor.work["id"], "douyin", "xianyu")
    assert sorted(_by_platform(again)) == ["douyin", "xianyu", "xiaohongshu"]
    assert _by_platform(again)["douyin"] == ids["douyin"]
    unknown = client.post(
        f"/api/workspaces/{workspace_id}/works/{editor.work['id']}/variants", json={"platforms": ["myspace"]}
    )
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (422, "unknown_platform")


def test_checks_follow_the_platform_rules(client: TestClient, workspace_id: str) -> None:
    editor, _ = _rich_master(client, workspace_id)
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xiaohongshu", "douyin", "xianyu"))

    xhs = Variant(client, workspace_id, ids["xiaohongshu"])
    issues = xhs.edit(title="这是一个特别特别特别特别长的小红书标题超过二十个字").json()["issues"]
    assert [(i["code"], i["level"]) for i in issues] == [("title_too_long", "error")]
    assert "超过小红书的 20 字上限" in issues[0]["message"]

    douyin = Variant(client, workspace_id, ids["douyin"])
    codes = [i["code"] for i in douyin.draft()["issues"]]
    assert codes == ["video_missing", "cover_missing"]  # 抖音 starts as a video post
    gallery = douyin.edit(fields={"format": "gallery"}).json()
    assert gallery["issues"] == []
    picture = upload(client, workspace_id, "cover.png", png_bytes(9))["id"]
    wrong = douyin.edit(fields={"format": "video", "video_asset_id": picture})
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "invalid_document"
    bad_format = douyin.edit(fields={"format": "goods"})
    assert bad_format.json()["error"]["code"] == "invalid_platform_fields"

    xianyu = Variant(client, workspace_id, ids["xianyu"])
    assert "price" in xianyu.draft()["fields"]
    assert [i["code"] for i in xianyu.draft()["issues"]] == ["price_missing"]
    assert xianyu.edit(fields={"price": "0"}).json()["error"]["code"] == "invalid_platform_fields"
    priced = xianyu.edit(fields={"price": "¥88.5"}).json()
    assert priced["fields"]["price"] == "88.5" and priced["issues"] == []
    ten = [upload(client, workspace_id, f"p{n}.png", png_bytes(100 + n))["id"] for n in range(10)]
    crowded = xianyu.edit(body=doc(*[figure(i, "") for i in ten], para("九成新"))).json()
    assert [i["code"] for i in crowded["issues"]] == ["images_too_many"]

    work = client.get(f"/api/workspaces/{workspace_id}/works/{editor.work['id']}").json()
    counts = {d["platform"]: (d["errors"], d["warnings"]) for d in work["documents"]}
    assert counts == {None: (0, 0), "xiaohongshu": (1, 0), "douyin": (0, 0), "xianyu": (1, 0)}


def test_a_master_update_is_reported_and_taken_only_on_request(client: TestClient, workspace_id: str) -> None:
    editor, images = _rich_master(client, workspace_id)
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xiaohongshu", "douyin"))
    xhs = Variant(client, workspace_id, ids["xiaohongshu"])
    xhs.edit(title="小红书标题", fields={"tags": ["陶艺"]})
    hand_written = xhs.draft()["body"]

    editor.save("春天的陶杯（新版）", doc(para("全新的介绍。"), figure(images[1], "")))
    draft = xhs.draft()
    assert draft["upstream"]["behind"] is True and draft["upstream"]["edited"] is True
    assert draft["body"] == hand_written  # nothing is taken over by itself

    compare = client.get(f"/api/workspaces/{workspace_id}/documents/{xhs.document_id}/upstream").json()
    assert compare["master_before"]["title"] == "春天的陶杯"
    assert compare["master_now"] == {
        "title": "春天的陶杯（新版）",
        "text": "全新的介绍。",
        "images": [images[1]],
        "cover_asset_id": None,
    }
    assert compare["current"]["title"] == "小红书标题"
    assert compare["proposed"]["title"] == "小红书标题"  # changed here, so kept
    assert compare["proposed"]["text"] == "全新的介绍。"

    sync = f"/api/workspaces/{workspace_id}/documents/{xhs.document_id}/sync"
    stale = client.post(sync, json={"draft_version": xhs.version - 1, "action": "update"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "draft_conflict"
    updated = client.post(sync, json={"draft_version": xhs.version, "action": "update"})
    assert updated.status_code == 200, updated.text
    result = updated.json()
    assert result["title"] == "小红书标题"
    assert result["body"] == doc(figure(images[1], ""), para("全新的介绍。"))
    assert result["fields"]["tags"] == ["陶艺"]
    assert result["upstream"]["behind"] is False and result["upstream"]["edited"] is False
    assert [r["reason"] for r in xhs.revisions()] == ["sync", "checkpoint", "derive"]
    previous = xhs.revisions()[1]
    before_update = client.get(f"/api/workspaces/{workspace_id}/revisions/{previous['id']}").json()
    assert before_update["body"] == hand_written

    # The untouched version takes the master's title too; "keep" only stops the report.
    douyin = Variant(client, workspace_id, ids["douyin"])
    compare = client.get(f"/api/workspaces/{workspace_id}/documents/{douyin.document_id}/upstream").json()
    assert compare["proposed"]["title"] == "春天的陶杯（新版）"
    kept = client.post(
        f"/api/workspaces/{workspace_id}/documents/{douyin.document_id}/sync",
        json={"draft_version": douyin.version, "action": "keep"},
    ).json()
    assert kept["title"] == "春天的陶杯" and kept["upstream"]["behind"] is False
    assert [r["reason"] for r in douyin.revisions()] == ["derive"]


def test_the_variant_list_shows_what_needs_attention(client: TestClient, workspace_id: str) -> None:
    editor, _ = _rich_master(client, workspace_id)
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xiaohongshu", "douyin"))
    Variant(client, workspace_id, ids["douyin"]).edit(fields={"format": "gallery"})
    base = f"/api/workspaces/{workspace_id}/variants"

    everything = client.get(base).json()
    assert everything["total"] == 2
    first = everything["items"][0]
    assert (first["platform"], first["work_title"], first["images"], first["format"]) == (
        "douyin",
        "春天的陶杯",
        2,
        "gallery",
    )
    assert first["excerpt"].startswith("釉色 青色的釉面")
    assert client.get(base, params={"attention": True}).json()["total"] == 0

    editor.save("春天的陶杯", doc(para("改了母稿")))
    attention = client.get(base, params={"attention": True}).json()
    assert {i["platform"] for i in attention["items"]} == {"xiaohongshu", "douyin"}
    assert all(i["behind"] for i in attention["items"])
    only = client.get(base, params={"platform": "douyin"}).json()
    assert [i["platform"] for i in only["items"]] == ["douyin"]


def test_a_version_exports_as_post_text_and_a_package(client: TestClient, workspace_id: str) -> None:
    editor, images = _rich_master(client, workspace_id)
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xianyu"))
    xianyu = Variant(client, workspace_id, ids["xianyu"])
    xianyu.edit(title="出一只陶杯", fields={"price": "88"}, cover_asset_id=images[1])
    saved = client.post(
        f"/api/workspaces/{workspace_id}/documents/{xianyu.document_id}/revisions",
        json={
            **{k: xianyu.draft()[k] for k in ("title", "body", "cover_asset_id", "fields")},
            "draft_version": xianyu.version,
        },
    ).json()
    revision = saved["revision"]["id"]
    export = f"/api/workspaces/{workspace_id}/revisions/{revision}/export"

    text = client.get(export, params={"format": "text"})
    assert "%E9%97%B2%E9%B1%BC" in text.headers["content-disposition"]  # 闲鱼, in the file name
    assert text.text == "出一只陶杯\n\n釉色\n\n青色的釉面，\n\n• 容量 300ml\n• 可进洗碗机\n\n售价：¥88\n"

    package = client.get(export, params={"format": "package"})
    assert package.status_code == 200
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        assert sorted(archive.namelist()) == ["图片/01.png", "图片/02.png", "封面.png", "文案.txt"]
        assert archive.read("图片/01.png") == png_bytes(1)
        assert archive.read("封面.png") == png_bytes(2)


def test_deleting_a_version_frees_its_pictures_and_keeps_the_master(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    editor = Editor(client, workspace_id, title="单图")
    only = upload(client, workspace_id, "only.png", png_bytes(7))["id"]
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xiaohongshu"))
    xhs = Variant(client, workspace_id, ids["xiaohongshu"])
    xhs.edit(body=doc(figure(only, ""), para("一张图")))
    assets = f"/api/workspaces/{workspace_id}/assets/{only}"
    assert client.delete(assets).status_code == 409  # still used by the version (rule R7)

    master = client.delete(f"/api/workspaces/{workspace_id}/documents/{editor.document_id}")
    assert (master.status_code, master.json()["error"]["code"]) == (409, "not_a_variant")
    add_member(app, workspace_id, "viewer@example.test", "viewer")
    login_as(client, "viewer@example.test")
    assert client.delete(f"/api/workspaces/{workspace_id}/documents/{xhs.document_id}").status_code == 403
    create = f"/api/workspaces/{workspace_id}/works/{editor.work['id']}/variants"
    assert client.post(create, json={"platforms": ["douyin"]}).status_code == 403


def test_an_owner_deletes_a_version(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id, title="单图")
    only = upload(client, workspace_id, "only.png", png_bytes(7))["id"]
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xiaohongshu"))
    xhs = Variant(client, workspace_id, ids["xiaohongshu"])
    xhs.edit(body=doc(figure(only, ""), para("一张图")))
    assert client.delete(f"/api/workspaces/{workspace_id}/documents/{xhs.document_id}").status_code == 204
    work = client.get(f"/api/workspaces/{workspace_id}/works/{editor.work['id']}").json()
    assert [d["kind"] for d in work["documents"]] == ["master"]
    assert client.delete(f"/api/workspaces/{workspace_id}/assets/{only}").status_code == 204
