"""Importing the previous desktop app's data folder (``thingprism import-legacy``)."""

import fcntl
import hashlib
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism import cli
from thingprism.modules.legacy import reader
from thingprism.modules.legacy import service as legacy
from thingprism.modules.legacy.schemas import ImportReport
from thingprism.modules.workspace.service import acting_context

from .conftest import png_bytes

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
AVIF = b"\x00\x00\x00\x1cftypavif" + b"\x00" * 64


class OldApp:
    """A data folder as the old app left it: ``studio.sqlite3`` plus ``media/``."""

    photo = second = clip = gone = avif = xhs = dy = ""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "media").mkdir(parents=True)
        self.db = sqlite3.connect(root / "studio.sqlite3")
        self.db.execute(
            "CREATE TABLE records (kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,"
            " PRIMARY KEY(kind,id))"
        )
        self.db.execute(
            "CREATE TABLE requests (id TEXT PRIMARY KEY, signature TEXT NOT NULL, job_ids TEXT NOT NULL)"
        )

    def put(self, kind: str, **data: Any) -> str:
        data.setdefault("id", uuid.uuid4().hex)
        self.db.execute(
            "INSERT INTO records VALUES (?,?,?)", (kind, data["id"], json.dumps(data, ensure_ascii=False))
        )
        self.db.commit()
        return data["id"]

    def asset(self, name: str, content: bytes | None) -> str:
        asset_id = self.put("assets", name=name, type="image", createdAt="2026-03-01T08:00:00.000Z")
        if content is not None:
            (self.root / "media" / (asset_id + Path(name).suffix.lower())).write_bytes(content)
        return asset_id

    def job(self, status: str, **extra: Any) -> str:
        data = {
            "title": "春日樱花",
            "body": "湖边的樱花开了",
            "type": "gallery",
            "platform": "xiaohongshu",
            "accountId": self.xhs,
            "accountName": "旧版小红书号",
            "assetIds": [self.photo],
            "status": status,
            "message": "",
            "attempts": 1,
            "submissionPhase": "ready",
            "batchId": "batch-1",
            "createdAt": "2026-03-02T08:00:00.000Z",
            "updatedAt": "2026-03-02T09:00:00.000Z",
            "scheduledAt": "",
            **extra,
        }
        return self.put("jobs", **data)

    def digest(self) -> str:
        files = sorted(p for p in self.root.rglob("*") if p.is_file())
        return hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()


@pytest.fixture
def old(tmp_path: Path) -> OldApp:
    app = OldApp(tmp_path / "ContentStudio")
    app.photo = app.asset("樱花.PNG", png_bytes(101))
    app.second = app.asset("湖面.png", png_bytes(102))
    app.clip = app.asset("vlog.mp4", MP4)
    app.gone = app.asset("丢失.jpg", None)
    app.avif = app.asset("新格式.avif", AVIF)
    app.xhs = app.put("accounts", platform="xiaohongshu", name="旧版小红书号", status="ready")
    app.dy = app.put("accounts", platform="douyin", name="旧版抖音号", status="connecting")
    app.put("accounts", platform="weibo", name="不支持的平台")
    app.put(
        "drafts",
        type="gallery",
        title="樱花图集",
        body="第一段\n\n第二段",
        coverId=app.second,
        assetIds=[app.photo, app.second, app.gone],
        accountIds=[app.xhs],
        visibility="default",
        platformOverrides={"xiaohongshu": {"title": "小红书专用标题", "body": "第一行\n\n第三行"}},
        createdAt="2026-03-01T08:00:00.000Z",
        updatedAt="2026-03-01T08:00:00.000Z",
    )
    app.put(
        "drafts",
        type="video",
        title="周末 vlog",
        body="看看这周去了哪儿",
        assetIds=[app.clip],
        accountIds=[app.dy],
        visibility="private",
        allowDownload="disallow",
        platformOverrides={},
    )
    app.job("succeeded", completedBy="platform", message="发布成功")
    app.job("succeeded", completedBy="user", submissionPhase="confirmed", message="已手动确认发布")
    app.job("failed", message="上传失败")
    app.job("queued", attempts=0, batchId="batch-2")
    app.job("scheduled", attempts=0, scheduledAt="2027-01-01T00:00:00.000Z", batchId="batch-2")
    # The old app was closed mid-run and never got to repair this one.
    app.job("running", submissionPhase="submitting", batchId="batch-3")
    app.job(
        "awaiting_confirmation",
        title="周末 vlog",
        platform="douyin",
        accountId=app.dy,
        accountName="旧版抖音号",
        type="video",
        assetIds=[app.clip],
        submissionPhase="manual",
        message="已填好，请在平台点发布",
    )
    # What must stay behind: logins, AI conversations, model keys.
    profile = app.root / "browser-profiles" / app.xhs
    profile.mkdir(parents=True)
    (profile / "Cookies").write_text("SECRET-COOKIE")
    chats = sqlite3.connect(app.root / "assistant.sqlite3")
    chats.execute("CREATE TABLE chats (id TEXT)")
    chats.executemany("INSERT INTO chats VALUES (?)", [("a",), ("b",)])
    chats.commit()
    chats.close()
    models = sqlite3.connect(app.root / "ai-models.sqlite3")
    models.execute("CREATE TABLE models (id TEXT, api_key TEXT)")
    models.execute("INSERT INTO models VALUES ('m', 'sk-legacy-key')")
    models.commit()
    models.close()
    app.db.close()
    return app


def _import(app: FastAPI, root: Path, *, dry_run: bool = False) -> ImportReport:
    data = reader.read(root)
    with app.state.session_factory() as session:
        ctx = acting_context(session)
        report = legacy.run(
            session, ctx, app.state.blob_store, data, embedded=False, dry_run=dry_run, commit=session.commit
        )
        session.commit()
    return report


def _counts(report: ImportReport) -> dict[str, tuple[int, int, int, int]]:
    return {k: (r.found, r.imported, r.already, r.skipped) for k, r in report.kinds.items()}


def test_everything_is_imported_once_and_nothing_is_published(
    app: FastAPI, client: TestClient, workspace_id: str, old: OldApp
) -> None:
    before = old.digest()
    base = f"/api/workspaces/{workspace_id}"

    preview = _import(app, old.root, dry_run=True)
    assert _counts(preview) == {
        "assets": (5, 3, 0, 2),
        "accounts": (3, 2, 0, 1),
        "drafts": (2, 2, 0, 0),
        "jobs": (7, 7, 0, 0),
    }
    assert client.get(f"{base}/works").json()["total"] == 0

    report = _import(app, old.root)
    assert _counts(report) == _counts(preview)
    assert report.left_behind == {
        "账号登录状态（浏览器资料）": 1,
        "AI 对话": 2,
        "AI 模型设置（含 API Key）": 1,
    }
    notes = "\n".join(report.notes)
    assert "素材文件已经不在旧版的 media 文件夹里：1 项（「丢失.jpg」）" in notes
    assert "素材格式不支持（例如 AVIF、HEIC 图片）：1 项（「新格式.avif」）" in notes
    assert "账号的平台不认识：1 项（「不支持的平台」）" in notes
    assert old.digest() == before, "the old folder must not change"

    assets = {a["name"]: a for a in client.get(f"{base}/assets").json()["items"]}
    assert sorted(assets) == ["vlog.mp4", "樱花.PNG", "湖面.png"]
    assert (assets["vlog.mp4"]["kind"], assets["樱花.PNG"]["kind"]) == ("video", "image")

    accounts = {a["name"]: a for a in client.get(f"{base}/accounts").json()}
    assert sorted(accounts) == ["旧版小红书号", "旧版抖音号"]
    assert all(a["status"] == "logged_out" and "重新登录" in a["notes"] for a in accounts.values())

    works = {w["title"]: w for w in client.get(f"{base}/works").json()["items"]}
    assert sorted(works) == ["周末 vlog", "樱花图集"]
    gallery = client.get(f"{base}/works/{works['樱花图集']['id']}").json()
    master = next(d for d in gallery["documents"] if d["kind"] == "master")
    draft = client.get(f"{base}/documents/{master['id']}/draft").json()
    figures = [n["attrs"]["assetId"] for n in draft["body"]["content"] if n["type"] == "figure"]
    assert figures == [assets["樱花.PNG"]["id"], assets["湖面.png"]["id"]]
    assert draft["cover_asset_id"] == assets["湖面.png"]["id"]
    revisions = client.get(f"{base}/documents/{master['id']}/revisions").json()
    assert [r["reason"] for r in revisions] == ["import"]
    [xhs] = [d for d in gallery["documents"] if d["kind"] == "variant"]
    xhs_draft = client.get(f"{base}/documents/{xhs['id']}/draft").json()
    assert (xhs["platform"], xhs_draft["title"], xhs_draft["fields"]["format"]) == (
        "xiaohongshu",
        "小红书专用标题",
        "gallery",
    )
    texts = [
        n.get("content", [{}])[0].get("text", "")
        for n in xhs_draft["body"]["content"]
        if n["type"] == "paragraph"
    ]
    assert texts == ["第一行", "", "第三行"]

    vlog = client.get(f"{base}/works/{works['周末 vlog']['id']}").json()
    [douyin] = [d for d in vlog["documents"] if d["kind"] == "variant"]
    fields = client.get(f"{base}/documents/{douyin['id']}/draft").json()["fields"]
    assert (fields["format"], fields["video_asset_id"], fields["visibility"], fields["allow_download"]) == (
        "video",
        assets["vlog.mp4"]["id"],
        "private",
        "disallow",
    )

    jobs = client.get(f"{base}/publish/jobs", params={"view": "all", "limit": 50}).json()["items"]
    by_status: dict[str, list[dict[str, Any]]] = {}
    for job in jobs:
        by_status.setdefault(job["status"], []).append(job)
    assert {s: len(j) for s, j in by_status.items()} == {
        "succeeded": 2,
        "failed": 1,
        "cancelled": 2,
        "awaiting_confirmation": 2,
    }, "nothing is queued, scheduled or running"
    assert sorted(j["completed_by"] for j in by_status["succeeded"]) == ["platform", "user"]
    assert all("没有继续发布" in j["message"] for j in by_status["cancelled"])
    assert all(j["account_id"] for j in jobs)
    # Old jobs do not name their draft, so none is tied to a work by its title (docs/product-blueprint.md §4),
    # even when a draft of the same title was imported.
    assert "周末 vlog" in works and all(j["work_id"] is None for j in jobs)

    # The post the old app left unchecked is resolved like any other: a person records the result.
    [unchecked] = [j for j in by_status["awaiting_confirmation"] if j["platform"] == "douyin"]
    dy = accounts["旧版抖音号"]["id"]
    assert client.delete(f"{base}/accounts/{dy}").status_code == 409, "an unchecked post keeps its account"
    confirmed = client.post(f"{base}/publish/jobs/{unchecked['id']}/confirm", json={"published": True})
    assert confirmed.status_code == 200, confirmed.text
    assert (confirmed.json()["status"], confirmed.json()["completed_by"]) == ("succeeded", "user")

    # Running it again brings in nothing new, even after an imported account was deleted here.
    assert client.delete(f"{base}/accounts/{dy}").status_code == 204
    again = _import(app, old.root)
    assert _counts(again) == {
        "assets": (5, 0, 3, 2),
        "accounts": (3, 0, 2, 1),
        "drafts": (2, 0, 2, 0),
        "jobs": (7, 0, 7, 0),
    }
    assert client.get(f"{base}/works").json()["total"] == 2
    assert [a["name"] for a in client.get(f"{base}/accounts").json()] == ["旧版小红书号"]
    actions = [e["action"] for e in client.get(f"{base}/audit").json()["items"]]
    assert actions.count("legacy.imported") == 2


def test_the_command_reads_the_folder_and_reports(
    app: FastAPI,
    workspace_id: str,
    old: OldApp,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = app.state.settings
    monkeypatch.setenv("THINGPRISM_DATA_DIR", str(settings.data_dir))
    monkeypatch.setenv("THINGPRISM_DATABASE_URL", settings.resolved_database_url)
    monkeypatch.setenv("THINGPRISM_EMBEDDED_RUNNER", "false")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(old.root))

    cli.main(["import-legacy", "--dry-run"])
    out = capsys.readouterr().out
    assert f"旧版数据：{old.root.resolve()}" in out
    assert "预演（没有写入任何数据）" in out
    assert "素材：共 5，将导入 3，跳过 2" in out
    assert "AI 模型设置（含 API Key） 1 项" in out

    # The lock file stays after the old app exits; only a held lock means it is still open.
    lock = old.root / ".server.lock"
    lock.touch()
    assert not reader.read(old.root).running
    with lock.open("a+b") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cli.main(["import-legacy", "--dry-run"])
        assert "旧版工作台还开着" in capsys.readouterr().out

    with pytest.raises(SystemExit, match="没有找到旧版的数据文件"):
        cli.main(["import-legacy", str(old.root / "media")])
    with pytest.raises(SystemExit, match="不是这个工作区的成员"):
        cli.main(["import-legacy", "--as", "nobody@example.com"])
