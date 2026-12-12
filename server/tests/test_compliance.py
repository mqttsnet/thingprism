"""Compliance before publishing: wording, contacts, ads and AI-generated content, the 含 AI 生成内容
label of a work, and the confirmations a member gives before a post is queued."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.platforms import service as platforms

from .conftest import add_member, login_as
from .test_content import Editor, doc, para
from .test_publishing import Desk, login_owner
from .test_variants import Variant, _by_platform, _variants


@pytest.fixture
def desk(app: FastAPI, client: TestClient, workspace_id: str) -> Desk:
    return Desk(app, client, workspace_id)


def _codes(platform: str, text: str, *, title: str = "", ai: bool = False, **fields: Any) -> list[str]:
    post = platforms.Post(
        title=title,
        text=text,
        images=1,
        cover=True,
        fields={**platforms.default_fields(platform), "video_asset_id": "x", **fields},
        ai=ai,
    )
    return [i.code for i in platforms.check(platform, post) if i.code not in ("cover_missing",)]


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("全网最低价，史上最好用的杯子", True),
        ("这是行业第一的釉色", True),
        ("顶级手艺，国家级非遗", True),
        ("第一次做陶杯，最后一步是上釉", False),
        ("最好先洗一遍再用", False),
    ],
)
def test_absolute_wording(text: str, flagged: bool) -> None:
    assert ("absolute_wording" in _codes("xiaohongshu", text)) is flagged


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("想要的加我微信", True),
        ("微信：tao_cup2026", True),
        ("电话 13812345678", True),
        ("QQ 123456789", True),
        ("邮箱 cup@example.com", True),
        ("釉色是 2026 年的新配方，300ml", False),
        ("订单号 202612120001234 已发货", False),
    ],
)
def test_contacts_off_the_platform(text: str, flagged: bool) -> None:
    assert ("outside_contact" in _codes("douyin", text)) is flagged


def test_contacts_are_a_mainland_rule() -> None:
    assert "outside_contact" not in _codes("bluesky", "Mail me: cup@example.com")


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("优惠码 TAO10，点击链接下单", True),
        ("广告｜优惠码 TAO10，点击链接下单", False),
        ("和品牌合作推广：领券立减 20", False),
        ("今天上釉，明天出窑", False),
    ],
)
def test_promotion_without_an_ad_label(text: str, flagged: bool) -> None:
    assert ("ad_unlabelled" in _codes("xiaohongshu", text)) is flagged


def test_selling_on_xianyu_is_not_an_ad() -> None:
    assert "ad_unlabelled" not in _codes("xianyu", "九成新，拍下包邮", price="88")


def test_ai_content_is_declared_with_the_platform_option_or_in_the_text() -> None:
    # 小红书 and 抖音 offer 内容由 AI 生成: only that choice clears the error.
    assert "ai_undeclared" in _codes("xiaohongshu", "釉色", ai=True)
    assert "ai_undeclared" in _codes("xiaohongshu", "釉色", ai=True, declaration="original")
    assert "ai_undeclared" not in _codes("xiaohongshu", "釉色", ai=True, declaration="ai")
    assert "ai_undeclared" in _codes("douyin", "本内容由 AI 辅助生成", ai=True)
    # 快手 has no such option here: the text says it.
    [issue] = [
        i
        for i in platforms.check(
            "kuaishou",
            platforms.Post(
                title="", text="釉色", images=0, cover=True, fields={"video_asset_id": "x"}, ai=True
            ),
        )
        if i.code == "ai_undeclared"
    ]
    assert issue.level == "error" and "内容由 AI 辅助生成" in issue.message
    assert "ai_undeclared" not in _codes("kuaishou", "釉色。内容由 AI 辅助生成", ai=True)
    # Abroad it is a warning to confirm, except where the API takes a declaration (YouTube).
    [abroad] = [
        i
        for i in platforms.check(
            "x", platforms.Post(title="", text="Glaze", images=0, cover=False, fields={"tags": []}, ai=True)
        )
        if i.code == "ai_undeclared"
    ]
    assert abroad.level == "warning" and abroad.confirm
    assert "ai_undeclared" in _codes("youtube", "Glaze", ai=True)
    assert "ai_undeclared" not in _codes("youtube", "Glaze", ai=True, declaration="ai")
    assert "ai_undeclared" not in _codes("xiaohongshu", "釉色", ai=False)


def test_the_declaration_choices_follow_the_platform(client: TestClient, workspace_id: str) -> None:
    catalog = {p["id"]: p for p in client.get(f"/api/workspaces/{workspace_id}/platforms").json()}

    def choices(platform: str) -> list[str]:
        option = next(o for o in catalog[platform]["options"] if o["key"] == "declaration")
        return [c["value"] for c in option["choices"]]

    assert choices("xiaohongshu") == ["default", "original", "ai"]
    assert choices("youtube") == ["default", "ai"]
    assert (
        catalog["xiaohongshu"]["semi_recommended"]
        and "第三方工具" in catalog["xiaohongshu"]["automation_note"]
    )
    assert catalog["youtube"]["automation_note"] == "" and not catalog["youtube"]["semi_recommended"]


def test_accepting_an_ai_suggestion_labels_the_work(client: TestClient, workspace_id: str) -> None:
    editor = Editor(client, workspace_id, title="陶杯")
    editor.save("陶杯", doc(para("青色的釉面。")))
    assert (
        client.get(f"/api/workspaces/{workspace_id}/works/{editor.work['id']}").json()["ai_generated"]
        is False
    )
    editor.save("陶杯", doc(para("润色过的釉面。")), reason="ai_accept")
    work = client.get(f"/api/workspaces/{workspace_id}/works/{editor.work['id']}").json()
    assert work["ai_generated"] is True
    listed = client.get(f"/api/workspaces/{workspace_id}/works").json()["items"]
    assert next(w for w in listed if w["id"] == editor.work["id"])["ai_generated"] is True

    # A platform version made now starts declared, and its checks know the work.
    ids = _by_platform(_variants(client, workspace_id, editor.work["id"], "xiaohongshu", "kuaishou"))
    xhs = Variant(client, workspace_id, ids["xiaohongshu"])
    assert xhs.draft()["fields"]["declaration"] == "ai" and xhs.draft()["ai_generated"] is True
    assert "ai_undeclared" not in [i["code"] for i in xhs.draft()["issues"]]
    undeclared = xhs.edit(fields={"declaration": "default"}).json()
    [ai] = [i for i in undeclared["issues"] if i["code"] == "ai_undeclared"]
    assert ai["level"] == "error" and ai["field"] == "declaration"
    kuaishou = Variant(client, workspace_id, ids["kuaishou"])
    assert "ai_undeclared" in [i["code"] for i in kuaishou.draft()["issues"]]


def test_only_an_admin_clears_the_label_and_it_is_audited(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    editor = Editor(client, workspace_id, title="陶杯")
    editor.save("陶杯", doc(para("润色过的釉面。")), reason="ai_accept")
    work_id = editor.work["id"]
    clear = f"/api/workspaces/{workspace_id}/works/{work_id}/ai-label/clear"

    add_member(app, workspace_id, "writer@example.com", "editor")
    login_as(client, "writer@example.com")
    refused = client.post(clear)
    assert refused.status_code == 403
    login_owner(client)

    cleared = client.post(clear)
    assert cleared.status_code == 200 and cleared.json()["ai_generated"] is False
    events = client.get(f"/api/workspaces/{workspace_id}/audit", params={"limit": 20}).json()["items"]
    [event] = [e for e in events if e["action"] == "content.ai_label_cleared"]
    assert event["target_id"] == work_id and event["action_label"] == "去掉 AI 生成内容标记"

    # A later accepted suggestion labels it again.
    editor.save("陶杯", doc(para("再润色一次。")), reason="ai_accept")
    assert client.get(f"/api/workspaces/{workspace_id}/works/{work_id}").json()["ai_generated"] is True


def test_warnings_are_confirmed_before_anything_is_queued(app: FastAPI, desk: Desk) -> None:
    a, b = desk.account("主号"), desk.account("小号")
    desk.variant.edit(body=desk.variant.draft()["body"], title="全网最低价的陶杯")
    items = [{"variant_id": desk.variant.document_id, "account_ids": [a["id"], b["id"]]}]

    checked = desk.client.post(f"{desk.base}/publish/check", json={"items": items})
    assert checked.status_code == 200, checked.text
    codes = [c["code"] for c in checked.json()["confirmations"]]
    assert codes == ["absolute_wording", "same_content_accounts"]

    refused = desk.publish(a["id"], b["id"], key="confirm-0001", confirmed=["same_content_accounts"])
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "needs_confirmation"
    assert [c["code"] for c in error["details"]["confirmations"]] == ["absolute_wording"]
    assert desk.client.get(f"{desk.base}/publish/jobs").json()["total"] == 0

    queued = desk.publish(
        a["id"], b["id"], key="confirm-0001", confirmed=["absolute_wording", "same_content_accounts"]
    )
    assert queued.status_code == 201, queued.text
    assert len(queued.json()["jobs"]) == 2
    events = desk.client.get(f"{desk.base}/audit", params={"limit": 5}).json()["items"]
    enqueued = next(e for e in events if e["action"] == "publish.enqueued")
    assert enqueued["details"]["confirmed"] == ["absolute_wording", "same_content_accounts"]

    # One account needs no confirmation for sharing the post.
    alone = desk.client.post(
        f"{desk.base}/publish/check",
        json={"items": [{"variant_id": desk.variant.document_id, "account_ids": [a["id"]]}]},
    )
    assert [c["code"] for c in alone.json()["confirmations"]] == ["absolute_wording"]


def test_undeclared_ai_content_is_not_published(desk: Desk) -> None:
    a = desk.account("主号")
    master = desk.client.get(f"{desk.base}/works/{desk.work_id}").json()["master_document_id"]
    saved = desk.client.post(
        f"{desk.base}/documents/{master}/revisions",
        json={"title": "手作陶杯", "body": doc(para("润色过的釉面。")), "reason": "ai_accept"},
    )
    assert saved.status_code == 200, saved.text
    refused = desk.publish(a["id"])
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "variant_has_errors"
    assert "内容由 AI 生成" in refused.json()["error"]["details"]["issues"][0]
    desk.variant.edit(fields={"declaration": "ai"})
    assert desk.publish(a["id"]).status_code == 201
