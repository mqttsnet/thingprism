"""平台数据 (post metrics): every value carries its source; official pulls follow a schedule;
imports write once and attach a row only to a single, certain job; workspaces and roles hold.

Official APIs are the stand-ins in tools/mock-platforms (see test_official.py). Nothing here reads a
real platform, and nothing reads platform pages.
"""

import io
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from thingprism.core.db import utcnow
from thingprism.integrations import official
from thingprism.modules.agent.templates import TEMPLATES
from thingprism.modules.metrics import service as metrics
from thingprism.modules.metrics.models import PostMetric
from thingprism.modules.workspace.models import Membership, Workspace
from thingprism.modules.workspace.schemas import Role

from .conftest import add_member, login_as, upload, use_csrf
from .fakes import FakeModel, Reply
from .test_agent import _provider, _start, _step, _tool_messages, _wait, model  # noqa: F401 (fixture)
from .test_mcp import Client, _token
from .test_official import APP, ORIGINS, _code, apis, mock, transport  # noqa: F401 (fixture)
from .test_official import Desk as Overseas
from .test_publishing import Desk as Studio
from .test_publishing import login_owner

CLIP = b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 2048


@pytest.fixture
def studio(app: FastAPI, client: TestClient, workspace_id: str) -> Studio:
    """A workspace with a runner and 小红书 accounts (browser publishing)."""
    return Studio(app, client, workspace_id)


@pytest.fixture
def overseas(app: FastAPI, client: TestClient, workspace_id: str, apis: Any) -> Overseas:  # noqa: F811
    use_csrf(client)
    return Overseas(app, client, workspace_id, apis)


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _published(studio: Studio, receipts: dict[str, str | None]) -> dict[str, str]:
    """Publish the 小红书 version on these accounts (name → receipt link); job id by account name."""
    accounts = {name: studio.account(name)["id"] for name in receipts}
    jobs = studio.publish(*accounts.values()).json()["jobs"]
    out = {}
    for _ in jobs:
        task = studio.runner.next()
        assert task is not None
        job = next(j for j in jobs if j["id"] == task["job_id"])
        name = job["account_name"]
        studio.runner.report(task, "succeeded", message="发布成功", receipt_url=receipts[name])
        out[name] = job["id"]
    return out


def _metrics(client: TestClient, base: str, job_id: str) -> dict[str, Any]:
    response = client.get(f"{base}/publish/jobs/{job_id}/metrics")
    assert response.status_code == 200, response.text
    return response.json()


def _latest(client: TestClient, base: str, job_id: str) -> dict[str, tuple[int, str]]:
    return {p["metric"]: (p["value"], p["source"]) for p in _metrics(client, base, job_id)["latest"]}


def _import(client: TestClient, base: str, *rows: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    body = {"rows": [{"line": i + 1, **r} for i, r in enumerate(rows)], "dry_run": dry_run}
    response = client.post(f"{base}/metrics/import", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _rows(app: FastAPI) -> int:
    with app.state.session_factory() as session:
        return session.scalar(select(func.count()).select_from(PostMetric)) or 0


def _bluesky(o: Overseas) -> tuple[str, dict[str, Any]]:
    """Connect a Bluesky account and publish one post on it; returns (account id, job)."""
    account_id = o.account("bluesky", "樱花 Bluesky")
    connected = o.client.post(
        f"{o.base}/accounts/{account_id}/connect/password",
        json={"identifier": "@sakura.bsky.social", "password": "abcd-efgh-ijkl-mnop"},
    )
    assert connected.status_code == 200, connected.text
    job = o.wait(o.publish(o.variant(o.work(o.pictures[0]), "bluesky"), account_id))
    assert job["status"] == "succeeded", job["message"]
    return account_id, job


# ---------------------------------------------------------------- connectors


def test_youtube_and_bluesky_read_metrics_and_other_platforms_are_not_connected() -> None:
    files: dict[str, bytes] = {}
    stand_in = mock.OfficialApis(lambda url: files[url.rsplit("/", 1)[-1]])

    sky = official.connector("bluesky", transport=transport(stand_in), base=ORIGINS["bluesky"])
    grant = sky.login("sakura.bsky.social", "abcd-efgh-ijkl-mnop")
    cred = official.Credential(tokens=grant.tokens, uid=grant.uid, name=grant.name, extra=grant.extra)
    post = official.Post(format="gallery", title="", text="京都的樱花", tags=[], images=[])
    first = sky.publish(None, cred, post, lambda: None).post_id
    second = sky.publish(None, cred, post, lambda: None).post_id
    stand_in.set_stats(
        "bluesky",
        {"likeCount": 12, "replyCount": 3, "repostCount": 4, "quoteCount": 1, "bookmarkCount": 2},
        first,
    )
    # The public AppView needs no token; reposts and quotes are shares, there are no view counts.
    read = sky.metrics(None, None, [first, second, "at://did:plc:gone/app.bsky.feed.post/x", "not-a-uri"])
    assert read == {
        first: {"views": None, "likes": 12, "comments": 3, "shares": 5, "saves": 2},
        second: {"views": None, "likes": 0, "comments": 0, "shares": 0, "saves": 0},
    }
    assert sky.metrics_read == ("likes", "comments", "shares", "saves") and not sky.metrics_need_auth

    tube = official.connector("youtube", transport=transport(stand_in), base=ORIGINS["youtube"])
    app = official.App(**APP)
    verifier, challenge = official.pkce_pair()
    redirect = "https://thingprism.example/api/channels/callback"
    code = _code(stand_in, tube.authorize_url(app, redirect, "state-1", challenge))
    grant = tube.exchange(app, code, redirect, verifier)
    cred = official.Credential(tokens=grant.tokens, uid=grant.uid, name=grant.name)
    clip = official.Media("clip.mp4", "video/mp4", len(CLIP), lambda: io.BytesIO(CLIP))
    video = official.Post(format="video", title="樱花", text="", tags=[], images=[], video=clip)
    vid = tube.publish(app, cred, video, lambda: None).post_id
    # A hidden like count is absent: unknown, not zero. Counts arrive as strings.
    stand_in.set_stats("youtube", {"viewCount": "1500", "likeCount": None, "commentCount": "4"})
    assert tube.metrics(app, cred, [vid, "vid-unknown"]) == {
        vid: {"views": 1500, "likes": None, "comments": 4, "shares": None, "saves": None}
    }
    with pytest.raises(official.AuthExpired):
        tube.metrics(app, None, [vid])

    x = official.connector("x", transport=transport(stand_in), base=ORIGINS["x"])
    assert x.metrics_read == ()
    with pytest.raises(official.NotConnected):
        x.metrics(app, cred, ["1"])


# ---------------------------------------------------------------- official pulls


def test_official_posts_are_read_1h_24h_72h_7d_and_30d_after_publishing(
    app: FastAPI, overseas: Overseas
) -> None:
    o = overseas
    _, job = _bluesky(o)
    published = _time(job["finished_at"])
    start = _metrics(o.client, o.base, job["id"])
    # The job keeps the post's ID; the platform's numbers are not there yet, and nothing is made up.
    assert start["post_id"].startswith("at://") and start["latest"] == []
    assert start["reads"] == ["likes", "comments", "shares", "saves"] and start["can_refresh"] is True
    assert _time(start["next_pull_at"]) == published + timedelta(hours=1)

    o.apis.set_stats("bluesky", {"likeCount": 12, "replyCount": 3, "repostCount": 4, "quoteCount": 1})
    publisher = app.state.official_publisher
    assert publisher.pull_metrics(published + timedelta(minutes=30)) == 0  # not due yet
    assert publisher.pull_metrics(published + timedelta(hours=1, seconds=1)) == 4
    after = _metrics(o.client, o.base, job["id"])
    assert _latest(o.client, o.base, job["id"]) == {
        "likes": (12, "official"),
        "comments": (3, "official"),
        "shares": (5, "official"),
        "saves": (0, "official"),
    }
    assert _time(after["next_pull_at"]) == published + timedelta(hours=24)

    # Missed checkpoints (24h, 72h, 7d) become one read.
    o.apis.set_stats("bluesky", {"likeCount": 30})
    reads = o.apis.state()["stats_reads"]["bluesky"]
    assert publisher.pull_metrics(published + timedelta(days=8)) == 4
    assert o.apis.state()["stats_reads"]["bluesky"] == reads + 1
    assert _time(_metrics(o.client, o.base, job["id"])["next_pull_at"]) == published + timedelta(days=30)

    # The platform is down: try again in 15 minutes, keep the last values.
    o.apis.set_mode("bluesky", "down")
    late = published + timedelta(days=30, minutes=1)
    assert publisher.pull_metrics(late) == 0
    failed = _metrics(o.client, o.base, job["id"])
    assert _time(failed["next_pull_at"]) == late + timedelta(minutes=15) and "Bluesky" in failed["last_error"]
    assert _latest(o.client, o.base, job["id"])["likes"] == (30, "official")

    o.apis.set_mode("bluesky", "normal")
    assert publisher.pull_metrics(late + timedelta(minutes=16)) == 4
    done = _metrics(o.client, o.base, job["id"])
    assert done["next_pull_at"] is None and done["last_error"] is None  # 30 days: no more reads
    assert publisher.pull_metrics(late + timedelta(days=60)) == 0
    history = done["history"]
    assert len(history) == 12 and {h["source"] for h in history} == {"official"}
    assert all(h["actor_name"] is None for h in history)


def test_pulls_are_claimed_once(app: FastAPI, overseas: Overseas) -> None:
    """Two server processes looking at the schedule at the same time take each pull once."""
    _, job = _bluesky(overseas)
    due = _time(job["finished_at"]) + timedelta(hours=2)
    with app.state.session_factory.begin() as session:
        first = metrics.claim_pulls(session, due)
        second = metrics.claim_pulls(session, due)
    assert [t.job_id for t in first] == [uuid.UUID(job["id"])] and second == []
    # The claim lasts 10 minutes; a pull that never reported back is handed out again after it.
    with app.state.session_factory.begin() as session:
        assert len(metrics.claim_pulls(session, due + timedelta(minutes=11))) == 1


def test_youtube_reads_need_the_accounts_authorization(app: FastAPI, overseas: Overseas) -> None:
    o = overseas
    o.register("youtube")
    account_id = o.connect("youtube", "樱花频道")
    clip = upload(o.client, o.workspace_id, "clip.mp4", CLIP)
    variant = o.variant(o.work(), "youtube", format="video", video_asset_id=clip["id"])
    job = o.wait(o.publish(variant, account_id))
    assert job["status"] == "succeeded", job["message"]
    base = o.base

    o.apis.set_stats("youtube", {"viewCount": "1500", "likeCount": "40", "commentCount": "4"})
    refreshed = o.client.post(f"{base}/publish/jobs/{job['id']}/metrics/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert {p["metric"]: p["value"] for p in refreshed.json()["latest"]} == {
        "views": 1500,
        "likes": 40,
        "comments": 4,
    }
    assert refreshed.json()["reads"] == ["views", "likes", "comments"]  # shares and saves: 未接入
    # 「从平台更新」 asks the platform at most every 5 minutes.
    again = o.client.post(f"{base}/publish/jobs/{job['id']}/metrics/refresh")
    assert again.status_code == 409 and again.json()["error"]["code"] == "metrics_refreshed_recently"

    # The authorization was revoked: the read fails, says why, and waits for the next checkpoint.
    o.apis.set_mode("youtube", "revoked")
    published = _time(job["finished_at"])
    assert app.state.official_publisher.pull_metrics(published + timedelta(hours=1, seconds=1)) == 0
    state = _metrics(o.client, base, job["id"])
    assert "授权" in state["last_error"] and _time(state["next_pull_at"]) == published + timedelta(hours=24)
    assert _latest(o.client, base, job["id"])["views"] == (1500, "official")


def test_refresh_only_where_the_platform_is_connected(app: FastAPI, studio: Studio) -> None:
    jobs = _published(studio, {"主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678"})
    refused = studio.client.post(f"{studio.base}/publish/jobs/{jobs['主号']}/metrics/refresh")
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "metrics_not_connected"
    view = _metrics(studio.client, studio.base, jobs["主号"])
    assert view["reads"] == [] and view["can_refresh"] is False and view["next_pull_at"] is None


# ---------------------------------------------------------------- manual entry


def test_typed_in_values_are_labelled_and_the_newest_observation_wins(app: FastAPI, studio: Studio) -> None:
    jobs = _published(studio, {"主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678"})
    url = f"{studio.base}/publish/jobs/{jobs['主号']}/metrics"
    entered = studio.client.post(url, json={"values": {"views": 100, "likes": 5}})
    assert entered.status_code == 200, entered.text
    assert _latest(studio.client, studio.base, jobs["主号"]) == {
        "views": (100, "manual"),
        "likes": (5, "manual"),
    }
    assert {h["actor_name"] for h in entered.json()["history"]} == {"Owner"}

    _import(studio.client, studio.base, {"job_id": jobs["主号"], "values": {"views": 120}})
    assert _latest(studio.client, studio.base, jobs["主号"])["views"] == (120, "import")
    # An older observation typed in later does not replace the newer one.
    yesterday = (utcnow() - timedelta(days=1)).isoformat()
    studio.client.post(url, json={"values": {"views": 90}, "observed_at": yesterday})
    assert _latest(studio.client, studio.base, jobs["主号"])["views"] == (120, "import")

    assert studio.client.post(url, json={"values": {}}).status_code == 422
    future = (utcnow() + timedelta(days=1)).isoformat()
    assert studio.client.post(url, json={"values": {"likes": 1}, "observed_at": future}).status_code == 422
    assert studio.client.post(url, json={"values": {"likes": -1}}).status_code == 422

    queued = studio.publish(studio.account("小号")["id"]).json()["jobs"][0]["id"]
    refused = studio.client.post(
        f"{studio.base}/publish/jobs/{queued}/metrics", json={"values": {"likes": 1}}
    )
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "job_not_published"

    events = studio.client.get(f"{studio.base}/audit", params={"group": "publish"}).json()["items"]
    assert any(e["action"] == "publish.metrics_entered" and e["details"]["views"] == 100 for e in events)


# ---------------------------------------------------------------- import


def test_import_matches_by_link_or_post_id_and_writes_once(app: FastAPI, studio: Studio) -> None:
    jobs = _published(
        studio,
        {
            "主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678?xsec_token=abc",
            "小号": "https://www.xiaohongshu.com/explore/64f0c0de0000000087654321",
        },
    )
    table = (
        # The same link as copied from the app: no scheme, a trailing slash, other tracking.
        {
            "link": "xiaohongshu.com/explore/64f0c0de0000000012345678/?xsec_source=pc",
            "values": {"views": 300, "likes": 21},
        },
        {
            "post_id": "64f0c0de0000000087654321",
            "platform": "xiaohongshu",
            "values": {"views": 80, "saves": 2},
        },
    )
    preview = _import(studio.client, studio.base, *table, dry_run=True)
    assert [(r["status"], r["matched_by"], r["job"]["job_id"]) for r in preview["rows"]] == [
        ("matched", "link", jobs["主号"]),
        ("matched", "post_id", jobs["小号"]),
    ]
    assert preview["written"] == 4 and _rows(app) == 0  # a preview writes nothing

    done = _import(studio.client, studio.base, *table)
    assert (done["posts"], done["written"]) == (2, 4)
    assert _latest(studio.client, studio.base, jobs["主号"]) == {
        "views": (300, "import"),
        "likes": (21, "import"),
    }

    # The same table again writes nothing.
    again = _import(studio.client, studio.base, *table)
    assert [r["status"] for r in again["rows"]] == ["unchanged", "unchanged"]
    assert (again["written"], again["unchanged"], _rows(app)) == (0, 2, 4)
    # A newer export: only what changed is written.
    newer = _import(studio.client, studio.base, {**table[0], "values": {"views": 350, "likes": 21}})
    assert (newer["rows"][0]["written"], newer["rows"][0]["unchanged"], _rows(app)) == (1, 1, 5)
    # A dated row seen before is skipped even after other values came in.
    dated = {"post_id": "64f0c0de0000000087654321", "observed_at": "2026-12-01T10:00:00+08:00"}
    assert _import(studio.client, studio.base, {**dated, "values": {"views": 60}})["written"] == 1
    assert _import(studio.client, studio.base, {**dated, "values": {"views": 60}})["written"] == 0

    events = studio.client.get(f"{studio.base}/audit", params={"group": "publish"}).json()["items"]
    assert sum(e["action"] == "publish.metrics_imported" for e in events) == 3


def test_rows_that_fit_several_jobs_or_only_a_title_wait_for_a_person(app: FastAPI, studio: Studio) -> None:
    generic = "https://creator.xiaohongshu.com/publish/success"
    jobs = _published(studio, {"主号": generic, "小号": generic})
    rows = _import(
        studio.client,
        studio.base,
        {"link": generic, "values": {"likes": 9}},
        {"title": "手作陶杯", "platform": "xiaohongshu", "account": "小号", "values": {"likes": 4}},
        {"title": "没有这篇", "values": {"likes": 1}},
        {"link": "https://www.xiaohongshu.com/explore/ffffffffffffffff00000000", "values": {"likes": 1}},
        {"post_id": "x", "platform": "weibo", "values": {"likes": 1}},
        {"link": generic, "values": {}},
    )["rows"]
    assert [(r["status"], r["matched_by"]) for r in rows] == [
        ("ambiguous", "link"),
        ("ambiguous", "title"),
        ("unmatched", None),
        ("unmatched", None),
        ("invalid", None),
        ("invalid", None),
    ]
    assert {c["job_id"] for c in rows[0]["candidates"]} == set(jobs.values())
    assert [c["account_name"] for c in rows[1]["candidates"]] == ["小号"]  # found by title: still asked
    assert _rows(app) == 0

    # The member picks the job: the row is written, and its post ID is kept for next time.
    chosen = _import(
        studio.client,
        studio.base,
        {
            "job_id": jobs["小号"],
            "link": generic,
            "post_id": "65aa00000000000000000001",
            "values": {"likes": 9},
        },
    )
    assert chosen["rows"][0]["status"] == "written" and chosen["rows"][0]["matched_by"] == "job"
    assert _metrics(studio.client, studio.base, jobs["小号"])["post_id"] == "65aa00000000000000000001"
    later = _import(
        studio.client, studio.base, {"post_id": "65aa00000000000000000001", "values": {"likes": 11}}
    )
    assert later["rows"][0]["status"] == "written" and later["rows"][0]["job"]["job_id"] == jobs["小号"]
    # The shared "published" page was not kept as the post's link: it still fits both jobs.
    assert _import(studio.client, studio.base, {"link": generic, "values": {"likes": 3}})["ambiguous"] == 1


# ---------------------------------------------------------------- isolation and roles


def test_metrics_stay_in_their_workspace(app: FastAPI, client: TestClient, studio: Studio) -> None:
    mine = _published(studio, {"主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678"})
    with app.state.session_factory.begin() as session:
        other = Workspace(name="另一个工作区")
        session.add(other)
        session.flush()
        owner_id = uuid.UUID(client.get("/api/auth/me").json()["id"])
        session.add(Membership(workspace_id=other.id, user_id=owner_id, role=Role.OWNER))
        other_id = str(other.id)
    theirs = _published(
        Studio(app, client, other_id),
        {"甲号": "https://www.xiaohongshu.com/explore/aaaa00000000000000000002"},
    )
    other_job = theirs["甲号"]

    url = f"{studio.base}/publish/jobs/{other_job}/metrics"
    assert client.get(url).status_code == 404
    assert client.post(url, json={"values": {"likes": 1}}).status_code == 404
    rows = _import(
        client,
        studio.base,
        {"job_id": other_job, "values": {"likes": 1}},
        {"link": "https://www.xiaohongshu.com/explore/aaaa00000000000000000002", "values": {"likes": 1}},
    )["rows"]
    assert [r["status"] for r in rows] == ["unmatched", "unmatched"] and _rows(app) == 0

    client.post(f"/api/workspaces/{other_id}/publish/jobs/{other_job}/metrics", json={"values": {"likes": 7}})
    assert _metrics(client, studio.base, mine["主号"])["latest"] == []
    overview = client.get(f"{studio.base}/insights").json()
    assert next(m for m in overview["metrics"] if m["metric"] == "likes")["posts"] == 0
    with app.state.session_factory() as session:
        assert metrics.latest(session, uuid.UUID(studio.workspace_id), [uuid.UUID(other_job)]) == {}


def test_who_may_record_metrics(app: FastAPI, client: TestClient, studio: Studio) -> None:
    jobs = _published(
        studio,
        {
            "主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678",
            "小号": "https://www.xiaohongshu.com/explore/64f0c0de0000000087654321",
        },
    )
    accounts = {a["name"]: a["id"] for a in client.get(f"{studio.base}/accounts").json()}
    for email, role in (
        ("viewer@example.com", "viewer"),
        ("editor@example.com", "editor"),
        ("op@example.com", "operator"),
    ):
        add_member(app, studio.workspace_id, email, role)
    members = client.get(f"{studio.base}/members").json()
    op_id = next(m["user_id"] for m in members if m["email"] == "op@example.com")
    granted = client.put(f"{studio.base}/accounts/{accounts['主号']}/grants", json={"user_ids": [op_id]})
    assert granted.status_code == 200, granted.text
    row = {"post_id": "64f0c0de0000000012345678", "values": {"likes": 3}}
    other_row = {"post_id": "64f0c0de0000000087654321", "values": {"likes": 3}}

    for email in ("viewer@example.com", "editor@example.com"):
        login_as(client, email)
        assert _metrics(client, studio.base, jobs["主号"])["can_edit"] is False  # reading is fine
        assert client.get(f"{studio.base}/insights").status_code == 200
        url = f"{studio.base}/publish/jobs/{jobs['主号']}/metrics"
        assert client.post(url, json={"values": {"likes": 1}}).status_code == 403
        assert client.post(f"{url}/refresh").status_code == 403
        assert (
            client.post(f"{studio.base}/metrics/import", json={"rows": [{"line": 1, **row}]}).status_code
            == 403
        )

    # An operator records numbers only for the accounts granted to them.
    login_as(client, "op@example.com")
    assert _metrics(client, studio.base, jobs["主号"])["can_edit"] is True
    assert _metrics(client, studio.base, jobs["小号"])["can_edit"] is False
    denied = client.post(f"{studio.base}/publish/jobs/{jobs['小号']}/metrics", json={"values": {"likes": 1}})
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "account_not_granted"
    rows = _import(client, studio.base, row, other_row, {"job_id": jobs["小号"], "values": {"likes": 3}})[
        "rows"
    ]
    assert [r["status"] for r in rows] == ["written", "forbidden", "forbidden"]
    ok = client.post(f"{studio.base}/publish/jobs/{jobs['主号']}/metrics", json={"values": {"views": 9}})
    assert ok.status_code == 200
    login_owner(client)


# ---------------------------------------------------------------- 复盘 and AI


def test_review_sums_each_metric_with_its_sample_size_and_sources(app: FastAPI, studio: Studio) -> None:
    jobs = _published(
        studio,
        {
            "主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678",
            "小号": "https://www.xiaohongshu.com/explore/64f0c0de0000000087654321",
        },
    )
    overview = studio.client.get(f"{studio.base}/insights").json()
    assert overview["metric_posts"] == 2
    assert all(m["value"] is None and m["posts"] == 0 for m in overview["metrics"])  # 未接入, not 0

    studio.client.post(f"{studio.base}/publish/jobs/{jobs['主号']}/metrics", json={"values": {"likes": 5}})
    _import(studio.client, studio.base, {"job_id": jobs["小号"], "values": {"likes": 7, "views": 100}})
    overview = studio.client.get(f"{studio.base}/insights").json()
    sums = {m["metric"]: m for m in overview["metrics"]}
    assert (sums["likes"]["value"], sums["likes"]["posts"], sums["likes"]["sources"]) == (
        12,
        2,
        ["import", "manual"],
    )
    assert (sums["views"]["value"], sums["views"]["posts"]) == (100, 1)
    assert (sums["comments"]["value"], sums["comments"]["posts"]) == (None, 0)
    assert sums["likes"]["label"] == "点赞" and sums["likes"]["latest_at"]

    [work] = overview["works"]
    assert work["published"] == 2
    assert next(m for m in work["metrics"] if m["metric"] == "likes")["value"] == 12
    [variant] = work["variants"]
    assert variant["platform"] == "xiaohongshu" and variant["document_id"] == studio.variant.document_id
    per_account = {
        p["account_name"]: next(m for m in p["metrics"] if m["metric"] == "likes") for p in variant["posts"]
    }
    assert {k: (v["value"], v["sources"]) for k, v in per_account.items()} == {
        "主号": (5, ["manual"]),
        "小号": (7, ["import"]),
    }
    accounts = {a["name"]: a for a in overview["accounts"]}
    assert next(m for m in accounts["小号"]["metrics"] if m["metric"] == "views")["value"] == 100


def test_ai_reads_metrics_with_sample_sizes(
    app: FastAPI,
    client: TestClient,
    workspace_id: str,
    studio: Studio,
    model: FakeModel,  # noqa: F811
) -> None:
    jobs = _published(
        studio,
        {
            "主号": "https://www.xiaohongshu.com/explore/64f0c0de0000000012345678",
            "小号": "https://www.xiaohongshu.com/explore/64f0c0de0000000087654321",
        },
    )
    _import(
        client,
        studio.base,
        {"job_id": jobs["主号"], "values": {"likes": 5, "views": 50}},
        {"job_id": jobs["小号"], "values": {"likes": 8}},
    )
    _provider(client, workspace_id)
    model.queue(
        Reply(calls=[("post_metrics", {"days": 7})]), Reply(text="点赞中位数 6.5（n=2，来源：导入）。")
    )
    task = _start(client, workspace_id, TEMPLATES["weekly_review"].goal)
    done = _wait(client, workspace_id, task["id"], "done", "failed")
    output = _step(done, "post_metrics")["output"]
    assert (output["published_posts"], output["posts_with_data"], output["values_by_source"]) == (
        2,
        2,
        {"导入": 3},
    )
    [variant] = output["by_variant"]
    assert (
        variant["group"] == "手作陶杯 · 小红书" and variant["metrics"]["likes"] == "n=2，合计 13，中位数 6.5"
    )
    assert variant["metrics"]["views"] == "n=1，合计 50，中位数 50"
    assert variant["metrics"]["comments"] == "未接入"
    assert {g["group"] for g in output["by_account"]} == {"小红书 · 主号", "小红书 · 小号"}
    assert sum(g["posts"] for g in output["by_time_slot"]) == 2
    assert output["posts"][0]["metrics"]["likes"].startswith(("5（导入", "8（导入"))
    told = _tool_messages(model.requests[-1])[-1]
    assert "n=2" in told and "不能说明因果" in told

    goal = TEMPLATES["weekly_review"].goal
    assert "post_metrics" in goal and "样本量" in goal and "因果" in goal and "未接入" in goal

    reader = Client(app, workspace_id, _token(client, workspace_id, "read")["token"])
    assert "post_metrics" in reader.tools()
