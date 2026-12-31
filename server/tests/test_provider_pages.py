"""Reading official pages: who is signed in and what is left, from what a page shows."""

from datetime import UTC, datetime

import pytest

from thingprism.integrations.providers.base import PageReading, within
from thingprism.integrations.providers.muse.quota import parse_quota
from thingprism.integrations.providers.registry import registry

from .chat_site import FAKE

NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)
SITES = [p for p in registry.all() if p.web is not None]


@pytest.mark.parametrize(
    ("seen", "expected"),
    [
        ({"url": "http://chat.fake.test/", "composer_shown": True}, True),
        ({"url": "http://chat.fake.test/", "composer_shown": True, "sign_in_shown": True}, False),
        ({"url": "http://chat.fake.test/", "sign_in_shown": True}, False),
        ({"url": "http://auth.fake.test/authorize"}, False),
        ({"url": "http://chat.fake.test/loading"}, None),
        ({"url": "http://elsewhere.test/", "composer_shown": True}, None),
        ({"url": "http://chat.fake.test.evil.test/", "composer_shown": True}, None),
        ({"url": "about:blank"}, None),
    ],
)
def test_who_is_signed_in(seen: dict, expected: bool | None) -> None:
    assert FAKE.web is not None
    assert FAKE.web.signed_in(PageReading.model_validate(seen)) is expected


def test_hosts_are_whole_names() -> None:
    assert within("a.muse.ai", ("muse.ai",)) and within("muse.ai", ("muse.ai",))
    assert not within("evilmuse.ai", ("muse.ai",)) and not within("muse.ai.evil.com", ("muse.ai",))


@pytest.mark.parametrize("site", SITES, ids=lambda p: p.id)
def test_every_site_stays_on_its_own_hosts(site) -> None:
    page = site.web
    assert page.url.startswith("https://")
    host = page.url.split("/")[2]
    assert within(host, page.hosts)
    for name in (*page.hosts, *page.sign_in_hosts):
        assert name == name.lower() and "/" not in name and "*" not in name and name.count(".") >= 1
        assert name not in ("google.com", "apple.com", "microsoft.com", "qq.com", "co.uk"), "too wide"
    assert page.signed_in(PageReading(url=page.url, composer_shown=True)) is True


# The wording follows the tests of muse2api (MIT); the figures are made up.
ENGLISH = ["Usage", "Free plan", "Weekly limit resets on Sep 30", "1% used", "Additional tokens",
           "Never expires", "0% used (2B tokens left)"]  # fmt: skip
SIMPLIFIED = ["用量", "免费计划", "每周上限将于 10月22日重置", "已使用 12.5%", "额外令牌", "永不过期",
              "已使用 0%（剩余 20 亿令牌）"]  # fmt: skip
TRADITIONAL = [
    "用量",
    "免費計劃",
    "每星期上限會於 1月3日重設",
    "已用 ７%",
    "額外的符元",
    "已使用 0%（剩餘 20 億個憑證）",
]


@pytest.mark.parametrize(
    ("lines", "remaining", "day", "extra", "plan"),
    [
        (ENGLISH, 99, (9, 30), "2B tokens", "Free plan"),
        (SIMPLIFIED, 88, (10, 22), "20 亿令牌", "免费计划"),
        (TRADITIONAL, 93, (1, 3), "20 億個憑證", "免費計劃"),
    ],
)
def test_muse_quota(lines, remaining, day, extra, plan) -> None:
    reading = parse_quota(lines, NOW)
    assert reading is not None and reading.source == "page" and reading.plan == plan
    week, credits = reading.windows
    assert (week.kind, week.remaining) == ("week", remaining)
    assert week.resets_at is not None and (week.resets_at.month, week.resets_at.day) == day
    assert (credits.kind, credits.amount) == ("credits", extra)


def test_the_next_january_is_next_year() -> None:
    reading = parse_quota(TRADITIONAL, NOW)
    assert reading is not None and reading.windows[0].resets_at == datetime(2027, 1, 3, tzinfo=UTC)


@pytest.mark.parametrize(
    "lines",
    [[], ["Free plan"], ENGLISH[4:], ["100 used"], ["40% of users"], ["Weekly limit resets on Sep 30"]],
)
def test_what_is_not_the_weekly_quota_is_unknown(lines: list[str]) -> None:
    assert parse_quota(lines, NOW) is None


def test_muse_quota_supports_multi_window_and_relative_resets() -> None:
    lines = [
        "Muse Pro",
        "5-hour limit resets in 2h 30m",
        "25% used",
        "Weekly limit resets on Sep 30",
        "10% used",
        "Additional tokens",
        "0% used (500M tokens left)",
    ]
    reading = parse_quota(lines, NOW)
    assert reading is not None and reading.plan == "Muse Pro"
    assert [(w.kind, w.remaining, w.amount) for w in reading.windows] == [
        ("five_hour", 75, None),
        ("week", 90, None),
        ("credits", None, "500M tokens"),
    ]
    assert reading.windows[0].resets_at == datetime(2026, 12, 27, 14, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    "resets",
    ["Weekly limit resets in 5 hours", "Weekly limit resets in 15 hours", "每周上限将于 5小时后重置"],
)
def test_how_long_until_it_resets_does_not_say_which_limit_it_is(resets: str) -> None:
    """Taken for the five-hour one, the week would look nearly full again in every pool."""
    reading = parse_quota([resets, "90% used"], NOW)
    assert reading is not None
    [window] = reading.windows
    assert (window.kind, window.remaining) == ("week", 10) and window.resets_at is not None
    both = parse_quota(["Weekly limit", "resets in 5 hours", "90% used"], NOW)
    assert both is not None and both.windows[0].kind == "week"


@pytest.mark.parametrize(
    "lines",
    [
        ["How is the battery?", "It has 20% left"],
        ["Today I read the book", "I have 35% remaining"],
        ["本周的进度", "剩余 40%"],
    ],
)
def test_what_somebody_talks_about_is_no_quota(lines: list[str]) -> None:
    """The lines come from the whole page, a conversation among them."""
    assert parse_quota(lines, NOW) is None
