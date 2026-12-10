"""复盘 statistics: read from ThingPrism's own publishing records, never from the platforms."""

from datetime import date, timedelta

from thingprism.core.db import utcnow

from .test_publishing import Desk, desk  # noqa: F401 (fixture)


def _insights(d: Desk, **params: str | int) -> dict:
    response = d.client.get(f"{d.base}/insights", params={"tz_offset": 480, **params})
    assert response.status_code == 200, response.text
    return response.json()


def _run(d: Desk, *account_ids: str) -> dict[str, dict]:
    """Queue the version for these accounts and hand out their tasks, by account id."""
    jobs = d.publish(*account_ids).json()["jobs"]
    tasks = {}
    for _ in jobs:
        task = d.runner.next()
        assert task is not None
        tasks[next(j["account_id"] for j in jobs if j["id"] == task["job_id"])] = task
    return tasks


def test_one_work_sent_to_two_accounts_is_one_work_with_two_jobs(desk: Desk) -> None:  # noqa: F811
    main, second, idle = desk.account("主号"), desk.account("小号"), desk.account("闲置号")

    tasks = _run(desk, main["id"], second["id"])
    desk.runner.report(
        tasks[main["id"]], "succeeded", message="发布成功", receipt_url="https://creator.example/1"
    )
    desk.runner.report(tasks[second["id"]], "succeeded", message="已提交审核")

    overview = _insights(desk)
    assert {k: overview["totals"][k] for k in ("works", "jobs", "published", "in_review", "confirmed")} == {
        "works": 1,
        "jobs": 2,
        "published": 1,
        "in_review": 1,
        "confirmed": 0,
    }
    [work] = overview["works"]
    assert work["work_id"] == desk.work_id and work["title"] == "手作陶杯"
    assert (work["jobs"], work["accounts"], work["succeeded"], work["platforms"]) == (
        2,
        2,
        2,
        ["xiaohongshu"],
    )
    today = (utcnow() + timedelta(hours=8)).date()
    assert overview["daily"] == [{"day": today.isoformat(), "platform": "xiaohongshu", "published": 2}]
    assert date.fromisoformat(overview["since"][:10]) <= today

    # 主号 fails once; on 小号 the result is unclear and a member records it as published.
    tasks = _run(desk, main["id"], second["id"])
    desk.runner.report(tasks[main["id"]], "failed", message="上传失败")
    desk.runner.report(tasks[second["id"]], "needs_attention", message="没有看到成功提示")
    unclear = tasks[second["id"]]["job_id"]
    assert _insights(desk)["totals"]["attention"] == 1
    assert desk.act(unclear, "confirm", published=True).status_code == 200

    overview = _insights(desk)
    totals = overview["totals"]
    assert (totals["works"], totals["jobs"], totals["confirmed"], totals["failed"], totals["attention"]) == (
        1,
        4,
        1,
        1,
        0,
    )
    assert [(p["outcome"], p["label"], p["count"], p["accounts"]) for p in overview["problems"]] == [
        ("failed", "发布失败", 1, 1),
        ("needs_attention", "需要人工", 1, 1),
    ]
    # Every account is listed, busiest first, idle ones too.
    rows = {a["name"]: a for a in overview["accounts"]}
    assert [a["name"] for a in overview["accounts"]] == ["主号", "小号", "闲置号"]
    assert (rows["主号"]["succeeded"], rows["主号"]["failed"]) == (1, 1)
    assert rows["主号"]["last_problem"] == "发布失败：上传失败"
    assert rows["小号"]["succeeded"] == 2 and rows["小号"]["last_published_at"] is not None
    assert rows["闲置号"]["jobs"] == 0 and rows["闲置号"]["last_problem"] is None
    assert idle["id"] == rows["闲置号"]["account_id"]

    # Filters narrow every part of the answer.
    only = _insights(desk, account_id=second["id"])
    assert only["totals"]["jobs"] == 2 and [a["name"] for a in only["accounts"]] == ["小号"]
    assert only["problems"] == [
        {
            "outcome": "needs_attention",
            "label": "需要人工",
            "hint": only["problems"][0]["hint"],
            "count": 1,
            "accounts": 1,
        }
    ]
    assert _insights(desk, platform="douyin")["totals"]["jobs"] == 0


def test_the_period_starts_at_local_midnight(desk: Desk) -> None:  # noqa: F811
    one_day = _insights(desk, days=1)
    since = one_day["since"]
    # Midnight in UTC+8 is 16:00 UTC the day before.
    assert since.endswith("16:00:00Z") or since.endswith("16:00:00+00:00")
    assert desk.client.get(f"{desk.base}/insights", params={"days": 0}).status_code == 422
