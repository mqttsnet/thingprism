r"""What is left on Muse, from the lines its settings show under Usage.

::

    Free plan
    Weekly limit resets on Sep 30
    1% used
    Additional tokens
    Never expires
    0% used (2B tokens left)

The site writes this in the language of the page; English and Chinese (Simplified & Traditional) are
supported, covering weekly, daily, 5-hour and monthly limits as well as calendar dates or relative
reset countdowns. The wording and the base samples in the tests follow muse2api (MIT).
"""

import re
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Literal

from ..base import QuotaReading, QuotaWindow

SOURCE = "page"
NEAR = r"\d+(\.\d+)?\s*%\s*(?:used|remaining|left)|(?:已(?:使)?用|剩余|剩餘)\s*\d+(\.\d+)?\s*%"
USED = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*used\b|已(?:使)?用\s*(\d+(?:\.\d+)?)\s*%", re.I)
REMAINING = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*(?:remaining|left)\b|(?:剩余|剩餘)\s*(\d+(?:\.\d+)?)\s*%", re.I
)
RESETS_DATE = re.compile(
    r"(?:weekly|daily|monthly|5[- ]?hour)?\s*limit\s+resets?\s+on\s+(.+)"
    r"|(?:每(?:星期|周|週|日|天|月)|今日|5\s*小[时時])[^0-9]*?(\d{1,2}\s*月\s*\d{1,2}\s*日)\s*(?:重設|重置)",
    re.I,
)
RESETS_REL = re.compile(
    r"resets?\s+in\s+(?:(\d+)\s*d(?:ays?)?\s*)?(?:(\d+)\s*h(?:ours?|r)?\s*)?(?:(\d+)\s*m(?:in(?:ute)?s?)?)?"
    r"|(?:(\d+)\s*天\s*)?(?:(\d+)\s*小[时時]\s*)?(?:(\d+)\s*分[钟鐘]?\s*)?(?:后|後)\s*(?:重置|重設)",
    re.I,
)
LIMIT = re.compile(r"limit|上限|限[额額]|[额額]度|用量", re.I)
"""Only such a line says what the next percentage is of: any other is somebody's conversation."""
FIVE_HOURS = re.compile(r"(?<!\d)5[- ]?(?:hour|小时|小時)")
EXTRA = re.compile(r"^(additional|extra)\b.*tokens?|^額外|^额外", re.I)
LEFT = re.compile(r"[（(]\s*(?:剩餘|剩余)?\s*(.+?)\s*(?:left)?\s*[)）]\s*$", re.I)
PLAN = re.compile(r"\bplan$|計劃$|计划$|方案$|^muse\s+(?:free|plus|pro|max|team|enterprise)$", re.I)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")

WindowKind = Literal["five_hour", "day", "week", "month"]


def _kind_of(line: str) -> WindowKind | None:
    if not LIMIT.search(line):
        return None
    low = RESETS_REL.sub("", line).lower()  # "resets in 5 hours" is said of every limit
    if FIVE_HOURS.search(low):
        return "five_hour"
    if "daily" in low or "today" in low or "每日" in low or "每天" in low or "今日" in low:
        return "day"
    if "monthly" in low or "每月" in low or "本月" in low:
        return "month"
    if "weekly" in low or "每周" in low or "每週" in low or "每星期" in low or "本周" in low:
        return "week"
    return None


def parse_quota(lines: list[str], now: datetime) -> QuotaReading | None:
    windows: list[QuotaWindow] = []
    seen_kinds: set[str] = set()
    pending_kind: WindowKind | None = None
    pending_resets: datetime | None = None
    extra: str | None = None
    plan: str | None = None
    in_extra = False

    for raw in lines:
        line = unicodedata.normalize("NFKC", raw).strip()
        if EXTRA.search(line):
            in_extra = True
            continue
        if PLAN.search(line) and len(line) <= 40:
            plan = line
            continue

        detected_kind = _kind_of(line)
        if detected_kind is not None:
            pending_kind = detected_kind
            in_extra = False

        found_date = RESETS_DATE.search(line)
        if found_date is not None:
            pending_resets = _day(found_date.group(1) or found_date.group(2), now)
            in_extra = False
        else:
            rel = _relative(line, now)
            if rel is not None:
                pending_resets = rel
                in_extra = False

        used = USED.search(line)
        rem = None if used else REMAINING.search(line)
        if used is None and rem is None:
            continue

        if in_extra:
            left = LEFT.search(line)
            extra = left.group(1)[:60] if left else None
            continue

        if pending_kind is None or pending_kind in seen_kinds:
            continue
        value: int | None = None
        if used is not None:
            value = round(100 - min(100.0, float(used.group(1) or used.group(2))))
        elif rem is not None:
            value = round(min(100.0, max(0.0, float(rem.group(1) or rem.group(2)))))
        if value is not None:
            windows.append(QuotaWindow(kind=pending_kind, remaining=value, resets_at=pending_resets))
            seen_kinds.add(pending_kind)
            pending_resets = None

    if not windows:
        return None
    if extra is not None:
        windows.append(QuotaWindow(kind="credits", amount=extra))
    return QuotaReading(windows=windows, source=SOURCE, observed_at=now, plan=plan)


def _relative(line: str, now: datetime) -> datetime | None:
    match = RESETS_REL.search(line)
    if match is None:
        return None
    days = int(match.group(1) or match.group(4) or 0)
    hours = int(match.group(2) or match.group(5) or 0)
    minutes = int(match.group(3) or match.group(6) or 0)
    if not (days or hours or minutes):
        return None
    return now + timedelta(days=days, hours=hours, minutes=minutes)


def _day(text: str, now: datetime) -> datetime | None:
    """``Sep 30`` or ``10月30日``: the next such day. The page gives no year and no time of day."""
    chinese = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})", text)
    english = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})", text)
    if chinese is not None:
        month, day = int(chinese.group(1)), int(chinese.group(2))
    elif english is not None and english.group(1).lower() in MONTHS:
        month, day = MONTHS.index(english.group(1).lower()) + 1, int(english.group(2))
    else:
        return None
    try:
        at = datetime(now.year, month, day, tzinfo=UTC)
        return at if (now - at).days < 180 else at.replace(year=now.year + 1)
    except ValueError:
        return None
